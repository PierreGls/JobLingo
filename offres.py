#!/usr/bin/env python3
"""Offres d'emploi : développeur autour d'une ville ou en télétravail complet.

Sources : Adzuna et Jooble. Ce module collecte les annonces, les filtre et calcule leur match. Bibliothèque standard uniquement.
Application web : python app.py   |   Rapport en ligne de commande : python offres.py [--demo] [--no-open]
"""
import argparse, csv, html, json, math, os, re, sys, time, unicodedata, webbrowser
import urllib.parse, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

ICI = Path(__file__).resolve().parent
SORTIE = ICI / "sorties"
VUES = ICI / "deja_vues.json"
QUOTA_JOOBLE = ICI / "jooble_quota.json"
JOOBLE_MAX_PAR_JOUR = 100
QUOTA_ADZUNA = ICI / "adzuna_quota.json"
ADZUNA_MAX_PAR_JOUR = 250   # plafond de l'offre gratuite


# ---------- Réglages ----------
def charger_env():
    f = ICI / ".env"
    if f.exists():
        for ligne in f.read_text(encoding="utf-8").splitlines():
            if "=" in ligne and not ligne.strip().startswith("#"):
                k, v = ligne.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def charger_config():
    """Lit config.json. Au premier lancement, il est créé à partir de config.example.json."""
    fichier = ICI / "config.json"
    if not fichier.exists():
        fichier.write_bytes((ICI / "config.example.json").read_bytes())
    return json.loads(fichier.read_text(encoding="utf-8"))


# Toutes les comparaisons de texte se font en minuscules et sans accents.
def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


# Distance à vol d'oiseau en km entre deux points GPS.
def haversine(lat1, lon1, lat2, lon2):
    r = 6371
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ---------- API ----------
def http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as r:
        corps = r.read().decode("utf-8")
        return r.status, (json.loads(corps) if corps.strip() else {})


# Les sources écrivent les salaires librement (« 35k », « 2 500 € par mois »...) : on ramène tout à l'année.
def montants_annuels(valeurs):
    nombres = []
    for v in valeurs:
        if isinstance(v, (int, float)):
            nombres.append(float(v))
        elif v:
            texte = re.sub(r"(?<=\d)[\s\u00a0\u202f](?=\d{3})", "", str(v)).replace(",", ".")
            for n, k in re.findall(r"(\d+(?:\.\d+)?)\s*([kK])?", texte):
                nombres.append(float(n) * (1000 if k else 1))
    # Annuel tel quel, mensuel x12 ; le reste (horaire, journalier) est ignoré.
    montants = [n if n >= 15000 else n * 12 for n in nombres if 1200 <= n <= 250000]
    return [n for n in montants if 14000 <= n <= 250000]


def salaire_annuel(*valeurs):
    """Salaire annuel brut en euros (milieu de fourchette), ou None si illisible."""
    montants = montants_annuels(valeurs)
    return round(sum(montants) / len(montants)) if montants else None


def salaire_haut(*valeurs):
    """Haut de la fourchette de salaire annuel brut, ou None si illisible."""
    montants = montants_annuels(valeurs)
    return round(max(montants)) if montants else None


def ajouter(offres, o, portee):
    """Une offre trouvée par une recherche locale reste locale."""
    if portee == "local" or o["id"] not in offres:
        offres[o["id"]] = {**o, "_portee": portee}


def iso(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def sans_progres(*_):
    pass


def nom_recherche(texte, portee, categorie=False):
    base = "catégorie informatique" if categorie else f"« {texte} »"
    return base + (" (télétravail)" if portee == "teletravail" else "")


def chercher_adzuna(cfg, progres=sans_progres):
    """API Adzuna (gratuite, clé sur developer.adzuna.com)."""
    app_id = os.environ.get("ADZUNA_APP_ID") or os.environ.get("ADZUNA_CLIENT_ID")
    app_key = os.environ.get("ADZUNA_APP_KEY") or os.environ.get("ADZUNA_CLIENT_SECRET")
    if not app_id or not app_key:
        return None
    jours = max(1, math.ceil(cfg["fenetre_heures"] / 24))
    lieu = {"where": cfg["centre"]["nom"], "distance": cfg["rayon_km"]}
    # Les mots-clés autour de la ville ; avec le télétravail, les mêmes mots-clés partout en France.
    recherches = [({"what": q, **lieu}, "local") for q in cfg["requetes"]]
    if cfg.get("categorie_informatique", False):
        recherches.append(({"category": "it-jobs", **lieu}, "local"))
    if cfg.get("teletravail", True):
        recherches += [({"what": q}, "teletravail") for q in cfg["requetes"]]
    out, erreurs = {}, []
    limite, epuise = ADZUNA_MAX_PAR_JOUR, False
    for i, (criteres, portee) in enumerate(recherches):
        if epuise:
            break
        etape, lib = f"adzuna:{i}", "Adzuna · " + nom_recherche(criteres.get("what"), portee, "what" not in criteres)
        progres(etape, lib, "en_cours", "")
        # Trois pages de 50 résultats au plus par recherche, pour ménager le quota.
        recus, echec = 0, None
        for page in (1, 2, 3):
            # Annoncé avant la réservation : une annulation ne compte pas de requête non envoyée.
            progres(etape, lib, "en_cours", f"page {page}…")
            if not reserver_requete(QUOTA_ADZUNA, limite):
                epuise = True
                echec = f"limite du jour atteinte ({limite} requêtes)"
                break
            params = {"app_id": app_id, "app_key": app_key, "max_days_old": jours, "results_per_page": 50,
                      "sort_by": "date", "content-type": "application/json", **criteres}
            try:
                _, j = http(f"https://api.adzuna.com/v1/api/jobs/fr/search/{page}?" + urllib.parse.urlencode(params))
            except urllib.error.HTTPError as e:
                erreurs.append(e.code); echec = f"HTTP {e.code}"; print(f"  ! Adzuna : HTTP {e.code}", file=sys.stderr); break
            except Exception as e:
                erreurs.append(0); echec = f"{type(e).__name__} : {e}"; break
            res = j.get("results", [])
            recus += len(res)
            for r in res:
                d = iso(r.get("created"))
                if not d:
                    continue
                ajouter(out, {
                    "id": "adz" + str(r["id"]), "intitule": re.sub(r"</?strong>", "", r.get("title", "")),
                    "description": r.get("description", ""), "dateCreation": d,
                    "lieuTravail": {"libelle": (r.get("location") or {}).get("display_name", ""),
                                    "latitude": r.get("latitude"), "longitude": r.get("longitude")},
                    "entreprise": {"nom": (r.get("company") or {}).get("display_name", "")},
                    "typeContratLibelle": {"permanent": "CDI", "contract": "CDD"}.get(r.get("contract_type"), ""),
                    "origineOffre": {"urlOrigine": r.get("redirect_url")}, "_source": "Adzuna",
                    # Les salaires « prédits » par Adzuna ne viennent pas de l'annonce.
                    "salaire": None if str(r.get("salary_is_predicted")) == "1"
                    else salaire_annuel(r.get("salary_min"), r.get("salary_max")),
                    "salaire_max": None if str(r.get("salary_is_predicted")) == "1"
                    else salaire_haut(r.get("salary_min"), r.get("salary_max"))}, portee)
            time.sleep(0.3)
            if len(res) < 50:
                break
        if echec:
            progres(etape, lib, "erreur", echec + (f" ({recus} offre(s) reçue(s) avant)" if recus else ""))
        else:
            progres(etape, lib, "ok" if recus else "manque", f"{recus} offre(s)" if recus else "aucune offre")
    if epuise and not out:
        raise RuntimeError(f"limite du jour atteinte ({limite} requêtes), reprise demain ou augmentez-la dans le profil")
    if erreurs and not out:
        raise RuntimeError(f"HTTP {erreurs[0]} (vérifiez la clé Adzuna)")
    return list(out.values())


def requetes_du_jour(fichier):
    if not fichier.exists():
        return 0
    q = json.loads(fichier.read_text(encoding="utf-8"))
    return q["requetes"] if q["jour"] == f"{datetime.now():%Y-%m-%d}" else 0


def reserver_requete(fichier, maximum):
    """Compte la requête avant de l'envoyer. False si le quota du jour est épuisé."""
    n = requetes_du_jour(fichier)
    if n >= maximum:
        return False
    tmp = fichier.with_name(fichier.name + ".tmp")
    tmp.write_text(json.dumps({"jour": f"{datetime.now():%Y-%m-%d}", "requetes": n + 1}), encoding="utf-8")
    os.replace(tmp, fichier)
    return True


def requetes_jooble_du_jour():
    return requetes_du_jour(QUOTA_JOOBLE)


def reserver_requete_jooble():
    return reserver_requete(QUOTA_JOOBLE, JOOBLE_MAX_PAR_JOUR)


def zones_locales(centre):
    """Noms (ville, département, région) qui désignent le lieu de recherche, d'après geo.api.gouv.fr."""
    zones = [centre["nom"]]
    try:
        _, commune = http(f"https://geo.api.gouv.fr/communes/{urllib.parse.quote(centre['code_insee'])}?fields=departement,region")
        zones += [commune[k]["nom"] for k in ("departement", "region") if k in commune]
    except Exception as e:
        print(f"  ! Département et région introuvables : {e}", file=sys.stderr)
    return tuple(map(norm, zones))


def dans_zones(lieu, zones):
    """Nom entier uniquement : « Eure » ne doit pas accepter « Eure-et-Loir »."""
    return any(re.search(r"(?<![a-z-])" + re.escape(z) + r"(?![a-z-])", lieu) for z in zones)


def chercher_jooble(cfg, progres=sans_progres):
    """API Jooble (gratuite, clé à demander sur jooble.org/api/about)."""
    cle = os.environ.get("JOOBLE_KEY")
    if not cle:
        return None
    limite = datetime.now(timezone.utc) - timedelta(hours=cfg["fenetre_heures"])
    url = os.environ.get("JOOBLE_URL", "https://jooble.org/api/") + cle
    recherches = [(q, cfg["centre"]["nom"], str(cfg["rayon_km"]), "local") for q in cfg["requetes"]]
    if cfg.get("teletravail", True):
        recherches += [(q, "France", None, "teletravail") for q in cfg["requetes"]]
    out, erreurs = {}, []
    zones = zones_locales(cfg["centre"])
    for i, (q, ou, rayon, portee) in enumerate(recherches):
        etape, lib = f"jooble:{i}", "Jooble · " + nom_recherche(q, portee)
        progres(etape, lib, "en_cours", "")
        corps = {"keywords": q, "location": ou, "page": "1"}
        if rayon:
            corps["radius"] = rayon
        if not reserver_requete_jooble():
            progres(etape, lib, "erreur", f"quota du jour atteint ({JOOBLE_MAX_PAR_JOUR} requêtes)")
            if not out:
                raise RuntimeError(f"quota du jour atteint ({JOOBLE_MAX_PAR_JOUR} requêtes), reprise demain")
            break
        try:
            _, j = http(url, json.dumps(corps).encode(), {"Content-Type": "application/json"})
        except urllib.error.HTTPError as e:
            erreurs.append(e.code); print(f"  ! Jooble « {q} » : HTTP {e.code}", file=sys.stderr)
            progres(etape, lib, "erreur", f"HTTP {e.code}")
            if e.code == 429:  # limite atteinte : inutile d'insister
                break
            continue
        except Exception as e:
            erreurs.append(0); progres(etape, lib, "erreur", f"{type(e).__name__} : {e}")
            continue
        avant = len(out)
        for r in j.get("jobs", []):
            # L'index Jooble est international : on vérifie le pays.
            lieu = norm(r.get("location", ""))
            if not dans_zones(lieu, zones if portee == "local" else zones + ("france",)):
                continue
            d = iso(r.get("updated"))
            if not d or datetime.fromisoformat(d.replace("Z", "+00:00")) < limite:
                continue
            ajouter(out, {
                "id": "jb" + str(r.get("id")), "intitule": re.sub(r"<[^>]+>", "", r.get("title", "")),
                "description": re.sub(r"<[^>]+>", "", r.get("snippet", "")), "dateCreation": d,
                "lieuTravail": {"libelle": r.get("location", "")},
                "entreprise": {"nom": r.get("company", "")}, "typeContratLibelle": r.get("type", ""),
                "origineOffre": {"urlOrigine": r.get("link")}, "salaire": salaire_annuel(r.get("salary")),
                "salaire_max": salaire_haut(r.get("salary")),
                "_source": "Jooble" + (f" ({r['source']})" if r.get("source") else "")}, portee)
        recues, gardees = len(j.get("jobs", [])), len(out) - avant
        progres(etape, lib, "ok" if gardees else "manque",
                f"{gardees} nouvelle(s) offre(s) retenue(s) sur {recues}" if recues else "aucune offre")
        time.sleep(0.3)
    if erreurs and not out:
        raise RuntimeError("limite de requêtes atteinte (HTTP 429), réessayez plus tard" if 429 in erreurs
                           else f"HTTP {erreurs[0]} (vérifiez la clé Jooble)")
    return list(out.values())


def cle_offre(o):
    """Même annonce vue par deux sources : même poste, même entreprise, même lieu."""
    return (norm(o.get("intitule", "")).strip(), norm((o.get("entreprise") or {}).get("nom", "")).strip(),
            norm((o.get("lieuTravail") or {}).get("libelle", "")).split("-")[-1].strip()[:6])


def dedoublonner(offres):
    vus, res = set(), []
    for o in offres:
        cle = cle_offre(o)
        if cle not in vus:
            vus.add(cle); res.append(o)
    return res


def collecter(cfg, progres=sans_progres):
    """Retourne (offres, état de chaque source)."""
    offres, etats = [], []
    for nom, f in (("Adzuna", chercher_adzuna), ("Jooble", chercher_jooble)):
        try:
            r = f(cfg, progres)
        except Exception as e:
            etats.append({"nom": nom, "ok": False, "message": str(e)})
        else:
            if r is None:
                etats.append({"nom": nom, "ok": False, "message": "clé non renseignée dans .env"})
            else:
                offres += r
                etats.append({"nom": nom, "ok": True, "message": f"{len(r)} offres"})
        print(f"  {nom} : {etats[-1]['message']}")
        progres(f"source:{nom}", f"{nom} : bilan", "ok" if etats[-1]["ok"] else "erreur", etats[-1]["message"])
    uniques = dedoublonner(offres)
    progres("fusion", "Fusion des doublons", "ok", f"{len(uniques)} offre(s) unique(s) sur {len(offres)}")
    return uniques, etats


# ---------- Scoring ----------
# Technologies repérées dans les annonces pour signaler celles qui vous manquent.
TECHNOS = ["java", "javascript", "typescript", "php", "python", "c#", "c++", ".net", "asp.net", "kotlin", "swift",
           "golang", "rust", "ruby", "scala", "cobol", "delphi", "windev", "vba", "matlab", "labview", "abap", "sap",
           "salesforce", "angular", "react", "vue.js", "vuejs", "node", "symfony", "laravel", "django", "spring",
           "wordpress", "html", "css", "sql", "mysql", "postgresql", "mongodb", "docker", "kubernetes", "aws",
           "azure", "git", "linux", "devops", "android", "ios", "flutter", "qt", "opengl", "vulkan", "webgl",
           "unity", "unreal", "blender", "three.js"]
MOTS_GENERIQUES = {"developpeur", "developpement"}


def motif(mot):
    # Mot entier uniquement (évite « vr » dans « œuvre »).
    return r"(?<![a-z0-9])" + re.escape(mot) + r"s?(?![a-z0-9+#])"


NIVEAUX = ("bac", "licence", "master", "doctorat")
NOMS_NIVEAUX = {"bac": "Bac", "licence": "Licence", "master": "Master", "doctorat": "Doctorat"}
_NIVEAUX_TEXTE = (
    (re.compile(r"doctorat|\bph\.?d\b|bac ?\+ ?8"), 3),
    (re.compile(r"(?<!scrum )(?<!web)\bmaster\b|\bm2\b|(?:ecole|diplome|formation|cursus)s? (?:d'|de |en )?ingenieur|bac ?\+ ?[45]\b"), 2),
    (re.compile(r"licence|bachelor|\bbut\b|bac ?\+ ?3\b"), 1),
    (re.compile(r"\bbts\b|\bdut\b|bac ?\+ ?2\b|\bbac\b(?! ?\+)"), 0),
)
_EXPERIENCE = (
    re.compile(r"(\d{1,2}) ?(?:a|-) ?\d{1,2} ans? d'? ?experience"),
    re.compile(r"(\d{1,2}) ?\+? ?ans?(?: minimum)? d'? ?experience"),
    re.compile(r"experience\W+(?:[a-z']+\W+){0,3}?(\d{1,2})(?: ?(?:a|-|ou|/) ?\d{1,2})? ?\+? ?ans?\b"),
    re.compile(r"(\d{1,2}) ?\+? ?years"),
)


def experience_requise(texte):
    """Années d'expérience demandées par l'annonce (texte normalisé), ou None si elle n'en cite pas."""
    for motif_ in _EXPERIENCE:
        m = motif_.search(texte)
        if m and 0 < int(m.group(1)) <= 30:
            return int(m.group(1))
    return None


def niveau_requis(texte):
    """Niveau de formation minimal cité par l'annonce (texte normalisé), ou None. Le plus bas cité l'emporte."""
    trouves = [i for motif_, i in _NIVEAUX_TEXTE if motif_.search(texte)]
    return NIVEAUX[min(trouves)] if trouves else None


def score(offre, cfg):
    """(pourcentage, compétences trouvées, compétences manquantes).

    Part des compétences demandées que vous avez, pondérée par leur poids (1 à 10) :
    acquis / (acquis + pénalité). Une seule compétence citée : x 0,8. Aucune compétence cœur : 75 au plus.
    Le pourcentage vaut None si l'annonce ne cite aucune compétence reconnue.
    Le quatrième élément détaille le calcul pour la fenêtre d'explication.
    Trois critères ajoutent chacun +5 points si vous remplissez ce que l'annonce demande, -5 sinon :
    salaire minimum (haut de fourchette), années d'expérience et niveau de formation.
    Sans information dans l'annonce, ou salaire minimum à 0, le critère ne joue pas.
    Le résultat reste entre 0 et 100.
    """
    texte = norm(offre.get("intitule", "") + " " + offre.get("description", "") + " "
                 + " ".join(c.get("libelle", "") for c in offre.get("competences", []) or []))
    miennes, trouvees, poids_trouves, acquis, coeur = set(), [], [], 0.0, False
    coeurs = {norm(c).strip() for c in cfg["competences_coeur"]}
    for mot, poids in cfg["competences"].items():
        m = norm(mot).strip()
        if m in miennes:  # même mot avec ou sans accents
            continue
        miennes.add(m)
        if m in MOTS_GENERIQUES or not re.search(motif(m), texte):
            continue
        trouvees.append(mot.strip())
        poids_trouves.append({"nom": mot.strip(), "poids": poids, "coeur": m in coeurs})
        acquis += poids / 10
        coeur = coeur or m in coeurs
    manquantes = [t for t in TECHNOS if t not in miennes and re.search(motif(t), texte)]
    demandees = len(trouvees) + len(manquantes)
    if not demandees:
        return None, [], [], {"evalue": False}
    # 0,4 par technologie manquante, à comparer aux poids divisés par 10 (un poids 8 vaut 0,8).
    penalite = 0.4 * len(manquantes)
    base = 100 * acquis / (acquis + penalite)
    pct = base
    unique = demandees == 1
    if unique:  # une seule compétence citée : estimation peu fiable
        pct *= 0.8
    plafonne = not coeur and pct > 75
    if not coeur:  # aucune compétence cœur
        pct = min(pct, 75)
    # Critères annexes : chacun vaut +5 ou -5, et seulement si l'annonce donne l'information.
    minimum, propose = cfg.get("salaire_minimum", 0), offre.get("salaire_max")
    criteres = {}
    if minimum > 0 and propose:
        criteres["salaire"] = {"minimum": minimum, "propose": propose, "points": 5 if propose >= minimum else -5}
    # La page complète (si elle a pu être lue) contient les exigences que l'extrait de l'API coupe.
    complet = norm(offre.get("texte_complet") or "")
    annees, requis_ans = cfg.get("annees_experience", 0), experience_requise(texte + " " + complet)
    if requis_ans:
        criteres["experience"] = {"vous": annees, "requis": requis_ans, "points": 5 if annees >= requis_ans else -5}
    # Le niveau est cherché dans la description seule : « Ingénieur » dans un intitulé est un métier, pas un diplôme.
    niveau, requis_niv = cfg.get("niveau_formation", "bac"), niveau_requis(norm(offre.get("description", "") + " " + (offre.get("texte_complet") or "")))
    if requis_niv:
        criteres["formation"] = {"vous": niveau, "requis": requis_niv,
                                 "points": 5 if NIVEAUX.index(niveau) >= NIVEAUX.index(requis_niv) else -5}
    net = sum(c["points"] for c in criteres.values())
    # Répartition du résultat en segments pour la jauge : chaque compétence pèse sa part du pourcentage de base.
    part_coeur = sum(c["poids"] / 10 for c in poids_trouves if c["coeur"]) / acquis if acquis else 0
    requises, appreciees = pct * part_coeur, pct * (1 - part_coeur)
    bonus = max(0, min(net, 100 - pct))
    malus = min(-net, pct) if net < 0 else 0
    if malus and pct:  # le malus est retiré des segments, puis montré à la suite comme points perdus
        requises, appreciees = requises * (pct - malus) / pct, appreciees * (pct - malus) / pct
    pct += bonus - malus
    final = max(0, min(100, round(pct)))
    detail = {"evalue": True, "competences": poids_trouves, "manquantes": manquantes,
              "acquis": round(acquis, 2), "penalite": round(penalite, 2), "base": round(base),
              "unique": unique, "coeur": coeur, "plafonne": plafonne,
              "salaire": criteres.get("salaire"), "experience": criteres.get("experience"),
              "formation": criteres.get("formation"), "net": net,
              "segments": {"requises": round(requises, 1), "appreciees": round(appreciees, 1),
                           "bonus": round(bonus, 1), "malus": round(malus, 1)},
              "final": final}
    return final, trouvees, manquantes, detail


TELETRAVAIL = re.compile(r"full[ -]?remote|100 ?% ?(en )?(teletravail|remote|distanciel)|"
                         r"(teletravail|remote) (complet|total|integral|a 100|100)|"
                         r"(totalement|integralement|entierement) (a distance|en teletravail|en remote)")


def teletravail_complet(offre):
    return bool(TELETRAVAIL.search(norm(offre.get("intitule", "") + " " + offre.get("description", ""))))


# ---------- Mise en forme ----------
def distance(offre, cfg):
    lt = offre.get("lieuTravail") or {}
    if lt.get("latitude") is not None and lt.get("longitude") is not None:
        return round(haversine(cfg["centre"]["latitude"], cfg["centre"]["longitude"],
                               float(lt["latitude"]), float(lt["longitude"])))
    return None


def contact(offre):
    c = offre.get("contact") or {}
    mail = c.get("courriel") or ""
    m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", mail)
    tel = c.get("telephone") or ""
    if not m:
        m2 = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", c.get("coordonnees1", "") + " " + c.get("coordonnees2", ""))
        mail = m2.group(0) if m2 else ""
    else:
        mail = m.group(0)
    return c.get("nom", ""), mail, tel


def lien(offre):
    return (offre.get("origineOffre") or {}).get("urlOrigine") or ""


def source(offre):
    return offre.get("_source", "")


def titre_accepte(offre, cfg):
    """Vrai si l'intitulé contient un des mots acceptés ou un des mots-clés cherchés. Liste vide : tout passe.

    Un mot accepté est reconnu au début d'un mot (« programm » trouve « programmeur ») ;
    jusqu'à 3 lettres, il doit être le mot entier (« vr » ne trouve pas « VRD »).
    """
    mots = cfg.get("titres_acceptes")
    if not mots:
        return True
    intitule = norm(offre.get("intitule", ""))
    for mot in mots:
        parties = re.split(r"[ -]+", norm(mot).strip())
        fin = r"(?![a-z0-9])" if len("".join(parties)) <= 3 else ""
        if parties[0] and re.search(r"(?<![a-z0-9])" + "[ -]?".join(map(re.escape, parties)) + fin, intitule):
            return True
    return any(norm(q) in intitule for q in cfg["requetes"])


def preparer(offres, cfg, deja_vues):
    # Filtre les annonces brutes (distance, mots exclus, intitulé), les note et les met au format des pages.
    lignes = []
    for o in offres:
        d = distance(o, cfg)
        remote = teletravail_complet(o)
        garde_remote = remote and cfg.get("teletravail", True)
        loin = d is not None and d > cfg["rayon_km"] * 1.2
        if not garde_remote and (loin or o.get("_portee") == "teletravail"):
            continue
        titre = norm(o.get("intitule", "") + " " + o.get("typeContratLibelle", ""))
        if any(re.search(motif(norm(x)), titre) for x in cfg["mots_exclus"]):
            continue
        # Les API renvoient aussi des métiers sans rapport (infirmier, chef de chantier...).
        if not titre_accepte(o, cfg):
            continue
        pct, comps, manquantes, detail = score(o, cfg)
        nom, mail, tel = contact(o)
        date = datetime.fromisoformat(o["dateCreation"].replace("Z", "+00:00")).astimezone()
        lignes.append({
            "id": o["id"], "intitule": o.get("intitule", ""),
            "entreprise": (o.get("entreprise") or {}).get("nom", ""),
            "lieu": (o.get("lieuTravail") or {}).get("libelle", ""),
            "date": date, "distance": d, "score": pct, "detail": detail,
            "experience_requise": experience_requise(norm(o.get("intitule", "") + " " + o.get("description", "") + " " + (o.get("texte_complet") or ""))), "competences": comps,
            "manquantes": manquantes, "teletravail": remote, "salaire": o.get("salaire"),
            "candidats": o.get("nombreCandidats", "n/d"),  # rarement fourni par l'API
            "contact_nom": nom, "mail": mail, "tel": tel,
            "source": source(o), "lien": lien(o), "nouveau": o["id"] not in deja_vues,
            "contrat": o.get("typeContratLibelle", ""),
        })
    lignes.sort(key=lambda l: (-(l["score"] if l["score"] is not None else 20), l["distance"] if l["distance"] is not None else 999))
    return lignes


def jour(d):
    return ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"][d.weekday()] + " " + d.strftime("%d/%m %H:%M")


# ---------- Rapport en ligne de commande ----------
def html_page(lignes, cfg):
    e = html.escape
    rows = []
    for l in lignes:
        pct = l["score"] or 0
        couleur = "#1a7f37" if pct >= 60 else "#9a6700" if pct >= 35 else "#6e7781"
        contact_txt = " · ".join(x for x in [
            e(l["contact_nom"]),
            f'<a href="mailto:{e(l["mail"])}">{e(l["mail"])}</a>' if l["mail"] else "",
            e(l["tel"])] if x) or "n/d"
        rows.append(f"""<tr>
<td><b>{e(l['intitule'])}</b>{' <span class="new">NOUVEAU</span>' if l['nouveau'] else ''}
<br><small>{e(l['entreprise'])} · {e(l['contrat'])}</small></td>
<td>{jour(l['date'])}</td>
<td>{str(l['distance']) + ' km' if l['distance'] is not None else 'n/d'}<br><small>{e(l['lieu'])}</small></td>
<td><b style="color:{couleur}">{'?' if l['score'] is None else str(l['score']) + ' %'}</b><br><small>{e(', '.join(l['competences'][:6]))}</small></td>
<td>{e(str(l['candidats']))}</td>
<td>{contact_txt}</td>
<td>{e(l['source'])}</td>
<td><a href="{e(l['lien'])}" target="_blank">Ouvrir</a></td></tr>""")
    maintenant = datetime.now().strftime("%d/%m/%Y %H:%M")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Offres du {maintenant}</title><style>
body{{font:14px system-ui,sans-serif;margin:24px;color:#1f2328}}
table{{border-collapse:collapse;width:100%}} th,td{{border-bottom:1px solid #d0d7de;padding:8px 10px;text-align:left;vertical-align:top}}
th{{background:#f6f8fa;position:sticky;top:0}} small{{color:#656d76}}
.new{{background:#ddf4ff;color:#0969da;border-radius:10px;padding:1px 7px;font-size:11px}}
</style></head><body>
<h2>{len(lignes)} offres (moins de {cfg['fenetre_heures']} h, télétravail complet ou rayon {cfg['rayon_km']} km autour de {e(cfg['centre']['nom'])})</h2>
<p><small>Généré le {maintenant}. Compatibilité = estimation par mots-clés, triée du plus au moins compatible.</small></p>
<table><tr><th>Poste</th><th>Apparue le</th><th>Distance</th><th>Compatibilité</th><th>Candidats</th>
<th>Recruteur</th><th>Source</th><th>Annonce</th></tr>
{''.join(rows) or '<tr><td colspan=8>Aucune offre correspondante aujourd\'hui.</td></tr>'}
</table></body></html>"""


def demo_offres():
    now = datetime.now(timezone.utc)
    f = lambda h: (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"id": "DEMO1", "intitule": "Développeur Unity / réalité virtuelle", "description": "Simulations VR en C# sous Unity, shaders.",
         "dateCreation": f(5), "lieuTravail": {"libelle": "21 - DIJON", "latitude": 47.32, "longitude": 5.04},
         "entreprise": {"nom": "Studio Exemple"}, "typeContratLibelle": "CDI",
         "contact": {"nom": "Mme Martin", "courriel": "rh@exemple.fr", "telephone": "03 80 00 00 00"},
         "origineOffre": {"origine": "1", "urlOrigine": "https://example.org/1"}},
        {"id": "DEMO2", "intitule": "Développeur web JavaScript", "description": "React, Node, Three.js apprécié.",
         "dateCreation": f(30), "lieuTravail": {"libelle": "21 - QUETIGNY", "latitude": 47.31, "longitude": 5.1},
         "entreprise": {"nom": "Agence Web"}, "typeContratLibelle": "CDI",
         "origineOffre": {"origine": "2", "partenaires": [{"nom": "APEC"}], "urlOrigine": "https://example.org/2"}},
        {"id": "DEMO3", "intitule": "Développeur Java", "description": "Spring.", "dateCreation": f(10),
         "lieuTravail": {"libelle": "21 - DIJON", "latitude": 47.3, "longitude": 5.0}, "typeContratLibelle": "CDI",
         "origineOffre": {"origine": "1"}},
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="données fictives, sans API")
    ap.add_argument("--no-open", action="store_true", help="ne pas ouvrir le navigateur")
    a = ap.parse_args()
    charger_env()
    cfg = charger_config()
    deja = set(json.loads(VUES.read_text())) if VUES.exists() else set()
    offres = demo_offres() if a.demo else collecter(cfg)[0]
    lignes = preparer(offres, cfg, deja)
    SORTIE.mkdir(exist_ok=True)
    base = SORTIE / f"offres_{datetime.now():%Y-%m-%d}"
    base.with_suffix(".html").write_text(html_page(lignes, cfg), encoding="utf-8")
    with open(base.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Poste", "Entreprise", "Date", "Distance km", "Compatibilité %", "Candidats", "Recruteur", "Mail", "Téléphone", "Source", "Lien"])
        for l in lignes:
            w.writerow([l["intitule"], l["entreprise"], l["date"].strftime("%Y-%m-%d %H:%M"), l["distance"], l["score"],
                        l["candidats"], l["contact_nom"], l["mail"], l["tel"], l["source"], l["lien"]])
    if not a.demo:
        VUES.write_text(json.dumps(sorted(deja | {l["id"] for l in lignes})))
    print(f"{len(lignes)} offres retenues sur {len(offres)} -> {base.with_suffix('.html')}")
    if not a.no_open:
        webbrowser.open(base.with_suffix(".html").as_uri())


if __name__ == "__main__":
    main()
