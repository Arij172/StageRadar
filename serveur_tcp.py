import pickle
import socket
import threading
import time
from typing import Callable, Optional
from protocole import envoyer_message, recevoir_message


def creer_socket_serveur_tcp(host: str, port: int, backlog: int = 10) -> socket.socket:
    serveur_tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    serveur_tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    serveur_tcp.bind((host, port))
    serveur_tcp.listen(backlog)
    return serveur_tcp


def traiter_client(
    client_sock: socket.socket,
    adresse,
    pool,
    *,
    obtenir_offres_fn: Callable[..., tuple[list, dict]],
    evaluer_en_parallele_fn: Callable[..., tuple[list, float]],
    envoyer_alerte_udp_fn: Callable[..., object],
    obtenir_logs_fn: Callable[[int], list[str]],
    executer_benchmark_fn: Callable[..., dict],
    sources: dict,
) -> None:
    try:
        debut_requete = time.time()
        donnees = recevoir_message(client_sock)
        if not donnees:
            return
        requete_brute = donnees.decode("utf-8", errors="ignore").strip()

        if requete_brute == "__LOGS__":
            envoyer_message(client_sock, pickle.dumps({"logs": obtenir_logs_fn(30)}))
            return

        if requete_brute == "__BENCHMARK__":
            resultat_bench = executer_benchmark_fn(sources, echantillon=5)
            offres, _ = obtenir_offres_fn()
            mots_bench = ["python", "pfe", "odoo", "france", "master"]

            debut_scoring_seq = time.time()
            for offre in list(offres):
                offre.calculer_pertinence(mots_bench)
            temps_scoring_seq = time.time() - debut_scoring_seq

            _, temps_scoring_pool = evaluer_en_parallele_fn(
                offres, mots_bench, pool, log_une_fois=False
            )
            resultat_bench["nb_offres_scoring"] = len(offres)
            resultat_bench["temps_scoring_seq"] = temps_scoring_seq
            resultat_bench["temps_scoring_pool"] = temps_scoring_pool

            envoyer_message(client_sock, pickle.dumps(resultat_bench))
            return

        forcer_collecte = False
        if requete_brute.startswith("__FORCE__:"):
            forcer_collecte = True
            requete_brute = requete_brute[len("__FORCE__:"):].strip()

        mots_cles = [m.strip() for m in requete_brute.split(";") if m.strip()]

        if not mots_cles:
            envoyer_message(
                client_sock,
                pickle.dumps(
                    {
                        "offres": [],
                        "resume_perf": (
                            "0 sources | 0 offres analysées en 0.00s "
                            "(Pool CPU: 0.00s | Gain ~1.0x vs séquentiel)"
                        ),
                        "logs": obtenir_logs_fn(30),
                    }
                ),
            )
            return

        offres, stats = obtenir_offres_fn(forcer_collecte=forcer_collecte)
        offres_scorees, temps_pool = evaluer_en_parallele_fn(offres, mots_cles, pool)

        # Filtrer Score > 0 et trier par pertinence décroissante
        resultats = sorted(
            (o for o in offres_scorees if o.Score > 0),
            key=lambda o: (o.Score, o.EstUrgente),
            reverse=True,
        )

        if resultats and resultats[0].Score >= 20:
            envoyer_alerte_udp_fn(resultats[0], nouvelle=False)

        nouvelles_top = [o for o in resultats if o.Score >= 20 and o.est_nouvelle]
        if nouvelles_top:
            envoyer_alerte_udp_fn(nouvelles_top[0], nouvelle=True)

        temps_total = time.time() - debut_requete
        nb_sources = stats.get("nb_sources", len(sources))
        temps_collecte = stats.get("temps_collecte", 0.0)
        temps_seq_estime = max(nb_sources * 0.8, temps_collecte * 6.0)
        gain = max(1.0, temps_seq_estime / max(temps_total, 0.01))

        resume_perf = (
            f"{nb_sources} sources | {len(offres)} offres analysées en {temps_total:.2f}s "
            f"(Pool CPU: {temps_pool:.2f}s | Gain ~{gain:.1f}x vs séquentiel)"
        )

        charge = pickle.dumps(
            {
                "offres": resultats,
                "resume_perf": resume_perf,
                "logs": obtenir_logs_fn(30),
            }
        )
        envoyer_message(client_sock, charge)
    except Exception as err:
        print(f"[Serveur TCP] Erreur client {adresse} : {err}")
    finally:
        client_sock.close()


def boucle_acceptation_tcp(
    serveur_tcp: socket.socket,
    pool,
    traiter_client_fn: Callable[[socket.socket, object, object], None],
) -> None:
    while True:
        client_sock, adresse = serveur_tcp.accept()
        thread_client = threading.Thread(
            target=traiter_client_fn,
            args=(client_sock, adresse, pool),
            daemon=True,
        )
        thread_client.start()


def demarrer_serveur_tcp(
    host: str,
    port: int,
    pool,
    *,
    traiter_client_fn: Callable[[socket.socket, object, object], None],
    log_fn: Optional[Callable[[str], object]] = None,
    on_ready: Optional[Callable[[], None]] = None,
    backlog: int = 10,
) -> None:
    with creer_socket_serveur_tcp(host, port, backlog=backlog) as serveur_tcp:
        print(f"[StageRadar] Serveur TCP démarré sur {host}:{port}", flush=True)
        if log_fn is not None:
            log_fn(f"Serveur TCP démarré sur {host}:{port}.")
        if on_ready is not None:
            on_ready()
        boucle_acceptation_tcp(serveur_tcp, pool, traiter_client_fn=traiter_client_fn)
