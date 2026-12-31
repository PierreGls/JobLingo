"""Import d'une annonce depuis son lien, d'une ville et d'un CV."""
import html, io, ipaddress, json, re, socket, sys, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from html.parser import HTMLParser

import offres as o
import suivi

TAILLE_MAX_PAGE = 3_000_000
# Termes proposés depuis le CV, en plus des technologies reconnues dans les annonces.
TERMES_CV = o.TECHNOS + ["réalité virtuelle", "réalité augmentée", "réalité mixte", "webxr", "openxr", "arkit",
                         "arcore", "shader", "hlsl", "photoshop", "figma", "3ds max", "maya", "after effects",
                         "substance painter", "c", "jquery", "express", "next.js", "firebase", "rest", "api",
                         "json", "scrum", "jira", "godot", "photon"]


# ---------- Annonce ----------
# Le lien vient de l'utilisateur : sans ce contrôle, l'application pourrait interroger le réseau local.
def verifier_url(url):
    """N'autorise que les pages web publiques (pas ce PC ni le réseau local)."""
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("collez un lien commençant par http:// ou https://")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except OSError:
        raise ValueError("adresse introuvable")
    if not all(ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise ValueError("ce lien ne mène pas à un site public")


# Une redirection peut elle aussi viser une adresse interne : on la revérifie.
class Redirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        verifier_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def telecharger(url):
    verifier_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MesOffres/1.0)",
                                               "Accept-Language": "fr"})
    with urllib.request.build_opener(Redirection).open(req, timeout=20) as r:
        corps = r.read(TAILLE_MAX_PAGE)
        return corps.decode(r.headers.get_content_charset() or "utf-8", "replace")


# Ne retient d'une page que les balises meta, le titre et les données structurées (JSON-LD).
class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.jsonld, self.titre, self.dans = {}, [], "", None

    def handle_starttag(self, balise, attrs):
        a = dict(attrs)
        if balise == "meta" and a.get("content"):
            self.meta[a.get("property") or a.get("name")] = a["content"]
        elif balise == "script" and a.get("type") == "application/ld+json":
            self.dans = "jsonld"; self.jsonld.append("")
        elif balise == "title":
            self.dans = "titre"

    def handle_endtag(self, balise):
        if balise in ("script", "title"):
            self.dans = None

    def handle_data(self, data):
        if self.dans == "jsonld":
            self.jsonld[-1] += data
        elif self.dans == "titre":
            self.titre += data


def texte(valeur):
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", html.unescape(str(valeur or "")))
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def offres_emploi(noeud):
    """Cherche les objets JobPosting dans des données JSON-LD."""
    if isinstance(noeud, list):
        for n in noeud:
            yield from offres_emploi(n)
    elif isinstance(noeud, dict):
        t = noeud.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            yield noeud
        yield from offres_emploi(noeud.get("@graph", []))


def premier(v):
    return (v[0] if v else {}) if isinstance(v, list) else v


def dico(v):
    v = premier(v)
    return v if isinstance(v, dict) else {}


# Préfère les données structurées « JobPosting » ; sinon, se contente du titre et du résumé.
def analyser(page_html):
    p = Page(); p.feed(page_html)
    for bloc in p.jsonld:
        try:
            donnees = json.loads(bloc, strict=False)
        except ValueError:
            continue
        for j in offres_emploi(donnees):
            adresse = dico(dico(j.get("jobLocation")).get("address"))
            base = dico(j.get("baseSalary"))
            valeur = base.get("value")
            montants = [dico(valeur).get(k) for k in ("minValue", "maxValue", "value")] if isinstance(valeur, dict) else [valeur]
            salaire = o.salaire_annuel(*[m for m in montants if m])
            return {"intitule": texte(j.get("title")), "entreprise": texte(dico(j.get("hiringOrganization")).get("name")),
                    "lieu": texte(adresse.get("addressLocality")), "description": texte(j.get("description")),
                    "salaire": str(salaire or ""), "contrat": texte(premier(j.get("employmentType")) or ""),
                    "complet": True}
    return {"intitule": texte(p.meta.get("og:title") or p.titre), "entreprise": "", "lieu": "", "salaire": "",
            "contrat": "", "description": texte(p.meta.get("og:description") or p.meta.get("description")),
            "complet": False}


def lire_annonce(url):
    try:
        page = telecharger(url)
    except ValueError:
        raise
    except Exception:
        raise ValueError("ce site refuse la lecture automatique : remplissez le formulaire et collez le texte de l'annonce")
    return analyser(page)


def message_erreur_page(e):
    """Explique en français pourquoi la page n'a pas pu être lue."""
    if isinstance(e, ValueError):
        return str(e)
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403, 429):
            return f"Le site refuse la lecture automatique (HTTP {e.code})."
        if e.code in (404, 410):
            return f"Annonce introuvable (HTTP {e.code}) : elle a peut-être expiré."
        return f"Le site a répondu par une erreur HTTP {e.code}."
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "Le site met trop de temps à répondre."
    if isinstance(e, urllib.error.URLError):
        return f"Impossible de joindre le site : {e.reason}."
    return f"Lecture impossible ({type(e).__name__})."


CHAMPS_LECTURE = (("intitule", "Poste"), ("entreprise", "Entreprise"), ("lieu", "Lieu"),
                  ("contrat", "Contrat"), ("salaire", "Salaire annuel"), ("description", "Texte de l'annonce"))


def etapes_lecture(url, pause=0.12):
    """Lit une annonce en annonçant chaque étape.

    Produit des événements {"etape", "libelle", "etat", "detail"} (état : en_cours, ok, manque ou erreur),
    puis {"fin": résultat} ou {"erreur": message}.
    """
    def evt(etape, libelle, etat, detail=""):
        return {"etape": etape, "libelle": libelle, "etat": etat, "detail": detail}

    yield evt("lien", "Vérification du lien", "en_cours")
    try:
        verifier_url(url)
    except Exception as e:
        m = message_erreur_page(e)
        yield evt("lien", "Vérification du lien", "erreur", m)
        yield {"erreur": m}
        return
    yield evt("lien", "Vérification du lien", "ok", urllib.parse.urlsplit(url).hostname)

    yield evt("page", "Téléchargement de la page", "en_cours")
    try:
        page = telecharger(url)
    except Exception as e:
        m = message_erreur_page(e)
        yield evt("page", "Téléchargement de la page", "erreur", m)
        yield {"erreur": m + " Remplissez le formulaire et collez le texte de l'annonce."}
        return
    yield evt("page", "Téléchargement de la page", "ok", f"{max(1, len(page) // 1000)} Ko reçus")

    yield evt("analyse", "Analyse de l'annonce", "en_cours")
    try:
        resultat = analyser(page)
    except Exception as e:
        m = f"La page n'a pas pu être analysée ({type(e).__name__})."
        yield evt("analyse", "Analyse de l'annonce", "erreur", m)
        yield {"erreur": m + " Remplissez le formulaire et collez le texte de l'annonce."}
        return
    if resultat["complet"]:
        yield evt("analyse", "Analyse de l'annonce", "ok", "données structurées de l'annonce trouvées")
    else:
        yield evt("analyse", "Analyse de l'annonce", "manque", "lecture partielle : titre et résumé seulement")

    for cle, libelle in CHAMPS_LECTURE:
        time.sleep(pause)
        valeur = str(resultat.get(cle) or "").strip()
        if valeur:
            detail = f"{len(valeur)} caractères" if cle == "description" else (valeur if len(valeur) <= 60 else valeur[:57] + "…")
            yield evt(cle, libelle, "ok", detail)
        else:
            yield evt(cle, libelle, "manque", "non trouvé")
    yield {"fin": resultat}


# ---------- Lecture des pages d'annonces (au mieux, lentement) ----------
LECTURE = o.ICI / "lecture_pages.json"   # {"bloque_jusqua": ...} : pause après un refus du site
ENRICHISSEMENT = threading.Lock()
LECTURES_PAR_PASSE = 8     # annonces lues au plus à chaque actualisation
PAUSE_LECTURE = 3.0        # secondes entre deux pages
PAUSE_APRES_REFUS_H = 6    # heures sans rien lire après un refus (HTTP 403 ou 429)


def url_annonce(offre):
    """Adresse de la page complète : les liens Adzuna « land/ad » mènent à la même annonce que « details »."""
    u = (offre.get("origineOffre") or {}).get("urlOrigine") or ""
    m = re.match(r"https://www\.adzuna\.fr/(?:land/ad|details)/(\d+)", u)
    return f"https://www.adzuna.fr/details/{m.group(1)}" if m else u


def enrichir_offres():
    """Lit la page complète de quelques annonces affichées pour y trouver expérience et formation demandées.

    Ne contourne rien : une page à la fois, avec pause, et arrêt de plusieurs heures dès que le site refuse.
    Chaque annonce n'est essayée qu'une fois ; le texte lu est gardé dans le cache (« texte_complet »).
    """
    if not ENRICHISSEMENT.acquire(blocking=False):
        return
    try:
        maintenant = datetime.now().astimezone()
        bloque = suivi.lire(LECTURE, {}).get("bloque_jusqua")
        if bloque and maintenant < datetime.fromisoformat(bloque):
            return
        cache = suivi.lire(suivi.CACHE, suivi.cache_vide())
        par_id = {x["id"]: x for x in cache["offres"]}
        a_lire = [par_id[l["id"]] for l in suivi.etat()["offres"]
                  if l["id"] in par_id and "texte_essai" not in par_id[l["id"]]][:LECTURES_PAR_PASSE]
        for k, offre in enumerate(a_lire):
            if k:
                time.sleep(PAUSE_LECTURE)
            texte_page = ""
            try:
                r = analyser(telecharger(url_annonce(offre)))
                texte_page = r["description"] if r["complet"] else ""
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    suivi.ecrire(LECTURE, {"bloque_jusqua": (maintenant + timedelta(hours=PAUSE_APRES_REFUS_H)).isoformat(timespec="seconds")})
                    return
            except (urllib.error.URLError, TimeoutError, OSError):
                continue  # panne réseau : on réessaiera
            except ValueError:
                pass      # adresse refusée ou page illisible : inutile de réessayer
            with suivi.VERROU:
                cache = suivi.lire(suivi.CACHE, suivi.cache_vide())
                for x in cache["offres"]:
                    if x["id"] == offre["id"]:
                        x["texte_essai"], x["texte_complet"] = suivi.maintenant(), texte_page[:20000]
                suivi.ecrire(suivi.CACHE, cache)
    except Exception as e:
        print("Lecture des pages :", repr(e), file=sys.stderr)
    finally:
        ENRICHISSEMENT.release()


# ---------- Ville ----------
def trouver_ville(nom):
    """Coordonnées d'une commune française (API publique geo.api.gouv.fr)."""
    url = "https://geo.api.gouv.fr/communes?" + urllib.parse.urlencode(
        {"nom": nom, "fields": "nom,centre,code", "boost": "population", "limit": 1})
    try:
        _, res = o.http(url)
    except Exception:
        raise ValueError("impossible de vérifier la ville pour le moment")
    if not res:
        raise ValueError(f"ville inconnue : {nom}")
    lon, lat = res[0]["centre"]["coordinates"]
    return {"nom": res[0]["nom"], "latitude": lat, "longitude": lon, "code_insee": res[0]["code"]}


# ---------- CV ----------
def texte_pdf(contenu):
    from pypdf import PdfReader
    return "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(contenu)).pages[:15])


def competences_du_cv():
    """Technologies citées dans le CV et absentes de vos compétences."""
    if not suivi.CV.exists():
        raise ValueError("aucun CV enregistré")
    try:
        t = o.norm(texte_pdf(suivi.CV.read_bytes()))
    except ImportError:
        raise ValueError("installez pypdf (python -m pip install pypdf) pour lire le CV")
    except Exception:
        raise ValueError("ce PDF est illisible")
    if len(t.strip()) < 30:
        raise ValueError("aucun texte dans ce PDF (CV scanné en image ?)")
    miennes = {o.norm(m).strip() for m in suivi.lire(suivi.CONFIG, {})["competences"]}
    return [m for m in dict.fromkeys(TERMES_CV)
            if m != "c" and o.norm(m) not in miennes and re.search(o.motif(o.norm(m)), t)]


def enregistrer_cv(contenu):
    if not contenu.startswith(b"%PDF"):
        raise ValueError("le fichier doit être un PDF")
    suivi.CV.parent.mkdir(exist_ok=True)
    suivi.CV.write_bytes(contenu)
