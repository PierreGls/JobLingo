"""Données de l'application : offres en cache, suivi, historique, statistiques, profil."""
import json, os, re, threading, urllib.parse, uuid
from collections import Counter
from datetime import date, datetime, timedelta

import offres as o

CACHE = o.ICI / "offres_cache.json"
SUIVI = o.ICI / "suivi.json"
CONFIG = o.ICI / "config.json"
HISTORIQUE = o.ICI / "historique.json"
SERIE = o.ICI / "serie.json"             # série de jours consécutifs avec actualisation
SUPPRIMEES = o.ICI / "supprimees.json"   # annonces supprimées : elles ne reviennent pas à l'actualisation
OUBLI_SUPPRIMEES_JOURS = 60               # une annonce n'est plus dans les résultats des API après ce délai
CV = o.ICI / "cv" / "cv.pdf"
STATUTS = ("interessante", "postule", "relance", "ignoree")
SOURCES = ("Adzuna", "Jooble")
CONSERVATION_MAX_DEFAUT = 300   # annonces conservées au maximum
CONSERVATION_MOIS_DEFAUT = 3    # durée maximale de conservation, en mois
VERROU = threading.Lock()      # fichiers
COLLECTE = threading.Lock()    # une seule actualisation à la fois
ANNULATION = threading.Event() # demande d'arrêt de l'actualisation en cours


class Annulee(BaseException):
    """Hors de Exception : les « except Exception » de la collecte ne doivent pas l'intercepter."""


def lire(f, defaut):
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else defaut


def ecrire(f, donnees):
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, f)


def maintenant():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def cache_vide():
    return {"date": None, "offres": [], "sources": [], "nouvelles": []}


# ---------- Lecture ----------
def lignes_offres(cfg, suivi, cache):
    """Offres affichées : celles de la dernière collecte plus toutes les offres suivies."""
    brutes = {x["id"]: x for x in cache["offres"]}
    for i, s in suivi.items():
        brutes.setdefault(i, s["offre"])
    # « courantes » : annonces de la dernière recherche ; les autres viennent de l'archive.
    actuelles = set(cache["courantes"] if "courantes" in cache else (x["id"] for x in cache["offres"]))
    lignes = o.preparer(list(brutes.values()), cfg, set(brutes) - set(cache["nouvelles"]))
    # Une offre suivie ne doit pas disparaître à cause d'un filtre.
    presentes = {l["id"] for l in lignes}
    for i, s in suivi.items():
        if i not in presentes:
            lieu = {"libelle": (s["offre"].get("lieuTravail") or {}).get("libelle", "")}
            lignes += o.preparer([{**s["offre"], "_portee": "local", "lieuTravail": lieu}],
                                 {**cfg, "mots_exclus": [], "titres_acceptes": []}, {i})
    for l in lignes:
        s = suivi.get(l["id"], {})
        manuel = s.get("manuel", False)
        l["date"] = l["date"].isoformat()
        l["statut"] = s.get("statut", "")
        l["notes"] = s.get("notes", "")
        l["date_postule"] = s.get("date_postule")
        l["date_relance"] = s.get("date_relance")
        l["manuel"] = manuel
        l["expiree"] = not manuel and l["id"] not in actuelles
        l["nouveau"] = l["nouveau"] and not manuel
    return lignes


# Candidatures au statut « Postulé » depuis au moins `jours` jours, les plus anciennes d'abord.
def a_relancer(lignes, jours):
    res = []
    for l in lignes:
        if l["statut"] == "postule" and l["date_postule"]:
            age = (datetime.now().astimezone() - datetime.fromisoformat(l["date_postule"])).days
            if age >= jours:
                res.append({"id": l["id"], "intitule": l["intitule"], "entreprise": l["entreprise"], "jours": age})
    return sorted(res, key=lambda x: -x["jours"])


def candidatures_par_semaine(lignes, semaines=8):
    """Candidatures envoyées chaque semaine (du lundi), semaines vides comprises."""
    lundi = lambda d: d - timedelta(days=d.weekday())
    compte = Counter(lundi(datetime.fromisoformat(l["date_postule"]).date()) for l in lignes if l["date_postule"])
    ce_lundi = lundi(date.today())
    return [{"debut": d.isoformat(), "nombre": compte[d]}
            for d in (ce_lundi - timedelta(weeks=i) for i in range(semaines - 1, -1, -1))]


# « Courantes » : annonces de la dernière recherche, hors ajouts manuels et offres ignorées.
def statistiques(lignes, historique):
    courantes = [l for l in lignes if not l["expiree"] and not l["manuel"] and l["statut"] != "ignoree"]
    demandees = Counter()
    miennes = set()
    for l in courantes:
        demandees.update(l["competences"] + l["manquantes"])
        miennes.update(l["competences"])
    salaires = [l["salaire"] for l in courantes if l["salaire"]]
    return {
        "postulees": sum(l["statut"] in ("postule", "relance") for l in lignes),
        "relancees": sum(l["statut"] == "relance" for l in lignes),
        "historique": historique[-20:],
        "semaines": candidatures_par_semaine(lignes),
        "competences": [{"nom": n, "nombre": c, "acquise": n in miennes} for n, c in demandees.most_common(12)],
        "salaire": round(sum(salaires) / len(salaires)) if salaires else None,
        "salaires_connus": len(salaires),
        "offres_courantes": len(courantes),
    }


def serie_continue(dernier, jour):
    """Vrai si aucun jour de semaine (lundi-vendredi) n'a été sauté entre `dernier` et `jour` : le week-end ne coupe pas la série."""
    sautes = (dernier + timedelta(days=i) for i in range(1, (jour - dernier).days))
    return not any(d.weekday() < 5 for d in sautes)


def serie_en_cours():
    """Série affichée (0 si un jour de semaine a été manqué) et semaine en cours, du lundi au dimanche."""
    d = lire(SERIE, {})
    aujourdhui = date.today()
    faits = set(d.get("jours_faits", []))
    if d.get("dernier"):
        faits.add(d["dernier"])
    dernier = date.fromisoformat(d["dernier"]) if d.get("dernier") else None
    lundi = aujourdhui - timedelta(days=aujourdhui.weekday())
    semaine = [{"lettre": "LMMJVSD"[i], "fait": (lundi + timedelta(days=i)).isoformat() in faits,
                "aujourdhui": i == aujourdhui.weekday(), "weekend": i >= 5} for i in range(7)]
    jours = d["jours"] if dernier and serie_continue(dernier, aujourdhui) else 0
    return {"jours": jours, "aujourdhui": dernier == aujourdhui, "semaine": semaine}


def compter_serie():
    """+1 par jour calendaire actualisé ; plusieurs actualisations le même jour ne comptent qu'une fois."""
    d, aujourdhui = lire(SERIE, {}), date.today()
    if d.get("dernier") == aujourdhui.isoformat():
        return
    continue_ = d.get("dernier") and serie_continue(date.fromisoformat(d["dernier"]), aujourdhui)
    faits = sorted(set(d.get("jours_faits", [])) | ({d["dernier"]} if d.get("dernier") else set()) | {aujourdhui.isoformat()})[-30:]
    ecrire(SERIE, {"dernier": aujourdhui.isoformat(), "jours": d.get("jours", 0) + 1 if continue_ else 1, "jours_faits": faits})


def masquees_par_titre(offres, cfg):
    """Annonces conservées que seul le filtre sur l'intitulé écarte."""
    refusees = [x for x in offres if not o.titre_accepte(x, cfg)]
    return len(o.preparer(refusees, {**cfg, "titres_acceptes": []}, set()))


def etat():
    """Tout ce que les pages affichent. Le match est recalculé à chaque fois."""
    cfg, suivi = lire(CONFIG, {}), lire(SUIVI, {})
    cache = lire(CACHE, cache_vide())
    lignes = lignes_offres(cfg, suivi, cache)
    return {
        "offres": lignes,
        "date": cache["date"],
        "serie": serie_en_cours(),
        # Les caches d'avant le déplacement du quota contiennent encore « (13/100 requêtes aujourd'hui) ».
        "sources": [{**s, "message": re.sub(r" \(\d+/\d+ requêtes aujourd'hui\)", "", s["message"])} for s in cache["sources"] if s["nom"] in SOURCES],
        "quota": {"utilise": o.requetes_jooble_du_jour(), "max": o.JOOBLE_MAX_PAR_JOUR},
        "quota_adzuna": {"utilise": o.requetes_du_jour(o.QUOTA_ADZUNA), "max": o.ADZUNA_MAX_PAR_JOUR},
        "relances": a_relancer(lignes, cfg["relance_jours"]),
        "stats": statistiques(lignes, lire(HISTORIQUE, [])),
        "profil": {
            "competences": cfg["competences"], "coeur": cfg["competences_coeur"],
            "ville": cfg["centre"]["nom"], "rayon_km": cfg["rayon_km"], "teletravail": cfg["teletravail"],
            "categorie_informatique": cfg.get("categorie_informatique", False),
            "jours": cfg["fenetre_heures"] // 24, "relance_jours": cfg["relance_jours"],
            "conservation_max": cfg.get("conservation_max", CONSERVATION_MAX_DEFAUT),
            "conservation_mois": cfg.get("conservation_mois", CONSERVATION_MOIS_DEFAUT),
            "salaire_minimum": cfg.get("salaire_minimum", 0),
            "annees_experience": cfg.get("annees_experience", 0),
            "niveau_formation": cfg.get("niveau_formation", "bac"),
            "conservees": len(cache["offres"]),
            "requetes": cfg["requetes"], "exclus": cfg["mots_exclus"],
            "titres": cfg.get("titres_acceptes", []),
            "masquees_par_titre": masquees_par_titre(cache["offres"], cfg),
            "cv": datetime.fromtimestamp(CV.stat().st_mtime).strftime("%d/%m/%Y") if CV.exists() else None,
        },
    }


# ---------- Écriture ----------
def date_annonce(offre):
    return datetime.fromisoformat(offre["dateCreation"].replace("Z", "+00:00"))


def purger(offres, cfg, protegees):
    """Garde les annonces de moins de N mois, dans la limite de M ; les plus anciennes partent d'abord.

    Les annonces suivies (statut ou note) ne sont jamais supprimées.
    """
    limite = datetime.now().astimezone() - timedelta(days=round(cfg.get("conservation_mois", CONSERVATION_MOIS_DEFAUT) * 30.44))
    gardees = [x for x in offres if x["id"] in protegees or date_annonce(x) >= limite]
    libres = sorted((x for x in gardees if x["id"] not in protegees), key=date_annonce, reverse=True)
    supprimees = {x["id"] for x in libres[cfg.get("conservation_max", CONSERVATION_MAX_DEFAUT):]}
    return [x for x in gardees if x["id"] not in supprimees]


def actualiser(progres=o.sans_progres):
    cfg = lire(CONFIG, {})

    def verifier_annulation():
        if ANNULATION.is_set():
            raise Annulee

    def progres_annulable(*etape):
        verifier_annulation()
        progres(*etape)

    # La collecte est lente : elle se fait hors du verrou pour que l'application reste utilisable.
    offres, sources = o.collecter(cfg, progres_annulable)
    with VERROU:
        # Dernier point d'arrêt : une fois l'enregistrement commencé, il va jusqu'au bout.
        verifier_annulation()
        ancien = lire(CACHE, cache_vide())
        if not any(s["ok"] for s in sources):
            # Rien n'a répondu : on garde les offres précédentes.
            ecrire(CACHE, {**ancien, "sources": sources})
            progres("enregistrement", "Enregistrement", "erreur", "aucune source n'a répondu : les offres précédentes sont conservées")
            return
        # Les annonces supprimées par l'utilisateur ne reviennent pas, même sous un autre identifiant.
        supprimees = supprimees_recentes()
        ids_supprimes, cles_supprimees = {x["id"] for x in supprimees}, {tuple(x["cle"]) for x in supprimees}
        offres = [x for x in offres if x["id"] not in ids_supprimes and o.cle_offre(x) not in cles_supprimees]
        ecrire(SUPPRIMEES, supprimees)
        progres("suppressions", "Annonces que vous avez supprimées", "ok", f"{len(supprimees)} écartée(s) des résultats")
        vues = set(lire(o.VUES, []))
        ids = [x["id"] for x in offres]
        nouvelles = [i for i in ids if i not in vues]
        # Les annonces précédentes sont conservées, avec les nouvelles en tête (les doublons disparaissent).
        lus = {x["id"]: x for x in ancien["offres"] if "texte_essai" in x}  # pages déjà lues, à ne pas perdre
        offres = [{**x, **{k: lus[x["id"]][k] for k in ("texte_essai", "texte_complet")}} if x["id"] in lus else x for x in offres]
        archive = o.dedoublonner(offres + [x for x in ancien["offres"] if x["id"] not in set(ids)])
        archive = purger(archive, cfg, set(lire(SUIVI, {})))
        ecrire(CACHE, {"date": maintenant(), "offres": archive, "courantes": ids, "sources": sources, "nouvelles": nouvelles})
        ecrire(o.VUES, sorted(vues | set(ids)))
        compter_serie()
        progres("enregistrement", "Enregistrement", "ok", f"{len(archive)} annonce(s) conservée(s), dont {len(nouvelles)} nouvelle(s)")
        retenues = o.preparer(offres, cfg, vues)
        par_source = Counter(l["source"].split(" (")[0] for l in retenues)
        historique = lire(HISTORIQUE, [])
        historique.append({"date": maintenant(), "total": len(retenues),
                           "nouvelles": sum(l["nouveau"] for l in retenues),
                           "sources": {n: par_source.get(n, 0) for n in SOURCES}})
        ecrire(HISTORIQUE, historique[-200:])
        progres("historique", "Statistiques", "ok", f"{len(retenues)} offre(s) retenue(s) après filtrage")


# Les dates suivent le statut : revenir en arrière efface la date devenue fausse.
def dater(s, statut):
    s["statut"] = statut
    if statut in ("postule", "relance"):
        s.setdefault("date_postule", maintenant())
    else:
        s.pop("date_postule", None)
    if statut == "relance":
        s.setdefault("date_relance", maintenant())
    else:
        s.pop("date_relance", None)


def vider_cache():
    """Efface les annonces conservées. Le suivi, l'historique et les offres déjà vues restent."""
    with VERROU:
        ecrire(CACHE, cache_vide())


def suivre(corps):
    """Change le statut et/ou les notes d'une offre."""
    i = corps["id"]
    statut, notes = corps.get("statut"), corps.get("notes")
    if statut and statut not in STATUTS:
        raise ValueError("statut inconnu")
    with VERROU:
        suivi = lire(SUIVI, {})
        s = suivi.get(i)
        if not s:
            offre = next((x for x in lire(CACHE, cache_vide())["offres"] if x["id"] == i), None)
            if not offre:
                raise ValueError("offre inconnue")
            s = {"statut": "", "offre": offre}
        if statut is not None:
            dater(s, statut)
        if notes is not None:
            s["notes"] = str(notes)[:5000]
        # Sans statut ni note, il n'y a plus rien à suivre (sauf offre ajoutée à la main).
        if s["statut"] or s.get("notes") or s.get("manuel"):
            suivi[i] = s
        else:
            suivi.pop(i, None)
        ecrire(SUIVI, suivi)


def ajouter_manuelle(corps):
    champ = lambda n, maxi=300: str(corps.get(n) or "").strip()[:maxi]
    intitule, lien, statut = champ("intitule"), champ("lien", 2000), champ("statut")
    if not intitule:
        raise ValueError("l'intitulé du poste est obligatoire")
    if lien and urllib.parse.urlsplit(lien).scheme not in ("http", "https"):
        raise ValueError("le lien doit commencer par http:// ou https://")
    if statut and statut not in STATUTS:
        raise ValueError("statut inconnu")
    offre = {"id": "man" + uuid.uuid4().hex[:12], "intitule": intitule, "description": champ("description", 20000),
             "dateCreation": maintenant(), "lieuTravail": {"libelle": champ("lieu")},
             "entreprise": {"nom": champ("entreprise")}, "typeContratLibelle": champ("contrat"),
             "origineOffre": {"urlOrigine": lien}, "salaire": o.salaire_annuel(champ("salaire")),
             "salaire_max": o.salaire_haut(champ("salaire")),
             "_source": "Ajout manuel", "_portee": "local"}
    with VERROU:
        suivi = lire(SUIVI, {})
        if lien and any(x["offre"].get("origineOffre", {}).get("urlOrigine") == lien for x in suivi.values()):
            raise ValueError("cette annonce est déjà dans votre suivi")
        s = {"statut": "", "offre": offre, "manuel": True, "notes": champ("notes", 5000)}
        dater(s, statut)
        suivi[offre["id"]] = s
        ecrire(SUIVI, suivi)


def supprimees_recentes():
    limite = datetime.now().astimezone() - timedelta(days=OUBLI_SUPPRIMEES_JOURS)
    return [x for x in lire(SUPPRIMEES, []) if datetime.fromisoformat(x["date"]) >= limite]


def supprimer(corps):
    """Supprime une offre ignorée ou ajoutée à la main. Les autres doivent d'abord être ignorées."""
    i = corps["id"]
    with VERROU:
        suivi = lire(SUIVI, {})
        s = suivi.get(i)
        if not s or not (s.get("manuel") or s["statut"] == "ignoree"):
            raise ValueError("seules les offres ignorées ou ajoutées à la main peuvent être supprimées")
        retirer(suivi, [i])


def vider_ignorees():
    """Supprime d'un coup toutes les offres ignorées."""
    with VERROU:
        suivi = lire(SUIVI, {})
        retirer(suivi, [i for i, s in suivi.items() if s["statut"] == "ignoree"])


def retirer(suivi, ids):
    """Efface ces offres du suivi (VERROU déjà pris)."""
    retirees = {i: suivi.pop(i) for i in ids}
    ecrire(SUIVI, suivi)
    annonces = {i: s for i, s in retirees.items() if not s.get("manuel")}
    if not annonces:
        return
    # On retire les annonces de l'archive et on retient leur identité pour qu'elles ne reviennent pas.
    cache = lire(CACHE, cache_vide())
    cache["offres"] = [x for x in cache["offres"] if x["id"] not in annonces]
    ecrire(CACHE, cache)
    ecrire(SUPPRIMEES, supprimees_recentes()
           + [{"id": i, "cle": list(o.cle_offre(s["offre"])), "date": maintenant()} for i, s in annonces.items()])


def liste(valeur):
    return list(dict.fromkeys(str(x).strip() for x in valeur if str(x).strip()))


def choix(valeur, autorises):
    valeur = int(valeur)
    if valeur not in autorises:
        raise ValueError("valeur non proposée : " + ", ".join(map(str, autorises)))
    return valeur


def entier(valeur, mini, maxi):
    return max(mini, min(maxi, int(valeur)))


def entier_strict(valeur, mini, maxi, nom):
    """Entier exact dans [mini, maxi] : refuse décimaux, négatifs et texte."""
    if isinstance(valeur, bool) or not re.fullmatch(r"\d+", str(valeur).strip()):
        raise ValueError(f"{nom} : entier positif attendu")
    n = int(str(valeur).strip())
    if not mini <= n <= maxi:
        raise ValueError(f"{nom} : entre {mini} et {maxi}")
    return n


# ---------- Profil ----------
def changer_competences(corps):
    nouvelles = {}
    for nom, poids in corps["competences"].items():
        nom = nom.lower()
        if nom.strip():
            nouvelles[nom] = entier(poids, 1, 10)
    if not nouvelles:
        raise ValueError("la liste de compétences est vide")
    with VERROU:
        cfg = lire(CONFIG, {})
        cfg["competences"] = nouvelles
        cfg["competences_coeur"] = [c for c in corps["coeur"] if c in nouvelles]
        ecrire(CONFIG, cfg)


def changer_profil(corps, trouver_ville):
    requetes, ville = liste(corps["requetes"]), str(corps["ville"]).strip()
    salaire_minimum = entier_strict(corps.get("salaire_minimum", 0), 0, 1_000_000, "salaire minimum")
    annees = entier_strict(corps.get("annees_experience", 0), 0, 60, "années d'expérience")
    niveau = corps.get("niveau_formation", "bac")
    if niveau not in o.NIVEAUX:
        raise ValueError("niveau de formation inconnu")
    if not requetes:
        raise ValueError("indiquez au moins un mot-clé de recherche")
    centre = lire(CONFIG, {})["centre"]
    if ville.lower() != centre["nom"].lower():
        centre = trouver_ville(ville)
    with VERROU:
        cfg = lire(CONFIG, {})
        cfg.update(centre=centre, requetes=requetes, mots_exclus=liste(corps["exclus"]),
                   titres_acceptes=liste(corps.get("titres", cfg.get("titres_acceptes", []))),
                   rayon_km=entier(corps["rayon_km"], 1, 200), teletravail=bool(corps["teletravail"]), categorie_informatique=bool(corps.get("categorie_informatique", False)),
                   fenetre_heures=24 * entier(corps["jours"], 1, 60),
                   relance_jours=entier(corps["relance_jours"], 1, 90),
                   salaire_minimum=salaire_minimum, annees_experience=annees, niveau_formation=niveau,
                   conservation_max=choix(corps["conservation_max"], (100, 300, 500)),
                   conservation_mois=choix(corps["conservation_mois"], (1, 3, 5)))
        ecrire(CONFIG, cfg)
