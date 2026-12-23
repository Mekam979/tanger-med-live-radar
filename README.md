# 🚢 Tanger Med Live Radar

Pipeline DataOps **temps réel** qui suit le trafic maritime autour du port de **Tanger Med** :
flux AIS en continu → Bronze → validation par **contrat de données dynamique** → Silver → PostgreSQL → transformations métier → **Gold**, orchestré par **Airflow** (ou par auto-sync local opt-in dans FastAPI), enrichi par la **météo marine** (Open-Meteo), et servi par un **dashboard React + FastAPI** avec un **système complet de comptes, sessions et rôles**.

**Module :** Ingénierie des Pipelines et DataOps — Pr. Jamal El Abdelkhalki — EST Tétouan (IDBI-S5)
**Équipe :** Ayman El Khaldi · Mekam979 · binôme cybersécurité (Red/Blue — étape 10)

---

## 📊 Avancement (mis à jour le 2026-12-19)

| # | Étape | Statut | Preuve |
|---|-------|--------|--------|
| 0 | Repo GitHub + structure | ✅ | `github.com/Mekam979/tanger-med-live-radar` |
| 1 | Source AIS réelle continue (WebSocket) | ✅ | Open Waters AIS (`wss://ais.openwaters.io/v1/stream`) |
| 2 | Contrat de données dynamique v3 | ✅ | `contracts/contract.yaml` (construit depuis les données réelles) |
| 3 | Validation Bronze → Silver + quarantaine | ✅ | Quarantaine JSONL avec motifs (ex. `duplicate_id`), jamais de crash |
| 4 | PostgreSQL (Silver) | ✅ | `silver_positions` (idempotent via `event_id` PK) |
| 5 | Transformations métier | ✅ | `silver_enriched` (`AU_PORT`, `MOUILLAGE`, `APPROCHE`, `TRANSIT`) |
| 6 | Couche Gold | ✅ | 3 tables : `gold_zone_summary`, `gold_latest_position`, `gold_hourly_traffic` |
| 7 | Airflow horaire + backfill | 🔧 | Compose séparé Airflow 2.10.5 + `LocalExecutor` (auto-sync local dispo hors Docker) |
| 8 | Enrichissement météo (Open-Meteo) | ✅ | `weather_observations` (temp., vent/rafales/direction, vagues/période/direction) |
| 9 | Dashboard radar (React + FastAPI) | ✅ | UI `shadcn-admin` FR/EN/ES, cartes verrouillée/plein écran, Navires, Analytique (8 graphiques), Pipeline Studio |
| 10 | Comptes, sessions & préparation pentest | ✅ | Login/Register/Reset, sessions DB, audit log, RBAC admin/viewer, backend Google Sign-In |

## 🗺️ Architecture réelle

```
Open Waters AIS (WebSocket, anonyme) ──► consumer/ais_consumer.py
                                              │  (reconnexion auto)
                                              ▼
                              Bronze : data/bronze/date=…/hour=…/events.jsonl
                                              │
Airflow (DAG horaire)          validate ──► record_metrics ──► load ──► transform ──► gold
ou auto-sync FastAPI (local):      │              │            │           │
   contracts/contract.yaml ────────┘              ▼            ▼           ▼
   (règles, jamais de code)       PostgreSQL : silver_positions → silver_enriched → gold_*
                                   │
                                   └─✗─► data/quarantine/…/quarantine.jsonl (motifs, jamais de crash)

Open-Meteo (Forecast + Marine, sans clé) ──► consumer/weather.py ──► weather_observations
        (tâche DAG indépendante, en parallèle de la chaîne AIS)

Dashboard React (Vite / Nginx) ──► FastAPI ──► PostgreSQL :
   • Données radar & météo (gold_*, weather_observations, pipeline_run_metrics)
   • Authentification & comptes (users, user_sessions, password_reset_tokens, auth_audit_log)
```

En développement local sans Docker, FastAPI peut activer un worker d'arrière-plan opt-in (`AUTO_PIPELINE_SECONDS`) qui maintient `ais_consumer.py` actif, exécute périodiquement la chaîne `validate → record_metrics → load_silver → transform → gold` pour l'heure UTC courante, et rafraîchit `weather.py` toutes les 15 minutes (`AUTO_WEATHER_SECONDS=900`). Par défaut (`0`), il reste désactivé afin de ne pas interférer avec Docker, Airflow ni les tests.

---

## ✨ Fonctionnalités du Dashboard

L'interface a été refaite dans un style **`shadcn-admin`** épuré (mode **sombre / clair**, logo officiel **Tanger Med Port Authority** avec variante transparente pour le mode sombre, bannières plein écran distinctes pour chaque page, favicon dédié).

- **Multilingue `FR` / `EN` / `ES`** : sélecteur de langue et bouton de thème dans le pied de la sidebar (persistés dans `localStorage`).
- **Page d'authentification (split-screen)** :
  - **Connexion**, **Inscription** (`role='viewer'` par défaut) et **Mot de passe oublié / Réinitialisation** via jeton temporaire (15 min).
  - Panneau visuel plein écran Tanger Med à droite.
- **Vue d'ensemble** (`overview`) :
  - 4 cartes KPI : navires suivis, vitesse moyenne, dernière position AIS, conditions marines colorées (`CALMES` vert, `AGITEES` / `MOYEN` orange, `DIFFICILES` rouge).
  - **Radar des navires** : carte Leaflet **verrouillée** dans le dashboard (ne bouge pas au scroll/drag) ; un clic ouvre la **carte interactive plein écran** (`?view=radar`) dans un nouvel onglet avec zoom, pan, filtres par zone et popups.
  - **Répartition par zone** et **Conditions marines** (température, vent/rafales, direction du vent en boussole `° N/NE/E…`, hauteur, direction et période des vagues).
  - **Trafic horaire** et aperçu **Top 10 des derniers navires**.
- **Navires** (`vessels`) :
  - Répertoire complet avec recherche par **MMSI**, filtres par zone avec compteurs, tri (plus récent, vitesse décroissante, plus proche du port) et coordonnées (`lat, lon`).
- **Analytique** (`analytics`) :
  - 4 KPIs de synthèse : vitesse maximale (+ MMSI), distance moyenne au port (+ plus proche), part en transit, alertes météo (`AGITEES` / `DIFFICILES`).
  - 8 graphiques Recharts (palette de couleurs d'origine conservée) :
    1. **Vitesse des navires** (histogramme par tranche km/h)
    2. **Distance au port** (histogramme par tranche km)
    3. **Vitesse vs distance** (nuage de points coloré par zone opérationnelle)
    4. **Vitesse moyenne par zone**
    5. **Météo et trafic** (vagues, rafales et nombre de navires)
    6. **Vent et température** (historique vent, rafales, température)
    7. **Vagues et période** (hauteur en barres + période en courbe)
    8. **Qualité du pipeline** (scores par partition + raisons de quarantaine)
- **Pipeline** (`pipeline`) :
  - **Studio du pipeline** : ajout, paramétrage et suppression d'étapes optionnelles, sauvegarde versionnée et rollback (`pipeline-config/pipeline_spec.yaml`).
  - Exécution manuelle par partition UTC : **Run backfill** et **Test idempotence**.
  - Monitoring qualité (`pipeline_run_metrics`), anomalies, alertes de zone, raisons de quarantaine et **logs Airflow**.
- **Compte & Sécurité** (`account`) :
  - **Profil** : mise à jour du nom complet et de l'e-mail.
  - **Changement de mot de passe** : vérifie l'ancien mot de passe, met à jour le hash `scrypt` et révoque automatiquement les autres sessions actives.
  - **Sessions actives** : liste des appareils connectés (`User-Agent`, dernière activité, expiration, badge `Actuelle`), révocation unitaire ou déconnexion de tous les appareils.
  - **Gestion des utilisateurs (admin uniquement)** : modification du rôle (`admin` / `viewer`) et activation/désactivation (avec protection contre l'auto-verrouillage).
  - **Journal d'audit** : événements de connexion, inscription, changement de mot de passe, révocation et actions admin (vue personnelle pour `viewer`, vue globale pour `admin`).

---

## 🔐 Système de comptes & API

### Tables PostgreSQL utilisées
- `users` (`id`, `username`, `full_name`, `email`, `google_sub`, `role`, `password_hash`, `is_active`, `created_at`, `last_login_at`)
- `user_sessions` (`token_hash`, `user_id`, `created_at`, `expires_at`, `last_seen_at`, `user_agent`)
- `auth_audit_log` (`id`, `event_time`, `username`, `event_type`, `client_ip`, `detail`)
- `password_reset_tokens` (`token_hash`, `user_id`, `created_at`, `expires_at`, `used_at`)

Les tables `users`, `user_sessions`, `auth_audit_log` et `password_reset_tokens` (ainsi que les colonnes `users.email`, `users.google_sub` et l'index unique partiel `users_google_sub_idx`) sont créées automatiquement de manière idempotente par `_ensure_auth_schema()` dans `dashboard/api.py`.

### Principaux endpoints FastAPI
| Domaine | Endpoints |
|---|---|
| Auth | `POST /api/auth/login` · `POST /api/auth/register` · `GET /api/auth/me` · `POST /api/auth/logout` · `POST /api/auth/logout-all` |
| Google Sign-In | `GET /api/auth/config` · `POST /api/auth/google` (backend prêt, activé via `GOOGLE_CLIENT_ID`) |
| Compte & sessions | `PATCH /api/auth/profile` · `POST /api/auth/change-password` · `GET /api/auth/sessions` · `DELETE /api/auth/sessions/{session_id}` |
| Reset mot de passe | `POST /api/auth/forgot-password` · `POST /api/auth/reset-password` |
| Audit & Admin (RBAC) | `GET /api/auth/audit-log` · `GET /api/admin/users` · `PATCH /api/admin/users/{target_user_id}` |
| Dashboard | `GET /api/health` · `GET /api/dashboard` (inclut `wind_dir_deg` & `wave_dir_deg`) |
| Pipeline & monitoring | `GET/PUT /api/pipeline/spec` · `POST /api/pipeline/rollback` · `GET /api/pipeline/catalog` · `GET /api/pipeline/history` · `GET /api/pipeline/metrics` · `GET /api/pipeline/quarantine-reasons` · `GET /api/pipeline/anomalies` · `GET /api/pipeline/alerts` · `POST /api/pipeline/backfill` · `POST /api/pipeline/idempotence` · `GET /api/pipeline/jobs/{job_id}` |
| Airflow | `GET /api/airflow/runs` · `GET /api/airflow/runs/{dag_run_id}/tasks` · `GET /api/airflow/runs/{dag_run_id}/tasks/{task_id}/logs` |

> **Sécurité & contrôle d'accès (F-W1) :** Mots de passe hachés avec **`scrypt`** (`n=16384, r=8, p=1`), jetons de session et de réinitialisation stockés uniquement sous forme de hash **SHA-256**, cookie `radar_session` (`HttpOnly`, `SameSite=Lax`). Le jeton de réinitialisation n'est jamais écrit dans les logs. Aucun envoi SMTP n'est implémenté : en mode local uniquement (`PGHOST` = `localhost` ou `127.0.0.1`), `/api/auth/forgot-password` renvoie `dev_reset_token` pour les tests (limite locale, pas une fonctionnalité de production).
>
> **Politique d'accès API (fail-closed via `Depends`) :**
> - **Publiques** : `GET /api/health`, `POST /api/auth/login`, `POST /api/auth/register`, `GET /api/auth/config`, `POST /api/auth/google`, `POST /api/auth/forgot-password`, `POST /api/auth/reset-password`, `POST /api/auth/logout`.
> - **Authentifiées (`viewer` ou `admin`, sinon `401`)** : `GET /api/dashboard`, toutes les lectures `/api/pipeline/*` (`catalog`, `spec`, `history`, `anomalies`, `alerts`, `metrics`, `quarantine-reasons`, `jobs/{job_id}`), toutes les lectures `/api/airflow/*` et les endpoints de compte (`/api/auth/me`, `profile`, `change-password`, `sessions`, `logout-all`, `audit-log`).
> - **Admin uniquement (`401` sans session, `403` si `viewer`)** : `PUT /api/pipeline/spec`, `POST /api/pipeline/rollback`, `POST /api/pipeline/backfill`, `POST /api/pipeline/idempotence`, `GET /api/admin/users`, `PATCH /api/admin/users/{target_user_id}`.
> - **Traçabilité** : le champ `actor` enregistré dans l'historique du pipeline est dérivé exclusivement de la session authentifiée (`username`), jamais du corps de la requête.
>
> **Création du premier compte admin :** aucun identifiant n'est codé en dur et toute inscription crée un compte `viewer`. Pour promouvoir le premier admin en local : crée d'abord ton compte depuis la page d'inscription (ou `POST /api/auth/register`), puis exécute :
> ```powershell
> docker compose exec warehouse psql -U radar -d tanger_med -c "UPDATE users SET role = 'admin' WHERE username = 'VOTRE_COMPTE';"
> ```

---

## 🧩 Choix de conception (défendables en soutenance)

- **Source** : AISStream ferme le 31/12/2026 et ne crée plus de clés → remplacé par **Open Waters AIS** (anonyme, sans clé), vérifié en direct (WebSocket + REST).
- **Contrat dynamique v3** : les règles de validation, les champs autorisés et les paramètres numériques de transformation vivent dans `contract.yaml`. Un nouveau champ avec `silver_name` est validé sans ajouter de branche dédiée et conservé dans `contract_fields`; les événements Silver portent aussi `contract_version` et `ingestion_source`.
- **Sentinelles AIS** gérées par le contrat : `TrueHeading = 511` et `Timestamp = 60` signifient « non disponible » → `NULL` en Silver, pas un rejet. `Cog=360` est accepté et conservé tel quel.
- **Idempotence SQL** : `event_id` clé primaire + `ON CONFLICT DO UPDATE` limité aux métadonnées du contrat; le second chargement PostgreSQL doit annoncer `0` nouvelle ligne.
- **Backfill par partition** : chaque run Airflow traite l'heure UTC de `data_interval_start`; une plage historique se rejoue explicitement avec `airflow dags backfill`.
- **Configuration par environnement** : `consumer/db_config.py` charge optionnellement `.env` (`override=False`) via `python-dotenv` et lit `PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD` — le même code tourne en local (`localhost:5432` ou `5433`) et dans Airflow (`host.docker.internal`).
- **Classification métier** (`transform.py`) : facteur de conversion, rayon terrestre et seuils/statuts de zone sont lus depuis le contrat; la formule Haversine (clamped sur `[0, 1]`) et l'ordre de priorité restent dans le code.
- **Météo métier** : conditions évaluées `CALMES / AGITEES / DIFFICILES` (rafales et hauteur de vagues) — le lien météo ↔ opérations portuaires. Retry/backoff anti-429 intégré (sans attente après la dernière tentative).

---

## ▶️ Lancer en local

Prérequis : **Python 3.11+ / 3.14**, **Node.js 22+**, et **PostgreSQL 16** (local déjà installé **ou** via Docker Desktop).

### 1. Environnement Python & tests unitaires

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r dashboard/requirements.txt -r requirements-test.txt websockets requests python-dotenv
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check consumer dashboard tests airflow/dags
```

`requirements-test.txt` utilise `psycopg2-binary>=2.9,<3` pour rester compatible avec Python 3.14 sous Windows.

### 2. Configurer `.env`

Copie `.env.example` vers `.env` et ajuste les variables locales :

```env
PGHOST=localhost
PGPORT=5432          # 5432 pour PostgreSQL local, 5433 pour Docker warehouse
PGDATABASE=tanger_med
PGUSER=radar
PGPASSWORD=radar

# Optionnel : collecte et mise à jour automatique en local (0 = désactivé)
AUTO_PIPELINE_SECONDS=60
AUTO_WEATHER_SECONDS=900

# Optionnel : activer Google Sign-In
GOOGLE_CLIENT_ID=
```

### 3. Lancer l'API FastAPI et le Frontend React

```powershell
# Terminal 1 : API FastAPI (depuis la racine du projet)
.\.venv\Scripts\python.exe -m uvicorn dashboard.api:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 : Frontend React + Vite
cd dashboard\frontend
npm install
npm run dev -- --port 5173
```

- **Dashboard** : `http://127.0.0.1:5173/` (proxy `/api` → `http://127.0.0.1:8000`)
- **Documentation API (Swagger)** : `http://127.0.0.1:8000/docs`
- **Build de production frontend** : `cd dashboard\frontend && npm run build`

### Option Docker (base, collecte AIS, API et dashboard)

```bash
docker compose up --build -d
# Dashboard : http://localhost:8501
# Documentation API : http://localhost:8000/docs
```

Cette commande démarre par défaut 4 services :
- `warehouse` : PostgreSQL 16 (données persistées dans le volume `pgdata`).
- `ais-consumer` : collecte AIS temps réel (Open Waters WebSocket) vers `./data/bronze/` (`restart: unless-stopped`), le même dossier que celui lu par l'API et le pipeline.
- `api` : API FastAPI (`http://localhost:8000`).
- `web` : dashboard React servi par Nginx (`http://localhost:8501`).

Le traitement batch (`validate → record_metrics → load_silver → transform → gold`) et la collecte météo (`weather.py`) ne sont pas planifiés par ce `docker-compose.yml` : ils se lancent via le Compose Airflow séparé, manuellement ou depuis le bouton *Run backfill* du Pipeline Studio.

Pour arrêter sans supprimer les données ni les volumes :

```powershell
# Stack du dashboard, de l'API, du consumer AIS et de PostgreSQL
docker compose stop

# Stack Airflow séparée (si elle a été démarrée)
docker compose --env-file .env -f airflow/docker-compose.yml stop
```

Ne rajoute pas `-v` à une commande `down` : cela supprimerait les volumes de données.

### Collecte et pipeline manuel (sans auto-sync)

```powershell
# Collecte temps réel (laisser tourner, Ctrl+C pour arrêter)
.\.venv\Scripts\python.exe consumer/ais_consumer.py

# Pipeline complet (toutes les partitions)
.\.venv\Scripts\python.exe consumer/validate.py      # Bronze -> Silver + quarantaine
.\.venv\Scripts\python.exe consumer/load_silver.py   # Silver -> PostgreSQL
.\.venv\Scripts\python.exe consumer/transform.py     # enrichissement métier
.\.venv\Scripts\python.exe consumer/gold.py          # tables Gold
.\.venv\Scripts\python.exe consumer/weather.py       # météo Open-Meteo

# Traiter une seule partition UTC
.\.venv\Scripts\python.exe consumer/validate.py --date 2026-12-18 --hour 16
.\.venv\Scripts\python.exe consumer/load_silver.py --date 2026-12-18 --hour 16
.\.venv\Scripts\python.exe consumer/transform.py --date 2026-12-18 --hour 16
.\.venv\Scripts\python.exe consumer/gold.py --date 2026-12-18 --hour 16
```

`transform.py` limite les lignes aux `event_id` présents dans le fichier Silver de cette partition; `gold.py` accepte les mêmes options mais reconstruit volontairement les agrégats sur toute la table `silver_enriched`.

### Monitoring qualité du pipeline

Après la validation de chaque partition, le DAG Airflow, `reprocess.py`, l'auto-sync local et le backfill du dashboard appellent `consumer/record_metrics.py`. Les comptages (`rows_read`, `valid_rows`, `quarantined_rows`, `quality_score`) sont historisés dans `pipeline_run_metrics` et exposés par `GET /api/pipeline/metrics?limit=20`.

### Contrat v3 et reprocess

Le contrat v3 conserve `flag` et `ingestion_source` (`live`, `replay`, `simulated`). Les paramètres numériques de vitesse, rayon Haversine et classification `zone_status` sont configurables dans `contracts/contract.yaml`.

Pour rejouer une plage de partitions Bronze existantes :

```powershell
.\.venv\Scripts\python.exe consumer/reprocess.py --start-date 2026-12-06 --start-hour 16 --end-date 2026-12-06 --end-hour 16
```

Le script ignore les heures sans fichier Bronze, exécute `validate → record_metrics → load_silver → transform` pour chaque partition trouvée, affiche la progression `n/N`, puis rafraîchit Gold une seule fois.

### Source abstraite, replay et archive Bronze

`consumer/ais_consumer.py` consomme l'abstraction `EventSource` (`OpenWatersSource` pour le live, `JSONLReplaySource` pour le replay) :

```powershell
.\.venv\Scripts\python.exe consumer/ais_consumer.py --replay data/sample_ais.jsonl --speed 10
```

Exporter Bronze en archive compressée hors du dépôt :

```powershell
.\.venv\Scripts\python.exe consumer/export_bronze.py --output "$HOME\bronze-archive.tar.gz"
```

### Airflow reproductible

Le stack Airflow du dépôt est indépendant du stack projet : Airflow **2.10.5** épinglé, **LocalExecutor**, PostgreSQL interne dédié aux métadonnées. Le scheduler accède au PostgreSQL projet via `PGHOST=host.docker.internal` et `PGPORT`.

```powershell
# Générer les secrets à placer dans .env
python -c "import base64,secrets; print('AIRFLOW_METADATA_PASSWORD=' + secrets.token_hex(24)); print('AIRFLOW_ADMIN_PASSWORD=' + secrets.token_urlsafe(24)); print('AIRFLOW_FERNET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print('AIRFLOW_WEBSERVER_SECRET_KEY=' + secrets.token_urlsafe(32))"

# Vérifier puis démarrer Airflow (http://localhost:8081)
docker compose --env-file .env -f airflow/docker-compose.yml config --quiet
docker compose --env-file .env -f airflow/docker-compose.yml up --build -d

# Backfill manuel d'une plage courte
docker compose --env-file .env -f airflow/docker-compose.yml exec airflow-scheduler airflow dags backfill tanger_med_pipeline --start-date "2026-12-05T19:00:00+00:00" --end-date "2026-12-05T20:00:00+00:00"
```

---

## 🛠️ Fiabilité & corrections techniques récentes

- **Fermeture systématique des connexions PostgreSQL** (`try ... finally: conn.close()`) dans `load_silver.py`, `transform.py`, `gold.py` et `weather.py`.
- **Imports dual script/package** propres pour `db_config` (`python consumer/<script>.py` et `python -m consumer.<script>`).
- **Cas limites corrigés** :
  - `transform.py` : clamping de `a` dans `[0.0, 1.0]` avant `math.asin(math.sqrt(...))` et retour immédiat si `event_ids == []`.
  - `weather.py` : pas de `sleep` après le dernier retry échoué et arrêt propre si `current.time` est absent.
  - `validate.py` : `seen_ids` ignore `event_id is None` pour éviter les faux positifs `duplicate_id`.
- **Compatibilité Windows & API** : `encoding="utf-8", errors="replace"` sur les appels `subprocess.run`, limite mémoire de 50 jobs dans `_pipeline_jobs`, nettoyage des imports redondants, et correction du polling `PipelineStudio` pour ne pas écraser les modifications non sauvegardées.

---

## 🗂️ Structure

```
consumer/            ais_consumer.py · sources.py · export_bronze.py · validate.py · record_metrics.py · load_silver.py · transform.py · gold.py · reprocess.py · weather.py · db_config.py · partition.py · pipeline_catalog.py · pipeline_spec_store.py · detect_teleportation.py · zone_alerts.py
contracts/           contract.yaml (contrat dynamique v3)
pipeline-config/     pipeline_spec.yaml (configuration dynamique du DAG)
airflow/             docker-compose.yml · Dockerfile · requirements.txt · dags/tanger_med_pipeline.py
dashboard/
  api.py             FastAPI (dashboard, pipeline, Airflow, auth, sessions, audit, admin)
  frontend/
    public/          tanger-med-header.jpg · banner-vessels.jpg · banner-analytics.jpg · banner-pipeline.jpg · tanger-med-logo.png · tanger-med-logo-dark.png
    src/             App.tsx · labels.ts (FR/EN/ES) · styles.css · types.ts
tests/               91 tests unitaires pytest
data/                bronze/ · silver/ · quarantine/ · bronze_weather/ (local, ignoré par Git) · sample_ais.jsonl
docs/                DEMO.md
```

---

## ☁️ Hébergement (prévu)

Local d'abord. Cible cloud : **Neon** (PostgreSQL cloud gratuit, partagé entre binômes), hébergement statique pour React et API FastAPI, consumer sur PC ou VPS. Migration triviale grâce à l'idempotence : changer `.env` puis relancer `load → transform → gold`.

## ⚠️ Limites connues

- Open Waters anonyme : limites de connexions/débit de l'offre gratuite ; données AIS = bateaux émettant avec AIS actif, couverture terrestre uniquement.
- Réinitialisation de mot de passe : aucun envoi SMTP n'est implémenté. Le jeton brut n'est jamais journalisé (seul son hash SHA-256 est stocké en base). Le champ `dev_reset_token` n'est renvoyé qu'en mode local (`PGHOST` = `localhost` ou `127.0.0.1`) pour faciliter les tests et ne constitue pas un mécanisme de production.
- Google Sign-In : backend prêt (`POST /api/auth/google`), nécessite un `GOOGLE_CLIENT_ID` configuré dans `.env` et le chargement du bouton Google côté frontend pour l'utilisation finale.
- La zone surveillée (`bbox 35.7,-6.2 → 36.0,-5.3`) couvre Tanger Med, son mouillage et une partie du trafic du Détroit (d'où la classe `TRANSIT`).

## 🤝 Workflow Git (équipe)

- `main` est protégé par convention : **jamais de push direct**, uniquement via Pull Request.
- Une branche par sujet : `feat/…`, `fix/…`, `refactor/…`, `sec/…` (cybersécurité), `docs/…`.
- Commits : `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `sec:`.
- Avant de travailler : `git pull --rebase origin main`.
- Jamais de secret dans Git : `.env` est ignoré, seul `.env.example` (valeurs fictives) est versionné.

## 📚 Crédits

- Positions AIS : Open Waters AIS (voir le champ `attribution` conservé en Bronze).
- Météo : données Open-Meteo.com.
