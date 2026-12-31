#!/usr/bin/env python3
"""Application web locale. Usage : python app.py [--no-open] [--port 8765]"""
import argparse, json, os, queue, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import imports, suivi
import offres as o

WEB = o.ICI / "web"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8"}
TAILLE_MAX = 10_000_000

# Chaque action reçoit le corps JSON ; la réponse est l'état à jour.
ACTIONS = {
    "/api/suivi": suivi.suivre,
    "/api/ajouter": suivi.ajouter_manuelle,
    "/api/supprimer": suivi.supprimer,
    "/api/ignorees/vider": lambda corps: suivi.vider_ignorees(),
    "/api/competences": suivi.changer_competences,
    "/api/profil": lambda corps: suivi.changer_profil(corps, imports.trouver_ville),
    "/api/cache/vider": lambda corps: suivi.vider_cache(),
    "/api/cv/supprimer": lambda corps: suivi.CV.unlink(missing_ok=True),
}


# GET : les pages et l'état. POST : les actions, qui renvoient l'état mis à jour.
class Requete(BaseHTTPRequestHandler):
    def repondre(self, code, contenu, type_="application/json; charset=utf-8", entetes=()):
        if not isinstance(contenu, bytes):
            contenu = json.dumps(contenu, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(contenu)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for nom, valeur in entetes:
            self.send_header(nom, valeur)
        self.end_headers()
        self.wfile.write(contenu)

    def diffuser(self, evenements):
        """Envoie les événements un par un (une ligne JSON chacun) au fur et à mesure."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            for e in evenements:
                self.wfile.write(json.dumps(e, ensure_ascii=False).encode() + b"\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def actualisation_en_direct(self):
        """Lance l'actualisation (verrou déjà pris) et produit ses événements au fur et à mesure."""
        file = queue.Queue()

        def travail():
            try:
                suivi.actualiser(lambda etape, libelle, etat, detail="": file.put(
                    {"etape": etape, "libelle": libelle, "etat": etat, "detail": detail}))
                file.put({"fin": suivi.etat()})
            except suivi.Annulee:
                # L'état est renvoyé quand même : les quotas ont pu avancer.
                file.put({"fin": suivi.etat(), "annule": True})
            except Exception as e:
                print("Erreur :", repr(e), file=sys.stderr)
                file.put({"erreur": f"{type(e).__name__} : {e}"})
            finally:
                annulee = suivi.ANNULATION.is_set()
                suivi.COLLECTE.release()
                file.put(None)
                # Lecture des pages complètes en arrière-plan : la réponse n'attend pas.
                if not annulee:
                    threading.Thread(target=imports.enrichir_offres, daemon=True).start()

        threading.Thread(target=travail, daemon=True).start()
        while (evenement := file.get()) is not None:
            yield evenement

    def local(self):
        # Refuse les requêtes adressées à un autre nom que ce PC (DNS rebinding).
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.local():
            return self.repondre(403, {"erreur": "hôte refusé"})
        chemin = self.path.split("?")[0]
        if chemin == "/api/etat":
            return self.repondre(200, suivi.etat())
        if chemin == "/cv" and suivi.CV.exists():
            return self.repondre(200, suivi.CV.read_bytes(), "application/pdf",
                                 [("Content-Disposition", 'inline; filename="cv.pdf"')])
        fichier = WEB / ("index.html" if chemin == "/" else chemin.lstrip("/"))
        # Uniquement les fichiers placés directement dans web/.
        if fichier.parent == WEB and fichier.suffix in TYPES and fichier.is_file():
            return self.repondre(200, fichier.read_bytes(), TYPES[fichier.suffix])
        self.repondre(404, {"erreur": "introuvable"})

    def do_POST(self):
        # Les types imposés empêchent un autre site web d'envoyer ces requêtes.
        attendu = "application/pdf" if self.path == "/api/cv" else "application/json"
        if not self.local() or self.headers.get("Content-Type") != attendu:
            return self.repondre(403, {"erreur": "requête refusée"})
        try:
            taille = int(self.headers.get("Content-Length", 0))
            if not 0 <= taille <= TAILLE_MAX:
                return self.repondre(413, {"erreur": "fichier trop volumineux (10 Mo maximum)"})
            brut = self.rfile.read(taille)
            if self.path == "/api/cv":
                imports.enregistrer_cv(brut)
                return self.repondre(200, suivi.etat())
            corps = json.loads(brut or b"{}")
            if self.path == "/api/lien":
                return self.diffuser(imports.etapes_lecture(str(corps["url"]).strip()))
            if self.path == "/api/cv/analyser":
                return self.repondre(200, {"propositions": imports.competences_du_cv()})
            if self.path == "/api/actualiser":
                if not suivi.COLLECTE.acquire(blocking=False):
                    return self.repondre(409, {"erreur": "actualisation déjà en cours"})
                suivi.ANNULATION.clear()
                return self.diffuser(self.actualisation_en_direct())
            if self.path == "/api/actualiser/annuler":
                suivi.ANNULATION.set()
                return self.repondre(200, {})
            if self.path in ACTIONS:
                ACTIONS[self.path](corps)
            else:
                return self.repondre(404, {"erreur": "introuvable"})
            self.repondre(200, suivi.etat())
        except (KeyError, ValueError, TypeError, AttributeError) as e:
            self.repondre(400, {"erreur": str(e)})
        except Exception as e:
            print("Erreur :", repr(e), file=sys.stderr)
            self.repondre(500, {"erreur": type(e).__name__})

    def log_message(self, *args):
        pass


class Serveur(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # sous Windows, deux serveurs partageraient le port


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}/"
    o.charger_env()
    o.charger_config()
    try:
        serveur = Serveur(("127.0.0.1", a.port), Requete)
    except OSError:
        print(f"Le port {a.port} est déjà utilisé : l'application est sans doute déjà lancée ({url}).")
        if not a.no_open:
            webbrowser.open(url)
        return
    print(f"Application ouverte sur {url}\nFermez cette fenêtre pour l'arrêter.")
    if not a.no_open:
        webbrowser.open(url)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
