import pickle
import socket
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from alerte_udp import EcouteurAlerteUDP
from protocole import envoyer_message, recevoir_message

HOST = "127.0.0.1"
PORT_TCP = 50000
PORT_UDP = 50001

DOMAINES_FILTRE = {
    "Tous domaines": [],
    "IT": ["it", "informatique", "réseau", "network", "système", "support"],
    "Software": ["software", "développeur", "developer", "programmation", "python", "java", "web"],
    "Backend / API": ["backend", "api", "django", "flask", "fastapi", "python", "nodejs"],
    "Data Science": ["data", "data science", "analytics", "sql", "pandas"],
    "AI": ["ai", "ia", "intelligence artificielle", "machine learning", "deep learning", "ml"],
    "DevOps": ["devops", "cloud", "docker", "kubernetes", "ci/cd", "linux"],
    "Marketing": ["marketing", "growth", "digital", "communication"],
    "Finance": ["finance", "audit", "comptabilité", "banque", "management"],
    "Design": ["design", "ux", "ui", "figma", "graphisme"],
}

TYPES_FILTRE = {
    "Tous types": [],
    "Stage été": ["stage été", "stage d'été", "summer intern", "summer internship", "stage"],
    "Stage PFE": ["pfe", "fin d'études", "projet de fin d'études", "stage pfe"],
    "Bourse": ["bourse", "scholarship", "master", "phd", "fellowship"],
}


class StageRadarApp:

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("StageRadar - Agrégateur Intelligent de Stages & Bourses")
        self.root.geometry("1100x640")
        self.root.minsize(880, 500)

        self._timer_bandeau = None
        self._urls_par_item = {}

        self._construire_interface()
        self._demarrer_ecouteur_udp()

    def _construire_interface(self) -> None:
        # Bandeau rouge d'alerte push 
        self.bandeau_alerte = tk.Label(
            self.root,
            text="",
            bg="#d32f2f",
            fg="#ffffff",
            font=("Segoe UI", 10, "bold"),
            pady=8,
        )

        # Barre de statut performance en haut à droite
        cadre_entete = ttk.Frame(self.root, padding=(12, 6, 12, 0))
        cadre_entete.pack(fill=tk.X)

        self.var_perf = tk.StringVar(value="Prêt — Mode Benchmark disponible")
        self.label_perf = ttk.Label(
            cadre_entete,
            textvariable=self.var_perf,
            font=("Segoe UI", 9, "italic"),
            foreground="#1b5e20",
            anchor=tk.E,
        )
        self.label_perf.pack(side=tk.RIGHT, fill=tk.X, expand=True)

        # Barre supérieure de recherche
        cadre_recherche = ttk.Frame(self.root, padding=12)
        cadre_recherche.pack(fill=tk.X)

        ttk.Label(
            cadre_recherche,
            text="Mots-clés (séparés par ;) :",
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.var_mots_cles = tk.StringVar(value="python;pfe;odoo;france")
        self.entree_mots = ttk.Entry(
            cadre_recherche,
            textvariable=self.var_mots_cles,
            font=("Segoe UI", 10),
            width=28,
        )
        self.entree_mots.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.entree_mots.bind("<Return>", lambda _e: self.lancer_radar())

        ttk.Label(
            cadre_recherche,
            text="Domaine :",
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.var_domaine = tk.StringVar(value="Tous domaines")
        self.combo_domaine = ttk.Combobox(
            cadre_recherche,
            textvariable=self.var_domaine,
            values=list(DOMAINES_FILTRE.keys()),
            state="readonly",
            width=15,
            font=("Segoe UI", 9),
        )
        self.combo_domaine.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(
            cadre_recherche,
            text="Type :",
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.var_type = tk.StringVar(value="Tous types")
        self.combo_type = ttk.Combobox(
            cadre_recherche,
            textvariable=self.var_type,
            values=list(TYPES_FILTRE.keys()),
            state="readonly",
            width=13,
            font=("Segoe UI", 9),
        )
        self.combo_type.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_lancer = ttk.Button(
            cadre_recherche,
            text="Lancer le Radar",
            command=self.lancer_radar,
        )
        self.btn_lancer.pack(side=tk.LEFT)

        self.btn_forcer = ttk.Button(
            cadre_recherche,
            text=" Forcer Collecte",
            command=self.forcer_collecte,
        )
        self.btn_forcer.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_benchmark = ttk.Button(
            cadre_recherche,
            text="Benchmark",
            command=self.lancer_benchmark,
        )
        self.btn_benchmark.pack(side=tk.LEFT, padx=(6, 0))

        # Notebook à 2 onglets : Résultats et Journal Système
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        self.onglet_resultats = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(self.onglet_resultats, text="Résultats")

        colonnes = (
            "score",
            "match",
            "nouvelle",
            "statut",
            "intitule",
            "organisme",
            "expiration",
            "explication",
        )
        self.tableau = ttk.Treeview(
            self.onglet_resultats,
            columns=colonnes,
            show="headings",
            selectmode="browse",
        )
        entetes = {
            "score": ("Score", 65, tk.CENTER),
            "match": ("% Match", 75, tk.CENTER),
            "nouvelle": ("Badge", 70, tk.CENTER),
            "statut": ("Urgence", 105, tk.CENTER),
            "intitule": ("Intitulé", 260, tk.W),
            "organisme": ("Organisme", 150, tk.W),
            "expiration": ("Date expiration", 115, tk.CENTER),
            "explication": ("Explication du score", 260, tk.W),
        }
        for col, (texte, largeur, ancre) in entetes.items():
            self.tableau.heading(col, text=texte)
            self.tableau.column(col, width=largeur, anchor=ancre)

        self.tableau.tag_configure("urgent", background="#ffdddd")
        self.tableau.tag_configure("top_score", background="#ddffdd")
        self.tableau.tag_configure("nouvelle", foreground="#0d47a1", font=("Segoe UI", 9, "bold"))

        scroll_res = ttk.Scrollbar(self.onglet_resultats, orient=tk.VERTICAL, command=self.tableau.yview)
        self.tableau.configure(yscrollcommand=scroll_res.set)
        self.tableau.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_res.pack(side=tk.RIGHT, fill=tk.Y)
        self.tableau.bind("<Double-1>", self._ouvrir_url_selection)

        # --- Onglet 2 : Journal Système ---
        self.onglet_logs = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(self.onglet_logs, text="Journal Système")

        barre_logs = ttk.Frame(self.onglet_logs, padding=(0, 0, 0, 6))
        barre_logs.pack(fill=tk.X)

        ttk.Label(
            barre_logs,
            text="Événements serveur en direct (Cache, Load Balancing Pool(4), UDP, Résumé) :",
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)

        self.btn_rafraichir_logs = ttk.Button(
            barre_logs,
            text="Rafraîchir Logs",
            command=self.rafraichir_logs,
        )
        self.btn_rafraichir_logs.pack(side=tk.RIGHT)

        cadre_texte_logs = ttk.Frame(self.onglet_logs)
        cadre_texte_logs.pack(fill=tk.BOTH, expand=True)

        self.zone_logs = tk.Text(
            cadre_texte_logs,
            state=tk.DISABLED,
            wrap=tk.WORD,
            font=("Consolas", 9),
            bg="#1e1e1e",
            fg="#d4d4d4",
        )
        scroll_logs = ttk.Scrollbar(cadre_texte_logs, orient=tk.VERTICAL, command=self.zone_logs.yview)
        self.zone_logs.configure(yscrollcommand=scroll_logs.set)
        self.zone_logs.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_logs.pack(side=tk.RIGHT, fill=tk.Y)

        # Barre de statut en bas
        self.var_statut = tk.StringVar(value="Prêt. Double-cliquez sur une offre pour l'ouvrir.")
        barre_statut = ttk.Label(
            self.root,
            textvariable=self.var_statut,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=(8, 4),
        )
        barre_statut.pack(fill=tk.X, side=tk.BOTTOM)

    def _demarrer_ecouteur_udp(self) -> None:
        self.ecouteur_udp = EcouteurAlerteUDP(
            on_message=lambda message: self.root.after(0, self._afficher_bandeau_alerte, message),
            host=HOST,
            port=PORT_UDP,
            on_error=lambda err: self.root.after(
                0,
                self.var_statut.set,
                f"Écouteur UDP indisponible sur le port {PORT_UDP} ({err}).",
            ),
        )
        self.ecouteur_udp.demarrer()

    def _afficher_bandeau_alerte(self, message: str) -> None:
        if self._timer_bandeau is not None:
            self.root.after_cancel(self._timer_bandeau)

        self.bandeau_alerte.config(text=f"🔔 {message}")
        self.bandeau_alerte.pack(fill=tk.X, side=tk.TOP, before=self.root.winfo_children()[1])
        self._timer_bandeau = self.root.after(8000, self._masquer_bandeau_alerte)

    def _masquer_bandeau_alerte(self) -> None:
        self.bandeau_alerte.pack_forget()
        self._timer_bandeau = None

    def _construire_requete_mots_cles(self) -> str:
        saisie = [m.strip() for m in self.var_mots_cles.get().split(";") if m.strip()]
        extras_domaine = DOMAINES_FILTRE.get(self.var_domaine.get(), [])
        extras_type = TYPES_FILTRE.get(self.var_type.get(), [])

        vus = {m.lower() for m in saisie}
        for mot in [*extras_domaine, *extras_type]:
            if mot.lower() not in vus:
                saisie.append(mot)
                vus.add(mot.lower())

        return ";".join(saisie)

    @staticmethod
    def _extraire_date_expiration(offre) -> str:
        attributs = (
            "DateLimite",
            "date_limite",
            "date_expiration",
            "expiration",
            "deadline",
            "_date_limite",
        )
        for attr in attributs:
            valeur = offre.get(attr) if isinstance(offre, dict) else getattr(offre, attr, None)
            if valeur is not None:
                texte = str(valeur).strip()
                if texte:
                    return texte
        return "Non précisée"

    def _set_boutons_etat(self, etat: str) -> None:
        for btn in (self.btn_lancer, self.btn_forcer, self.btn_benchmark, self.btn_rafraichir_logs):
            btn.config(state=etat)

    def _envoyer_requete_tcp(self, commande: str):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client_tcp:
            client_tcp.settimeout(35.0)
            client_tcp.connect((HOST, PORT_TCP))
            envoyer_message(client_tcp, commande.encode("utf-8"))
            payload = recevoir_message(client_tcp)
        return pickle.loads(payload)

    def _demarrer_requete_radar(self, forcer: bool = False) -> None:
        mots_cles = self._construire_requete_mots_cles()
        if not mots_cles:
            messagebox.showwarning(
                "StageRadar",
                "Veuillez saisir au moins un mot-clé ou choisir un domaine/type.",
            )
            return

        self._set_boutons_etat(tk.DISABLED)
        if forcer:
            self.var_statut.set("Collecte forcée en cours auprès du serveur StageRadar...")
            commande = f"__FORCE__:{mots_cles}"
        else:
            self.var_statut.set("Recherche en cours auprès du serveur StageRadar...")
            commande = mots_cles

        threading.Thread(
            target=self._requete_tcp_worker,
            args=(commande,),
            daemon=True,
        ).start()

    def lancer_radar(self) -> None:
        #Déclenche une requête TCP asynchrone dans un thread worker
        self._demarrer_requete_radar(forcer=False)

    def forcer_collecte(self) -> None:
        #Déclenche une collecte réseau forcée (__FORCE__:) dans un thread worker."""
        self._demarrer_requete_radar(forcer=True)

    def lancer_benchmark(self) -> None:
        #Déclenche le mode Benchmark (Séquentiel vs Parallèle) sur le serveur TCP."""
        self._set_boutons_etat(tk.DISABLED)
        self.var_statut.set("Exécution du Benchmark (Séquentiel vs Parallèle)...")

        threading.Thread(target=self._benchmark_tcp_worker, daemon=True).start()

    def rafraichir_logs(self) -> None:
        #Récupère les 30 derniers logs système via la commande __LOGS__."""
        self._set_boutons_etat(tk.DISABLED)
        self.var_statut.set("Actualisation des logs système...")
        threading.Thread(target=self._logs_tcp_worker, daemon=True).start()

    def _benchmark_tcp_worker(self) -> None:
        #Envoie '__BENCHMARK__' au serveur TCP et récupère les métriques comparatives."""
        try:
            resultat = self._envoyer_requete_tcp("__BENCHMARK__")
            self.root.after(0, self._afficher_benchmark, resultat)
        except Exception as err:
            self.root.after(0, self._gerer_erreur_requete, str(err))

    def _requete_tcp_worker(self, mots_cles: str) -> None:
        #Interroge le serveur TCP 50000 avec framing et désérialise via pickle."""
        try:
            reponse = self._envoyer_requete_tcp(mots_cles)
            self.root.after(0, self._afficher_resultats, reponse)
        except Exception as err:
            self.root.after(0, self._gerer_erreur_requete, str(err))

    def _logs_tcp_worker(self) -> None:
        #Interroge le serveur TCP avec __LOGS__ et met à jour l'onglet Journal Système."""
        try:
            reponse = self._envoyer_requete_tcp("__LOGS__")
            self.root.after(0, self._afficher_logs_reponse, reponse)
        except Exception as err:
            self.root.after(0, self._gerer_erreur_requete, str(err))

    def _mettre_a_jour_logs(self, logs: list[str]) -> None:
        #Remplit la zone texte en lecture seule avec les logs reçus."""
        if not logs:
            return
        self.zone_logs.config(state=tk.NORMAL)
        self.zone_logs.delete("1.0", tk.END)
        self.zone_logs.insert(tk.END, "\n".join(logs) + "\n")
        self.zone_logs.see(tk.END)
        self.zone_logs.config(state=tk.DISABLED)

    def _afficher_logs_reponse(self, reponse: dict) -> None:
        #Affiche les logs suite à un clic sur 'Rafraîchir Logs'.
        logs = reponse.get("logs", []) if isinstance(reponse, dict) else []
        self._mettre_a_jour_logs(logs)
        self._set_boutons_etat(tk.NORMAL)
        self.var_statut.set(f"Journal système actualisé ({len(logs)} entrée(s)).")

    def _afficher_benchmark(self, resultat: dict) -> None:
        #Affiche la boîte de dialogue comparant Séquentiel vs Parallèle (asyncio + Pool).
        self._set_boutons_etat(tk.NORMAL)

        echantillon = resultat.get("echantillon", 5)
        t_seq = resultat.get("temps_sequentiel", 0.0)
        t_par = resultat.get("temps_parallele", 0.0)
        accel = resultat.get("acceleration", 1.0)
        nb_offres = resultat.get("nb_offres_scoring", 0)
        t_sc_seq = resultat.get("temps_scoring_seq", 0.0)
        t_sc_pool = resultat.get("temps_scoring_pool", 0.0)

        self.var_statut.set("Benchmark terminé.")
        message = (
            f"=== Collecte I/O-bound ({echantillon} sources) ===\n"
            f"• Boucle séquentielle : {t_seq:.3f} s\n"
            f"• Parallèle (asyncio.gather) : {t_par:.3f} s\n"
            f"• Facteur d'accélération : {accel:.2f}x\n\n"
            f"=== Scoring CPU-bound ({nb_offres} offres) ===\n"
            f"• Séquentiel : {t_sc_seq:.3f} s\n"
            f"• Parallèle (multiprocessing.Pool) : {t_sc_pool:.3f} s"
        )
        messagebox.showinfo("Benchmark Séquentiel vs Parallèle", message)

    def _afficher_resultats(self, reponse: dict) -> None:
        #Remplit le Treeview Résultats et met à jour les logs.
        if isinstance(reponse, dict):
            offres = reponse.get("offres", [])
            resume_perf = reponse.get("resume_perf", "")
            logs = reponse.get("logs", [])
        else:
            offres = reponse
            resume_perf = ""
            logs = []

        if resume_perf:
            self.var_perf.set(resume_perf)
        if logs:
            self._mettre_a_jour_logs(logs)

        for item in self.tableau.get_children():
            self.tableau.delete(item)
        self._urls_par_item.clear()

        for offre in offres:
            statut = "URGENT (<7j)" if offre.EstUrgente else "Standard"
            badge_new = "[NEW]" if getattr(offre, "est_nouvelle", False) is True else ""
            match_pct = f"{getattr(offre, 'match_pct', 0)}%"
            expiration = self._extraire_date_expiration(offre)
            explication = getattr(offre, "explication_score", "")

            tags = ()
            if offre.EstUrgente:
                tags = ("urgent",)
            elif offre.Score >= 20:
                tags = ("top_score",)
            if badge_new:
                tags = tags + ("nouvelle",)

            item_id = self.tableau.insert(
                "",
                tk.END,
                values=(
                    offre.Score,
                    match_pct,
                    badge_new,
                    statut,
                    offre.Titre,
                    offre.Organisme,
                    expiration,
                    explication,
                ),
                tags=tags,
            )
            self._urls_par_item[item_id] = offre.Url

        self.notebook.select(self.onglet_resultats)
        self._set_boutons_etat(tk.NORMAL)
        self.var_statut.set(
            f"{len(offres)} opportunité(s) trouvée(s). Double-cliquez sur une ligne pour ouvrir l'annonce."
        )

    def _gerer_erreur_requete(self, erreur: str) -> None:
        #Réactive les boutons et affiche l'erreur de connexion au serveur.
        self._set_boutons_etat(tk.NORMAL)
        self.var_statut.set(f"Erreur de connexion au serveur : {erreur}")
        messagebox.showerror(
            "Erreur StageRadar",
            f"Impossible de contacter le serveur ({HOST}:{PORT_TCP}).\nDétail : {erreur}",
        )

    def _ouvrir_url_selection(self, _event) -> None:
        #Ouvre l'URL de l'opportunité double-cliquée dans l'onglet Résultats.
        selection = self.tableau.selection()
        if not selection:
            return
        url = self._urls_par_item.get(selection[0])
        if url:
            webbrowser.open(url)


if __name__ == "__main__":
    racine = tk.Tk()
    app = StageRadarApp(racine)
    racine.mainloop()
