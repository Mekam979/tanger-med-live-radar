# 🚢 Tanger Med Live Radar

Pipeline DataOps **temps réel** qui suit le trafic maritime autour du port de **Tanger Med** :
flux AIS en continu → Bronze → validation par **contrat de données dynamique** → Silver → PostgreSQL → transformations métier → **Gold**, orchestré par **Airflow**, enrichi par la **météo marine** (Open-Meteo).

**Module :** Ingénierie des Pipelines et DataOps — Pr. Jamal El Abdelkhalki — EST Tétouan (IDBI-S5)
**Équipe :** Ayman El Khaldi · Mekam979 · binôme cybersécurité (Red/Blue — étape 10)

---

## 📊 Avancement (vérifié par exécution, 2026-12-05)

| # | Étape | Statut | Preuve |
|---|-------|--------|--------|
| 0 | Repo GitHub + structure | ✅ | github.com/Mekam979/tanger-med-live-radar |
| 1 | Source AIS réelle continue (WebSocket) | ✅ | 99 événements collectés |
| 2 | Contrat de données dynamique v1 | ✅ | `contracts/contract.yaml` (construit depuis les données réelles) |
| 3 | Validation Bronze → Silver + quarantaine | ✅ | **99/99 Silver, 0 quarantaine** |
| 4 | PostgreSQL (Silver) | ✅ | 99 lignes, **52 bateaux distincts (MMSI)** |
| 5 | Transformations métier | ✅ | AU_PORT 37 · TRANSIT 34 · MOUILLAGE 24 · APPROCHE 4 |
| 6 | Couche Gold | ✅ | 3 tables : zones, dernières positions, trafic horaire |
| 7 | Airflow horaire + backfill | 🔧 | Compose séparé Airflow 2.10.5 + LocalExecutor, à démarrer/valider |
| 8 | Enrichissement météo (Open-Meteo) | ✅ | `weather_observations` — tâche DAG parallèle, run 5/5 success |
| 9 | Dashboard radar (React + FastAPI) | 🔧 | DAG runs/task logs intégrés; validation réelle après l'Étape 7 |
| 10 | Sécurité Red/Blue + rapport final | ⬜ | Voir `docs/SECURITY.md` |

## 🗺️ Architecture réelle

```
Open Waters AIS (WebSocket, anonyme) ──► consumer/ais_consumer.py
                                              │  (reconnexion auto)
                                              ▼
                              Bronze : data/bronze/date=…/hour=…/events.jsonl
                                              │
Airflow (DAG horaire) :   validate ──► record_metrics ──► load ──► transform ──► gold
                             │            │          │           │
   contracts/contract.yaml ──┘            ▼          ▼           ▼
   (règles, jamais de code)     PostgreSQL : silver_positions → silver_enriched → gold_*
                             │
                             └─✗─► data/quarantine/…/quarantine.jsonl (motifs, jamais de crash)

Open-Meteo (Forecast + Marine, sans clé) ──► consumer/weather.py ──► weather_observations
        (tâche DAG indépendante, en parallèle de la chaîne AIS)

Dashboard React ──► FastAPI ──► PostgreSQL : Gold + météo + métriques qualité des runs
```

Le panneau **Pipeline overview** affiche le calendrier Airflow, le contrat dynamique, les propriétés d'idempotence/backfill et le nombre de lignes disponibles dans les tables Silver, enrichies, Gold et météo. Il indique la présence des sorties en base, pas le statut d'exécution des tâches Airflow. La page Pipeline affiche aussi les métriques qualité par partition et les logs des tâches Airflow.

## 🧩 Choix de conception (défendables en soutenance)

- **Source** : AISStream ferme le 31/12/2026 et ne crée plus de clés → remplacé par **Open Waters AIS** (anonyme, sans clé), vérifié en direct (WebSocket + REST, ~100 bateaux sur la zone).
- **Contrat dynamique v3** : les règles de validation, les champs autorisés et les paramètres numériques de transformation vivent dans `contract.yaml`. Un nouveau champ avec `silver_name` est validé sans ajouter de branche dédiée et conservé dans `contract_fields`; les événements Silver portent aussi `contract_version` et `ingestion_source`.
- **Sentinelles AIS** gérées par le contrat : `TrueHeading = 511` et `Timestamp = 60` signifient « non disponible » → `NULL` en Silver, pas un rejet.
- **Idempotence SQL** : `event_id` clé primaire + `ON CONFLICT DO UPDATE` limité aux métadonnées du contrat; le second chargement PostgreSQL doit annoncer `0` nouvelle ligne.
- **Backfill par partition** : chaque run Airflow traite l'heure UTC de `data_interval_start`; une plage historique se rejoue explicitement avec `airflow dags backfill`.
- **Configuration par environnement** : `consumer/db_config.py` lit `PGHOST/PGPORT/…` — le même code tourne en local (`localhost:5433`) et dans Airflow (`host.docker.internal`).
- **Classification métier** (`transform.py`) : facteur de conversion, rayon terrestre et seuils/statuts de zone sont lus depuis le contrat; la formule Haversine et l'ordre de priorité restent dans le code.
- **Météo métier** : conditions évaluées `CALMES / AGITEES / DIFFICILES` (rafales et hauteur de vagues) — le lien météo ↔ opérations portuaires. Retry/backoff anti-429 intégré.

## ▶️ Lancer en local

Prérequis : Docker Desktop, Node.js 22+ pour le dashboard web, Python pour le pipeline et l'API.

### Tests unitaires du pipeline

```powershell
python -m pip install -r requirements-test.txt
python -m pytest
```

Comportement AIS vérifié : `Cog=360` est accepté et conservé tel quel dans Silver; il n'est pas normalisé à `0`.

```bash
# Lancer la base, l'API FastAPI et le dashboard React dans Docker
docker compose up --build -d
# Dashboard : http://localhost:8501
# Documentation API : http://localhost:8000/docs
```

Dans la sidebar, **Tableau de bord** affiche le radar, les filtres par zone, les indicateurs et les graphiques. **Pipeline** ouvre le **Studio du pipeline** : tu peux ajouter, paramétrer et supprimer les étapes optionnelles, enregistrer les changements ou revenir à la version précédente. Les étapes obligatoires restent verrouillées. Le Studio indique quand Airflow a rechargé le DAG; les anomalies, alertes, contrôles de partition et logs sont aussi visibles sur cette page.

Pour arrêter les conteneurs sans supprimer la base de données ni les autres données :

```powershell
# Stack du dashboard, de l'API et de PostgreSQL
docker compose stop

# Stack Airflow séparée (si elle a été démarrée)
docker compose --env-file .env -f airflow/docker-compose.yml stop
```

Ne rajoute pas `-v` à une commande `down` : cela supprimerait les volumes de données. Pour redémarrer, relance les commandes `docker compose up` correspondantes.

Sur **Pipeline**, sélectionne une date et une heure UTC, puis :

- **Run backfill** exécute `validate.py`, `record_metrics.py`, `load_silver.py`, `transform.py` et `gold.py` pour cette partition. Cela écrit dans les dossiers Silver/quarantaine et dans PostgreSQL; `gold.py` supprime puis reconstruit les tables Gold globales (comportement existant).
- **Test idempotence** exécute `load_silver.py` deux fois pour la même partition, puis affiche les lignes insérées lors des deux passages. Le second résultat attendu est `0`.

Ces opérations commencent uniquement après clic et confirmation. Elles nécessitent PostgreSQL disponible et un fichier Silver existant pour l'heure choisie lors du test d'idempotence. Les étapes, erreurs et sorties sont visibles dans le panneau d'exécution. Pour tester sans toucher aux données, utilise une copie locale du dépôt et une base PostgreSQL isolée.

Ces actions lancent les scripts directement depuis le conteneur API : elles ne créent pas de `DagRun` Airflow. Pour une exécution orchestrée et visible dans Airflow, utilise son DAG planifié ou sa commande `airflow dags backfill`.

### Monitoring qualité du pipeline

Après la validation de chaque partition, le DAG Airflow, le reprocess et le backfill du dashboard appellent `consumer/record_metrics.py`. Le script compte les lignes non vides lues en Bronze, les événements écrits en Silver et ceux mis en quarantaine, puis enregistre `pipeline_run_metrics` dans le PostgreSQL projet `tanger_med`. Le score est `valid_rows / rows_read × 100`, arrondi à deux décimales; une partition vide a un score `NULL` car le ratio n'est pas défini. Les métriques sont historisées, une ligne par exécution de partition.

L'endpoint `GET /api/pipeline/metrics?limit=20` fournit les métriques récentes au panneau **Pipeline run metrics**, placé à côté des logs Airflow. Avant la première exécution de validation, le panneau indique qu'aucune métrique n'a encore été initialisée.

### Développement du dashboard

```bash
# Terminal 1 : PostgreSQL
docker compose up -d warehouse

# Terminal 2 : API (depuis la racine du projet)
pip install -r dashboard/requirements.txt
python -m uvicorn dashboard.api:app --reload --host 127.0.0.1 --port 8000

# Terminal 3 : frontend
cd dashboard/frontend
npm install
npm run dev
# Vite : http://localhost:5173
```

Pour remplir les tables, lancez la collecte et le pipeline comme ci-dessous :

```bash
# Dépendances du pipeline
pip install websockets pyyaml psycopg2-binary

# Collecte temps réel (laisser tourner, Ctrl+C pour arrêter)
python consumer/ais_consumer.py

# Pipeline manuel (sans options, les scripts traitent toutes les partitions)
python consumer/validate.py      # Bronze -> Silver + quarantaine
python consumer/load_silver.py   # Silver -> PostgreSQL
python consumer/transform.py     # enrichissement métier
python consumer/gold.py          # tables Gold

# Traiter une seule partition UTC (mêmes options pour les quatre scripts)
python consumer/validate.py --date 2026-12-05 --hour 19
python consumer/load_silver.py --date 2026-12-05 --hour 19
python consumer/transform.py --date 2026-12-05 --hour 19
python consumer/gold.py --date 2026-12-05 --hour 19
python consumer/weather.py       # météo Open-Meteo

```

`transform.py` limite les lignes aux `event_id` présents dans le fichier Silver de cette partition; il ne déduit pas la partition à partir de `event_time`. `gold.py` accepte les mêmes options, mais refait volontairement les agrégats sur toute la table `silver_enriched`.

### Contrat v2 et reprocess (innovation)

Le contrat v3 conserve le champ `flag` introduit en v2 et déclare aussi `ingestion_source` (`live`, `replay` ou `simulated`). La validation s'appuie toujours sur les champs du YAML; les champs déclarés avec un `silver_name` mais sans colonne Silver standard restent dans le JSON `contract_fields`. `ingestion_source` est une colonne Silver dédiée. Les colonnes `contract_version`, `contract_fields` et `ingestion_source` sont migrées automatiquement au prochain chargement; les événements historiques sans cette dernière valeur sont rétrocompatiblement considérés `live`.

Les paramètres numériques de vitesse, rayon Haversine et classification `zone_status` sont configurables dans `transformations`. Le calcul Haversine, l'ordre de priorité (AU_PORT avant MOUILLAGE avant TRANSIT) et le mécanisme de lecture/écriture restent implémentés en Python.

Pour rejouer les partitions Bronze existantes comprises entre deux heures UTC inclusives :

```powershell
python consumer/reprocess.py --start-date 2026-12-06 --start-hour 16 --end-date 2026-12-06 --end-hour 16
```

Le script ignore les heures sans fichier Bronze, exécute `validate → record_metrics → load_silver → transform` pour chaque partition trouvée, affiche la progression `n/N`, puis rafraîchit Gold une seule fois après toute la plage. Il s'arrête explicitement si une étape échoue. Le chargement met à jour la version et les champs contractuels en cas de conflit, sans insérer de doublon `event_id`.

**Démo en cinq commandes** (choisir une partition Bronze existante; le reprocess écrit dans Silver/PostgreSQL et Gold est reconstruit) :

```powershell
# 1. Vérifier/démarrer le PostgreSQL projet
docker compose up -d warehouse

# 2. Reprocesser une partition sous le contrat v3
python consumer/reprocess.py --start-date 2026-12-06 --start-hour 16 --end-date 2026-12-06 --end-hour 16

# 3. Vérifier la version et la présence du champ dynamique
docker compose exec warehouse psql -U radar -d tanger_med -c "SELECT contract_version, count(*) AS rows, count(*) FILTER (WHERE contract_fields ? 'flag') AS rows_with_flag FROM silver_positions GROUP BY contract_version ORDER BY contract_version;"

# 4. Recharger la même partition pour vérifier l'idempotence
python consumer/load_silver.py --date 2026-12-06 --hour 16

# 5. Inspecter les champs dynamiques conservés
docker compose exec warehouse psql -U radar -d tanger_med -c "SELECT contract_version, ingestion_source, contract_fields FROM silver_positions WHERE contract_version = 3 ORDER BY event_time DESC LIMIT 5;"
```

La propriété `flag` reste optionnelle : `rows_with_flag` vaut zéro si les événements AIS de cette partition ne la fournissent pas. Les tests ajoutent un `flag` à un événement temporaire et vérifient son stockage sous `contract_fields`, sans changer le code de validation. Pour une démonstration sans risque sur les données du projet, exécuter ces commandes sur une copie avec une base PostgreSQL isolée.

### Source abstraite, replay et archive Bronze (Étape 6)

`consumer/ais_consumer.py` consomme maintenant une abstraction `EventSource`: Open Waters reste la source live par défaut et `JSONLReplaySource` lit un fichier JSONL. La commande de replay est :

```powershell
python consumer/ais_consumer.py --replay data/sample_ais.jsonl --speed 10
```

`--speed` est un multiplicateur des intervalles entre timestamps d'événements (par défaut `1`, donc temps réel; `0` désactive l'attente). Pour marquer un fichier de test comme simulé, ajoute `--source simulated`; autrement le replay est marqué `replay`. Le consumer écrit `ingestion_source` dans Bronze, puis validation et chargement conservent ce champ jusqu'à `silver_positions`. Le champ fournisseur AIS original `source` reste inchangé. Le replay ajoute des lignes à Bronze, donc utilise une copie des données pour les essais.

Pour exporter Bronze en archive compressée, avec une destination par défaut hors du dépôt :

```powershell
python consumer/export_bronze.py
```

Ou préciser un chemin externe au dépôt :

```powershell
python consumer/export_bronze.py --output "$HOME\bronze-archive.tar.gz"
```

Le script refuse un chemin de sortie dans le dépôt et ne remplace pas une archive déjà existante. L'archive ne contient que les fichiers Bronze et n'est pas ajoutée à Git.

### Airflow reproductible (Étape 7)

Le stack Airflow du dépôt est indépendant du stack projet : Airflow **2.10.5** épinglé, **LocalExecutor**, un PostgreSQL interne dédié aux métadonnées et aucun Celery/Redis/Flower. Ce PostgreSQL interne n'est pas `tanger_med`. Le scheduler accède au PostgreSQL projet via `PGHOST=host.docker.internal` et le port `PGPORT` (5433 par défaut). Le projet et les DAGs sont montés sous `/opt/airflow/project` et `/opt/airflow/dags`; seuls `consumer/`, `contracts/` et `data/` sont montés pour ne pas exposer le `.env` racine dans le conteneur.

L'image personnalisée installe `psycopg2-binary`, `PyYAML` et `requests` avec les contraintes officielles Airflow 2.10.5 correspondant à la version Python réellement présente dans l'image `apache/airflow:2.10.5`. Les logs et la base de métadonnées ont des volumes nommés séparés.

Le [guide officiel Airflow](https://airflow.apache.org/docs/apache-airflow/2.10.5/howto/docker-compose/index.html) recommande **4 Go de RAM minimum** pour Docker (idéalement 8 Go); **8 Go sont conseillés** si tu lances simultanément Airflow, le PostgreSQL projet et le dashboard.

Avant le premier démarrage, fusionne les nouvelles variables de `.env.example` dans ton `.env` local existant (ne remplace pas le fichier). Génère les secrets, puis remplace les valeurs fictives :

```powershell
python -c "import base64,secrets; print('AIRFLOW_METADATA_PASSWORD=' + secrets.token_hex(24)); print('AIRFLOW_ADMIN_PASSWORD=' + secrets.token_urlsafe(24)); print('AIRFLOW_FERNET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print('AIRFLOW_WEBSERVER_SECRET_KEY=' + secrets.token_urlsafe(32))"
```

Le `.env` n'est pas versionné. `AIRFLOW_ADMIN_USERNAME` et `AIRFLOW_ADMIN_PASSWORD` alimentent le compte admin et l'authentification Basic du panneau; la [configuration officielle Airflow 2.10.5](https://airflow.apache.org/docs/apache-airflow/2.10.5/docker-compose.yaml) active les backends `airflow.api.auth.backend.basic_auth` et `airflow.api.auth.backend.session`.

Démarrage à lancer depuis la racine du dépôt (je ne lance pas les services pendant cette étape) :

```powershell
# 1. Démarrer le PostgreSQL du projet, en gardant son volume
docker compose up -d warehouse

# 2. Vérifier la configuration Airflow sans démarrer de service
docker compose --env-file .env -f airflow/docker-compose.yml config --quiet

# 3. Construire Airflow 2.10.5, migrer sa base interne, créer le compte admin et démarrer webserver + scheduler
docker compose --env-file .env -f airflow/docker-compose.yml up --build -d

# 4. Contrôler les services
docker compose --env-file .env -f airflow/docker-compose.yml ps
```

Ne lance pas `down -v` : cela supprimerait aussi le volume des métadonnées Airflow. Pour arrêter sans supprimer les données : `docker compose --env-file .env -f airflow/docker-compose.yml stop`.

Vérifications après démarrage : ouvre `http://localhost:8081`, connecte-toi avec les valeurs admin du `.env`, puis vérifie que `tanger_med_pipeline` apparaît et n'est pas en pause. Le DAG est planifié `@hourly`; son `data_interval_start` UTC fournit `--date` et `--hour`. `catchup=False` évite de lancer automatiquement toutes les anciennes heures, et `max_active_runs=1` sérialise les exécutions, notamment le rafraîchissement complet de Gold.

Pour rejouer manuellement les heures 19:00 et 20:00 UTC du 5 décembre 2026, depuis la racine du dépôt :

```powershell
docker compose --env-file .env -f airflow/docker-compose.yml exec airflow-scheduler airflow dags backfill tanger_med_pipeline --start-date "2026-12-05T19:00:00+00:00" --end-date "2026-12-05T20:00:00+00:00"
```

Le backfill crée un run par intervalle horaire dans la plage demandée. Garde la plage petite au premier essai : une date de départ trop ancienne peut générer un grand nombre de runs et saturer le PC. Le chargement Silver est idempotent grâce à `event_id` clé primaire et `ON CONFLICT DO NOTHING`; pour le vérifier après le premier passage, relance deux fois `load_silver.py` avec la même date/heure dans le conteneur `airflow-scheduler` et vérifie que le second passage annonce `0` nouvelle ligne :

```powershell
docker compose --env-file .env -f airflow/docker-compose.yml exec airflow-scheduler python /opt/airflow/project/consumer/load_silver.py --date 2026-12-05 --hour 19
```

Le panneau **DAG runs & task logs** du dashboard lira ces mêmes runs/logs via `http://host.docker.internal:8081/api/v1`. Après avoir configuré les identifiants dans `.env`, recrée l'API du dashboard :

```powershell
docker compose up -d api web
```

## 🗂️ Structure

```
consumer/    ais_consumer.py · sources.py · export_bronze.py · validate.py · record_metrics.py · load_silver.py · transform.py · gold.py · reprocess.py · weather.py · db_config.py
contracts/   contract.yaml (contrat dynamique v3)
airflow/     docker-compose.yml · Dockerfile · requirements.txt · dags/tanger_med_pipeline.py
dashboard/   api.py (FastAPI) · frontend/ (React + TypeScript + Leaflet) · Dockerfiles
data/        bronze/ · silver/ · quarantine/ · bronze_weather/  (local, ignoré par Git)
docs/        SECURITY.md
```

## ☁️ Hébergement (décidé : plus tard)

Local d'abord (décision du 2026-12-05). Cible Phase C : **Neon** (PostgreSQL cloud gratuit, partagé entre binômes), hébergement web statique pour React et une API FastAPI, consumer sur PC ou VPS. Migration triviale grâce à l'idempotence : changer la connexion (`.env`) puis relancer `load → transform → gold`.

## ⚠️ Limites connues

- Open Waters anonyme : limites de connexions/débit de l'offre gratuite ; données AIS = bateaux émettant avec AIS actif, couverture terrestre uniquement.
- Données et PostgreSQL **locaux** pour le moment (voir Hébergement).
- La zone surveillée (bbox 35.7,-6.2 → 36.0,-5.3) couvre Tanger Med, son mouillage et une partie du trafic du Détroit (d'où la classe TRANSIT).

## 🔐 Sécurité

Surfaces d'entrée, menaces (MMSI faux, vitesse impossible, téléportation, JSON malformé) et plan Red/Blue : voir `docs/SECURITY.md`. Aucun secret dans le code ni dans Git (`.env` ignoré, aucun mot de passe en dur hors base locale de développement).
## 🤝 Workflow Git (équipe)

- `main` est protégé par convention : **jamais de push direct**, uniquement via Pull Request.
- Une branche par sujet : `feat/…`, `fix/…`, `refactor/…`, `sec/…` (cybersécurité), `docs/…`.
- Commits : `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `sec:`.
- Avant de travailler : `git pull --rebase origin main`.
- Chaque PR est relue par un autre membre et indique **comment elle a été testée**.
- Jamais de secret dans Git : `.env` est ignoré, seul `.env.example` (valeurs fictives) est versionné.

## 🧾 Backlog (revue du 2026-12-05)

| Priorité | Sujet | Détail |
|---|---|---|
| 🔴 | Secrets | Mot de passe de dev par défaut dans `db_config.py` et `docker-compose.yml` ; port 5433 exposé sur toutes les interfaces → passer par `.env` et `127.0.0.1:5433` |
| 🔴 | Tests | Aucun test de données invalides : vérifier que la quarantaine se remplit (0 rejet à ce jour) |
| 🟠 | Backfill | Le traitement par partition (`data_interval`) est implémenté; rejouer une plage courte et vérifier le second chargement à 0 nouvelle ligne |
| 🟠 | Airflow | Nouveau stack 2.10.5/LocalExecutor implémenté; démarrer et valider avant clôture de l'Étape 7 |
| 🟠 | Source AIS | Lire les conditions d'utilisation d'Open Waters AIS ; conserver une archive Bronze + un mode replay |
| 🟡 | Contrat | Règles de transformation encore codées dans `transform.py` ; vérifier le traitement de `Cog = 360` |
| 🟡 | Bonus | Page de contrôle du contrat, Control Center, Red Team Lab |

## 📚 Crédits

- Positions AIS : Open Waters AIS (voir le champ `attribution` conservé en Bronze).
- Météo : données Open-Meteo.com.
