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
Airflow (DAG horaire) :   validate ──► load ──► transform ──► gold
                             │            │          │           │
   contracts/contract.yaml ──┘            ▼          ▼           ▼
   (règles, jamais de code)     PostgreSQL : silver_positions → silver_enriched → gold_*
                             │
                             └─✗─► data/quarantine/…/quarantine.jsonl (motifs, jamais de crash)

Open-Meteo (Forecast + Marine, sans clé) ──► consumer/weather.py ──► weather_observations
        (tâche DAG indépendante, en parallèle de la chaîne AIS)

Dashboard React ──► FastAPI ──► PostgreSQL : Gold + météo, carte, KPI, zones, conditions, métriques des sorties pipeline
```

Le panneau **Pipeline overview** affiche le calendrier Airflow, le contrat dynamique, les propriétés d'idempotence/backfill et le nombre de lignes disponibles dans les tables Silver, enrichies, Gold et météo. Il indique la présence des sorties en base, pas le statut d'exécution des tâches Airflow.

## 🧩 Choix de conception (défendables en soutenance)

- **Source** : AISStream ferme le 31/12/2026 et ne crée plus de clés → remplacé par **Open Waters AIS** (anonyme, sans clé), vérifié en direct (WebSocket + REST, ~100 bateaux sur la zone).
- **Contrat dynamique** : toutes les règles vivent dans `contract.yaml` (types, plages, champs requis). `validate.py` n'a **aucune règle codée en dur** : changer le contrat change la validation sans toucher au code. Un champ inconnu ou une règle violée part en **quarantaine avec motif** — jamais de crash.
- **Sentinelles AIS** gérées par le contrat : `TrueHeading = 511` et `Timestamp = 60` signifient « non disponible » → `NULL` en Silver, pas un rejet.
- **Idempotence partout** : `event_id` clé primaire + `ON CONFLICT DO NOTHING / DO UPDATE`. Relancer n'importe quel script ne crée **aucun doublon** (prouvé : 2ᵉ run de chargement = 0 ligne ajoutée).
- **Backfill par conception** : chaque run rescane **toutes** les partitions Bronze ; une heure manquée est rattrapée automatiquement par le run suivant.
- **Configuration par environnement** : `consumer/db_config.py` lit `PGHOST/PGPORT/…` — le même code tourne en local (`localhost:5433`) et dans Airflow (`host.docker.internal`).
- **Classification métier** (`transform.py`) : `speed_kmh = Sog × 1.852`, distance haversine au port (35.895, −5.502), `zone_status` par règles explicables (statut nav + distance + vitesse) : `AU_PORT / MOUILLAGE / APPROCHE / TRANSIT`.
- **Météo métier** : conditions évaluées `CALMES / AGITEES / DIFFICILES` (rafales et hauteur de vagues) — le lien météo ↔ opérations portuaires. Retry/backoff anti-429 intégré.

## ▶️ Lancer en local

Prérequis : Docker Desktop, Node.js 22+ pour le dashboard web, Python pour le pipeline et l'API.

```bash
# Lancer la base, l'API FastAPI et le dashboard React dans Docker
docker compose up --build -d
# Dashboard : http://localhost:8501
# Documentation API : http://localhost:8000/docs
```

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

# Pipeline manuel (ou laisser Airflow le faire chaque heure)
python consumer/validate.py      # Bronze -> Silver + quarantaine
python consumer/load_silver.py   # Silver -> PostgreSQL
python consumer/transform.py     # enrichissement métier
python consumer/gold.py          # tables Gold
python consumer/weather.py       # météo Open-Meteo

```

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

Vérifications après démarrage : ouvre `http://localhost:8081`, connecte-toi avec les valeurs admin du `.env`, puis vérifie que `tanger_med_pipeline` apparaît et n'est pas en pause. Le DAG est planifié `@hourly`; attends son prochain créneau (ou utilise **Trigger DAG** pour un test immédiat), puis vérifie les états et les logs des tâches. Le panneau **DAG runs & task logs** du dashboard lira ces mêmes runs/logs via `http://host.docker.internal:8081/api/v1`. Après avoir configuré les identifiants dans `.env`, recrée l'API du dashboard :

```powershell
docker compose up -d api web
```

## 🗂️ Structure

```
consumer/    ais_consumer.py · validate.py · load_silver.py · transform.py · gold.py · weather.py · db_config.py
contracts/   contract.yaml (contrat dynamique v1)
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
| 🟠 | Backfill | DAG en `catchup=False`, tâches non paramétrées par heure → rendre le traitement par partition (`data_interval`) pour rejouer l'historique après un changement de contrat |
| 🟠 | Airflow | Nouveau stack 2.10.5/LocalExecutor implémenté; démarrer et valider avant clôture de l'Étape 7 |
| 🟠 | Source AIS | Lire les conditions d'utilisation d'Open Waters AIS ; conserver une archive Bronze + un mode replay |
| 🟡 | Contrat | Règles de transformation encore codées dans `transform.py` ; vérifier le traitement de `Cog = 360` |
| 🟡 | Bonus | Page de contrôle du contrat, Control Center, Red Team Lab |

## 📚 Crédits

- Positions AIS : Open Waters AIS (voir le champ `attribution` conservé en Bronze).
- Météo : données Open-Meteo.com.
