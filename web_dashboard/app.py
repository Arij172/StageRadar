from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import pickle
import socket
import sys
from urllib.parse import parse_qs, urlparse

DOSSIER_ACTUEL = os.path.dirname(os.path.abspath(__file__))
DOSSIER_PARENT = os.path.dirname(DOSSIER_ACTUEL)
if DOSSIER_PARENT not in sys.path:
    sys.path.insert(0, DOSSIER_PARENT)

from protocole import envoyer_message, recevoir_message  # noqa: E402

TCP_HOST = "127.0.0.1"
TCP_PORT = int(os.environ.get("STAGERADAR_PORT_TCP", "50000"))
WEB_HOST = "127.0.0.1"
WEB_PORT = int(os.environ.get("STAGERADAR_WEB_PORT", "8080"))
CHEMIN_INDEX = os.path.join(DOSSIER_ACTUEL, "static", "index.html")


def interroger_serveur_tcp(commande: str, timeout: float = 35.0):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client_tcp:
        client_tcp.settimeout(timeout)
        client_tcp.connect((TCP_HOST, TCP_PORT))
        envoyer_message(client_tcp, commande.encode("utf-8"))
        payload = recevoir_message(client_tcp)
    if not payload:
        raise ConnectionError("Réponse vide reçue du serveur StageRadar.")
    return pickle.loads(payload)


def _extraire_champ(offre, *attributs, defaut=""):
    for attr in attributs:
        valeur = offre.get(attr) if isinstance(offre, dict) else getattr(offre, attr, None)
        if valeur is not None:
            return valeur
    return defaut


def serialiser_offre(offre) -> dict:
    date_limite = str(_extraire_champ(offre, "DateLimite", "date_limite", defaut="")).strip()
    if not date_limite:
        date_limite = "Non précisée"

    return {
        "Score": int(_extraire_champ(offre, "Score", "_score", defaut=0) or 0),
        "match_pct": int(_extraire_champ(offre, "match_pct", defaut=0) or 0),
        "est_nouvelle": bool(_extraire_champ(offre, "est_nouvelle", defaut=False)),
        "EstUrgente": bool(_extraire_champ(offre, "EstUrgente", "_urgente", defaut=False)),
        "Titre": str(_extraire_champ(offre, "Titre", "_titre", defaut="Sans titre")),
        "Organisme": str(_extraire_champ(offre, "Organisme", "_organisme", defaut="Non précisé")),
        "DateLimite": date_limite,
        "explication_score": str(_extraire_champ(offre, "explication_score", defaut="")),
        "Url": str(_extraire_champ(offre, "Url", "_url", defaut="")),
    }


class StageRadarWebHandler(BaseHTTPRequestHandler):

    server_version = "StageRadarWeb/1.0"

    def log_message(self, format: str, *args) -> None:
        sys.stdout.write(f"[Web {self.address_string()}] {format % args}\n")

    def _envoyer_json(self, statut: int, donnees: dict) -> None:
        corps = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
        self.send_response(statut)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _envoyer_html(self, chemin_fichier: str) -> None:
        if not os.path.isfile(chemin_fichier):
            self._envoyer_json(404, {"error": "Fichier index.html introuvable."})
            return
        with open(chemin_fichier, "rb") as f:
            contenu = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(contenu)))
        self.end_headers()
        self.wfile.write(contenu)

    def _relayer_tcp_ou_503(self, commande: str, transformateur):
        try:
            reponse = interroger_serveur_tcp(commande)
            self._envoyer_json(200, transformateur(reponse))
        except (ConnectionRefusedError, TimeoutError, socket.timeout, ConnectionError, OSError) as err:
            self._envoyer_json(
                503,
                {
                    "error": "Serveur StageRadar indisponible",
                    "message": (
                        f"Impossible de joindre serveur_radar.py sur {TCP_HOST}:{TCP_PORT}. "
                        "Assurez-vous que 'python serveur_radar.py' est démarré."
                    ),
                    "detail": str(err),
                },
            )
        except Exception as err:
            self._envoyer_json(
                500,
                {
                    "error": "Erreur interne lors du traitement de la réponse StageRadar",
                    "detail": str(err),
                },
            )

    def do_GET(self) -> None:
        url = urlparse(self.path)
        chemin = url.path
        params = parse_qs(url.query)

        if chemin in ("/", "/index.html"):
            self._envoyer_html(CHEMIN_INDEX)
            return

        if chemin == "/api/search":
            requete = params.get("q", [""])[0].strip()
            forcer = params.get("force", ["0"])[0] in ("1", "true", "True")
            commande = f"__FORCE__:{requete}" if forcer else requete

            def formater_recherche(reponse):
                if isinstance(reponse, dict):
                    offres_brutes = reponse.get("offres", [])
                    resume_perf = reponse.get("resume_perf", "")
                    logs = reponse.get("logs", [])
                else:
                    offres_brutes = reponse or []
                    resume_perf = ""
                    logs = []
                return {
                    "offres": [serialiser_offre(o) for o in offres_brutes],
                    "resume_perf": resume_perf,
                    "logs": logs,
                }

            self._relayer_tcp_ou_503(commande, formater_recherche)
            return

        if chemin == "/api/benchmark":
            def formater_benchmark(resultat):
                if not isinstance(resultat, dict):
                    return {}
                return {
                    "echantillon": resultat.get("echantillon", 5),
                    "temps_sequentiel": float(resultat.get("temps_sequentiel", 0.0)),
                    "temps_parallele": float(resultat.get("temps_parallele", 0.0)),
                    "acceleration": float(resultat.get("acceleration", 1.0)),
                    "offres_sequentiel": int(resultat.get("offres_sequentiel", 0)),
                    "offres_parallele": int(resultat.get("offres_parallele", 0)),
                    "nb_offres_scoring": int(resultat.get("nb_offres_scoring", 0)),
                    "temps_scoring_seq": float(resultat.get("temps_scoring_seq", 0.0)),
                    "temps_scoring_pool": float(resultat.get("temps_scoring_pool", 0.0)),
                }

            self._relayer_tcp_ou_503("__BENCHMARK__", formater_benchmark)
            return

        if chemin == "/api/logs":
            def formater_logs(reponse):
                logs = reponse.get("logs", []) if isinstance(reponse, dict) else []
                return {"logs": logs}

            self._relayer_tcp_ou_503("__LOGS__", formater_logs)
            return

        self._envoyer_json(404, {"error": f"Route inconnue : {chemin}"})


def demarrer_serveur_web(host: str = WEB_HOST, port: int = WEB_PORT) -> None:
    serveur = ThreadingHTTPServer((host, port), StageRadarWebHandler)
    print(f"StageRadar Web Dashboard disponible sur http://{host}:{port}")
    print(f"Connecté au serveur TCP StageRadar sur {TCP_HOST}:{TCP_PORT} (protocole.py)")
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du StageRadar Web Dashboard.")
    finally:
        serveur.server_close()


if __name__ == "__main__":
    demarrer_serveur_web()
