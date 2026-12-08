import asyncio
import copy
import multiprocessing as mp
import os
import re
import socket
import threading
import time
from datetime import datetime

from alerte_udp import envoyer_alerte_udp as _envoyer_alerte_udp_impl
from collecteur import collecter_toutes_sources, executer_benchmark_reel
from serveur_tcp import demarrer_serveur_tcp, traiter_client as _traiter_client_tcp

# Configuration réseau
HOST = "127.0.0.1"
PORT_TCP = int(os.environ.get("STAGERADAR_PORT_TCP", "50000"))
PORT_UDP = int(os.environ.get("STAGERADAR_PORT_UDP", "50001"))

# Catalogue fiable de 28 sources actives (APIs JSON publiques sans clé + Flux RSS/Atom)
SOURCES = {
    "Arbeitnow_EU": "https://www.arbeitnow.com/api/job-board-api",
    "Remotive_Dev": "https://remotive.com/api/remote-jobs?category=software-dev&limit=25",
    "Remotive_Marketing": "https://remotive.com/api/remote-jobs?category=marketing&limit=20",
    "Remotive_Design": "https://remotive.com/api/remote-jobs?category=design&limit=20",
    "Remotive_Finance": "https://remotive.com/api/remote-jobs?category=finance-legal&limit=20",
    "Remotive_HR": "https://remotive.com/api/remote-jobs?category=hr&limit=15",
    "Remotive_Data": "https://remotive.com/api/remote-jobs?category=data&limit=20",
    "Remotive_DevOps": "https://remotive.com/api/remote-jobs?category=devops&limit=20",
    "Remotive_Business": "https://remotive.com/api/remote-jobs?category=business&limit=20",
    "Remotive_Product": "https://remotive.com/api/remote-jobs?category=product&limit=15",
    "Jobicy_Tech": "https://jobicy.com/api/v2/remote-jobs?count=25",
    "Jobicy_Marketing": "https://jobicy.com/api/v2/remote-jobs?count=15&industry=marketing",
    "Jobicy_Data": "https://jobicy.com/api/v2/remote-jobs?count=20&industry=data-science",
    "Jobicy_Europe": "https://jobicy.com/api/v2/remote-jobs?count=20&geo=europe",
    "Jobicy_DevOps": "https://jobicy.com/api/v2/remote-jobs?count=15&industry=devops-sysadmin",
    "Python_Org": "https://www.python.org/jobs/feed/rss/",
    "WeWorkRemotely_Back": "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
    "WeWorkRemotely_Full": "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
    "WeWorkRemotely_DevOps": "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
    "WeWorkRemotely_Design": "https://weworkremotely.com/categories/remote-design-jobs.rss",
    "Opportunities_Youth": "https://opportunitiesforyouth.org/feed/",
    "AfterSchool_Africa": "https://www.afterschoolafrica.com/feed/",
    "International_OpportunitiesCorners": "https://opportunitiescorners.com/feed/",
    "Scholarship_Positions": "https://scholarship-positions.com/feed/",
    "Scholars4Dev_International": "https://www.scholars4dev.com/feed/",
    "Opportunities_Circle": "https://www.opportunitiescircle.com/feed/",
    "Youth_Opportunities": "https://www.youthop.com/feed",
    "ReliefWeb_International_Jobs": "https://reliefweb.int/jobs/rss.xml",
}

# Alias de compatibilité
SOURCES_RSS = SOURCES

# Cache partagé et synchronisation
CACHE_OFFRES = []
CACHE_STATS = {}
DERNIERE_MAJ = 0.0
DUREE_CACHE = 300  
CLES_OFFRES_PRECEDENTES = set()
verrou_cache = threading.Lock()

# Journal d'activité thread-safe
JOURNAL_LOGS = []
verrou_logs = threading.Lock()
FICHIER_LOGS = os.environ.get(
    "STAGERADAR_LOG_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs.txt"),
)

# Compteurs partagés par worker dans le Pool(4)
_WORKER_PIDS = None
_WORKER_COUNTS = None
_WORKER_LOCK = None


def _init_worker_pool(shared_pids, shared_counts, shared_lock) -> None:
    global _WORKER_PIDS, _WORKER_COUNTS, _WORKER_LOCK
    _WORKER_PIDS = shared_pids
    _WORKER_COUNTS = shared_counts
    _WORKER_LOCK = shared_lock


def _incrementer_compteur_worker(pid: int) -> None:
    if _WORKER_PIDS is None or _WORKER_COUNTS is None or _WORKER_LOCK is None:
        return
    with _WORKER_LOCK:
        for idx in range(len(_WORKER_PIDS)):
            if _WORKER_PIDS[idx] == pid:
                _WORKER_COUNTS[idx] += 1
                return
            if _WORKER_PIDS[idx] == 0:
                _WORKER_PIDS[idx] = pid
                _WORKER_COUNTS[idx] += 1
                return


def ajouter_log(message: str) -> str:
    entree = f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
    with verrou_logs:
        JOURNAL_LOGS.append(entree)
        if len(JOURNAL_LOGS) > 100:
            del JOURNAL_LOGS[:-100]
        try:
            with open(FICHIER_LOGS, "a", encoding="utf-8") as fichier:
                fichier.write(entree + "\n")
        except OSError:
            pass
    return entree


def obtenir_derniers_logs(limite: int = 30) -> list[str]:
    with verrou_logs:
        return list(JOURNAL_LOGS[-limite:])


def _cle_offre(offre) -> tuple[str, str, str]:
    return (
        offre.Titre.strip().lower(),
        offre.Organisme.strip().lower(),
        offre.Url.strip().lower(),
    )


def cle_offre(offre) -> str:
    titre = re.sub(r"\s+", " ", offre.Titre.strip().lower())
    organisme = re.sub(r"\s+", " ", offre.Organisme.strip().lower())
    url = offre.Url.strip().lower()
    return f"{titre}|{organisme}|{url}"


def detecter_nouvelles_offres(offres: list, cles_precedentes: set) -> tuple[int, set]:
 
    nb_nouvelles = 0
    nouvelles_cles = set()
    for offre in offres:
        cle = cle_offre(offre)
        nouvelles_cles.add(cle)
        if cle not in cles_precedentes:
            offre.est_nouvelle = True
            nb_nouvelles += 1
        else:
            offre.est_nouvelle = False
    return nb_nouvelles, nouvelles_cles


def evaluer_opportunite(opportunite, mots_cles: list, afficher_log: bool = False, compteur_pids=None):
  
    pid = os.getpid()
    if afficher_log:
        print(f"[Pool Worker PID={pid}] Évaluation parallèle lancée sur le Pool(4)...", flush=True)
    opportunite.calculer_pertinence(mots_cles)
    _incrementer_compteur_worker(pid)
    if compteur_pids is not None:
        compteur_pids[pid] = compteur_pids.get(pid, 0) + 1
    return opportunite


def _evaluer_opportunite_pid(opportunite, mots_cles: list):
    evaluer_opportunite(opportunite, mots_cles, afficher_log=False)
    return opportunite, os.getpid()


def _formater_repartition_pids(pids: list[int]) -> str:
    compteur: dict[int, int] = {}
    for pid in pids:
        compteur[pid] = compteur.get(pid, 0) + 1
    if not compteur:
        return "[Load Balancing Pool(4)] Aucune offre évaluée"
    details = " | ".join(f"PID {pid}: {nb} offres" for pid, nb in sorted(compteur.items()))
    return f"[Load Balancing Pool({len(compteur)})] {details}"


def obtenir_offres_avec_cache(forcer_collecte: bool = False) -> tuple[list, dict]:
 
    global CACHE_OFFRES, CACHE_STATS, DERNIERE_MAJ, CLES_OFFRES_PRECEDENTES
    nom_thread = threading.current_thread().name
    with verrou_cache:
        maintenant = time.time()
        if forcer_collecte:
            ajouter_log("Collecte forcée demandée par le client")
        if forcer_collecte or not CACHE_OFFRES or (maintenant - DERNIERE_MAJ) > DUREE_CACHE:
            
            offres, stats = asyncio.run(collecter_toutes_sources(SOURCES))
            if CLES_OFFRES_PRECEDENTES:
                nb_nouvelles = 0
                for offre in offres:
                    est_nouv = _cle_offre(offre) not in CLES_OFFRES_PRECEDENTES
                    offre.est_nouvelle = est_nouv
                    if est_nouv:
                        nb_nouvelles += 1
            else:
                nb_nouvelles = 0
                for offre in offres:
                    offre.est_nouvelle = False

            CLES_OFFRES_PRECEDENTES = {_cle_offre(o) for o in offres}
            stats["nb_nouvelles"] = nb_nouvelles

            CACHE_OFFRES = offres
            CACHE_STATS = stats
            DERNIERE_MAJ = time.time()

            nb_sources = stats.get("nb_sources", len(SOURCES))
            msg = (
                f"Cache MISS — Collecte web : {nb_sources} sources, "
                f"{len(offres)} offres, {nb_nouvelles} nouvelles."
            )
            print(f"[{nom_thread}] [{msg}]")
            ajouter_log(msg)
        else:
            if "traiter_client" in nom_thread:
                msg = f"Cache HIT — Réponse instantanée ({len(CACHE_OFFRES)} offres en mémoire)."
                print(f"[{nom_thread}] {msg}")
                ajouter_log(msg)
        return copy.deepcopy(CACHE_OFFRES), dict(CACHE_STATS)


def evaluer_en_parallele(offres: list, mots_cles: list, pool, log_une_fois: bool = True) -> tuple[list, float]:
    if not offres:
        return [], 0.0
    taches = [(offre, mots_cles) for offre in offres]
    debut_pool = time.time()
    #Distribue les tâches (offre, mots_cles) entre les 4 processus workers du pool.
    resultats = pool.starmap(_evaluer_opportunite_pid, taches)
    temps_pool = time.time() - debut_pool

    offres_evaluees = [offre for offre, _ in resultats]
    if log_une_fois:
        resume_lb = _formater_repartition_pids([pid for _, pid in resultats])
        print(resume_lb, flush=True)
        ajouter_log(resume_lb)
    return offres_evaluees, temps_pool


def sauvegarder_resume_quotidien(offres: list, chemin: str = "resume_jour.txt") -> None:
    mots_defaut = ["python", "pfe", "odoo", "france", "master"]
    offres_copie = list(offres)
    for offre in offres_copie:
        offre.calculer_pertinence(mots_defaut)

    top5 = sorted(offres_copie, key=lambda o: o.Score, reverse=True)[:5]

    lignes = [
        f"=== StageRadar - Résumé du jour ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')}) ===",
        "",
    ]
    for idx, offre in enumerate(top5, start=1):
        lignes.append(f"{idx}. {offre} -> {offre.Url}")

    with open(chemin, "w", encoding="utf-8") as fichier:
        fichier.write("\n".join(lignes) + "\n")


def tache_resume_quotidien(intervalle_sec: int = 20) -> None:
 
    premier_cycle = True
    while True:
        try:
            offres, _ = obtenir_offres_avec_cache()
            if offres:
                sauvegarder_resume_quotidien(offres)
                if premier_cycle:
                    msg = "Résumé quotidien initial généré (resume_jour.txt)."
                    print(f"[{threading.current_thread().name}] {msg}", flush=True)
                    ajouter_log(msg)
                    premier_cycle = False
        except Exception as err:
            print(f"[Daemon Résumé] Erreur : {err}")
        time.sleep(intervalle_sec)


def envoyer_alerte_udp(meilleure_offre, nouvelle: bool = False) -> None:
    _envoyer_alerte_udp_impl(
        meilleure_offre,
        nouvelle=nouvelle,
        host=HOST,
        port=PORT_UDP,
        log_fn=ajouter_log,
    )


def traiter_client(client_sock: socket.socket, adresse, pool) -> None:
    _traiter_client_tcp(
        client_sock,
        adresse,
        pool,
        obtenir_offres_fn=obtenir_offres_avec_cache,
        evaluer_en_parallele_fn=evaluer_en_parallele,
        envoyer_alerte_udp_fn=envoyer_alerte_udp,
        obtenir_logs_fn=obtenir_derniers_logs,
        executer_benchmark_fn=executer_benchmark_reel,
        sources=SOURCES,
    )


def demarrer_serveur(pool) -> None:
    def _demarrer_daemon_resume() -> None:
        thread_daemon = threading.Thread(
            target=tache_resume_quotidien,
            args=(20,),
            daemon=True,
        )
        thread_daemon.start()

    demarrer_serveur_tcp(
        HOST,
        PORT_TCP,
        pool,
        traiter_client_fn=traiter_client,
        log_fn=ajouter_log,
        on_ready=_demarrer_daemon_resume,
        backlog=10,
    )


if __name__ == "__main__":
    mp.freeze_support()
    shared_pids = mp.Array("i", 4)
    shared_counts = mp.Array("i", 4)
    shared_lock = mp.Lock()
    pool = mp.Pool(
        processes=4,
        initializer=_init_worker_pool,
        initargs=(shared_pids, shared_counts, shared_lock),
    )
    try:
        demarrer_serveur(pool)
    finally:
        pool.close()
        pool.join()
