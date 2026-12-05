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
| 7 | Airflow horaire + backfill | ✅ | DAG `tanger_med_pipeline` — run 4/4 success |
| 8 | Enrichissement météo (Open-Meteo) | ✅ | `weather_observations` — tâche DAG parallèle, run 5/5 success |
| 9 | Dashboard radar (Streamlit) | 🔧 | `dashboard/app.py` prêt, lancement à valider |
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

Dashboard Streamlit ──► lit Gold + météo : carte, KPI, zones, conditions
```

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

Prérequis : Docker Desktop, Python 3.12.

```bash
# 1. PostgreSQL du projet (base tanger_med, port 5433)
docker compose up -d

# 2. Dépendances
pip install websockets pyyaml psycopg2-binary

# 3. Collecte temps réel (laisser tourner, Ctrl+C pour arrêter)
python consumer/ais_consumer.py

# 4. Pipeline manuel (ou laisser Airflow le faire chaque heure)
python consumer/validate.py      # Bronze -> Silver + quarantaine
python consumer/load_silver.py   # Silver -> PostgreSQL
python consumer/transform.py     # enrichissement métier
python consumer/gold.py          # tables Gold
python consumer/weather.py       # météo Open-Meteo

# 5. Dashboard
pip install streamlit pandas pydeck
streamlit run dashboard/app.py   # http://localhost:8501
```

### Airflow (orchestration horaire)

Airflow local existant (dossier `Documents/airflow`, http://localhost:8081, `airflow/airflow`).
Branchement **sans modifier son `docker-compose.yaml`** : un fichier `docker-compose.override.yaml` placé dans ce dossier monte le projet dans les conteneurs (`/opt/airflow/project`), définit `PGHOST=host.docker.internal` et installe `psycopg2` dans le worker. Le DAG `airflow/dags/tanger_med_pipeline.py` est copié dans `Documents/airflow/dags/`. Supprimer l'override = tout annuler.

## 🗂️ Structure

```
consumer/    ais_consumer.py · validate.py · load_silver.py · transform.py · gold.py · weather.py · db_config.py
contracts/   contract.yaml (contrat dynamique v1)
airflow/     dags/tanger_med_pipeline.py
dashboard/   app.py (Streamlit)
data/        bronze/ · silver/ · quarantine/ · bronze_weather/  (local, ignoré par Git)
docs/        SECURITY.md
```

## ☁️ Hébergement (décidé : plus tard)

Local d'abord (décision du 2026-12-05). Cible Phase C : **Neon** (PostgreSQL cloud gratuit, partagé entre binômes), **Streamlit Community Cloud** (dashboard), consumer sur PC ou VPS. Migration triviale grâce à l'idempotence : changer la connexion (`.env`) puis relancer `load → transform → gold`.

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
| 🟠 | Airflow | Config hors dépôt (`Documents/airflow` + override) → versionner un `docker-compose.airflow.yml` reproductible |
| 🟠 | Source AIS | Lire les conditions d'utilisation d'Open Waters AIS ; conserver une archive Bronze + un mode replay |
| 🟡 | Contrat | Règles de transformation encore codées dans `transform.py` ; vérifier le traitement de `Cog = 360` |
| 🟡 | Bonus | Page de contrôle du contrat, Control Center, Red Team Lab |

## 📚 Crédits

- Positions AIS : Open Waters AIS (voir le champ `attribution` conservé en Bronze).
- Météo : données Open-Meteo.com.
