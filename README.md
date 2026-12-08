# StageRadar

Agrégateur intelligent et distribué d'offres de stages, PFE et bourses d'études.

## Architecture

- **Programmation Orientée Objet (`modeles.py`)** : hiérarchie autour de la classe abstraite `Opportunite` (`OffreStage`, `Bourse`), avec calcul de score de pertinence, bonus PFE et détection d'urgence (`< 7 jours`).
- **Protocole réseau TCP cadré (`protocole.py`)** : module commun sans dépendance au serveur ni au GUI fournissant `envoyer_message`, `_recvall` et `recevoir_message` avec préfixe de taille sur 4 octets (`struct.pack("!I", ...)` / `struct.unpack("!I", ...)`).
- **Collecte asynchrone I/O-bound (`collecteur.py`)** : interrogation parallèle de 28 sources hybrides (APIs JSON + flux RSS/Atom) via `asyncio.gather`, `asyncio.to_thread` et `asyncio.wait_for` (timeout HTTP aligné à `TIMEOUT_HTTP = 3.0` s / `3.5` s), avec déduplication par titre normalisé.
- **Serveur distribué (`serveur_radar.py`)** :
  - **Serveur TCP multi-thread** (`127.0.0.1:50000`) avec échange d'objets sérialisés via `pickle` (communication locale conforme au cours Chap. 2 / TD 2).
  - **Scoring CPU-bound parallèle** via `multiprocessing.Pool(processes=4)` (`starmap` sur la fonction de haut niveau `evaluer_opportunite`).
  - **Cache partagé thread-safe** protégé par `threading.Lock()` (`verrou_cache`) avec `copy.deepcopy` pour éviter toute race condition sur `offre._score` entre threads clients et thread démon.
  - **Thread démon** (`tache_resume_quotidien`) mettant à jour périodiquement `resume_jour.txt` avec le Top 5.
  - **Notifications Push UDP** (`127.0.0.1:50001`) déclenchées dès que le meilleur score atteint `>= 20`.
- **Interface graphique (`client_gui.py`)** : client Tkinter avec filtre par mots-clés et domaine, mode Benchmark (Séquentiel vs Parallèle), tableau `ttk.Treeview` coloré et écouteur UDP démon affichant un bandeau d'alerte pendant 8 secondes.

## Choix de conception

- **Pool de processus unique** : un seul `mp.Pool(processes=4)` est créé au démarrage du serveur dans `if __name__ == "__main__":`, partagé entre toutes les requêtes clients, puis fermé proprement dans un bloc `finally:` (`pool.close(); pool.join()`), évitant le surcoût de création de processus à chaque requête.
- **Cache Singleflight** : `asyncio.run(collecter_toutes_sources(SOURCES))` est exécuté à l'intérieur de `with verrou_cache:` afin d'empêcher plusieurs clients simultanés de déclencher plusieurs collectes réseau identiques en parallèle lorsque le cache est vide ou expiré.
- **Mode démo hors-ligne transparent** : les sources en échec ou expirées sont ignorées proprement avec un log discret. Le jeu de démonstration (`[MODE DÉMO - Hors-ligne] `, URL `https://demo-hors-ligne.local/stageradar`) n'est activé que si `0` offre réelle n'a été collectée sur l'ensemble des sources.

## Lancement

1. Démarrer le serveur dans un premier terminal :
   ```bash
   python serveur_radar.py
   ```
2. Démarrer l'interface graphique dans un second terminal :
   ```bash
   python client_gui.py
   ```
3. *(Optionnel)* Démarrer le tableau de bord Web en parallèle dans un autre terminal :
   ```bash
   python web_dashboard/app.py
   ```
   Puis ouvrir `http://127.0.0.1:8080` dans votre navigateur. Le client Web interroge le même serveur TCP (`127.0.0.1:50000`) via `protocole.py` en parallèle du client Tkinter.

## Tests

```bash
python test_stageradar.py
```
