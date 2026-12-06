# Guide de démarrage — Tanger Med Live Radar

Guide pour un poste Windows avec Docker Desktop. Les commandes sont à lancer dans PowerShell depuis la racine du dépôt, sauf indication contraire.

> **Important :** ce guide ne contient aucun secret. Le fichier `.env` reste local : ne le commitez pas, ne le partagez pas et n'en envoyez jamais de capture.

## 1. Résumé et flux

- Le projet collecte des positions AIS autour de Tanger Med, en direct ou depuis un fichier JSONL.
- Les événements bruts sont conservés en Bronze et validés avec le contrat YAML dynamique.
- Les événements acceptés vont en Silver/PostgreSQL; les événements rejetés sont isolés en quarantaine avec leur motif.
- Les données Silver sont enrichies, agrégées en Gold et présentées dans le dashboard React.
- Airflow orchestre les tâches horaires; une tâche météo indépendante interroge Open-Meteo.

```text
Open Waters AIS ─┐
                 ├─> Bronze ─> validation/contrat ─┬─> Silver ─> PostgreSQL
Replay JSONL ────┘                                 └─> Quarantaine
                                                        │
                          Airflow (orchestration) ─────┤
                                                        v
                                               Enrichissement -> Gold
                                                        │
                                              Dashboard React/API

Open-Meteo ─────────────────────────────────────> météo -> PostgreSQL
```

Le consumer AIS est un programme séparé : il n'est pas lancé automatiquement par Airflow ou par le Compose du dashboard.

## 2. Prérequis et ports

- **Docker Desktop** démarré, avec `docker compose` disponible. Le README recommande au moins 4 Go de RAM pour Docker et conseille 8 Go si tous les services tournent simultanément.
- **Git** installé.
- **Python 3.10.9** pour correspondre à la version testée dans la CI.
- **Node.js 24.14.1** et npm pour le développement local du frontend; c'est la version épinglée dans la CI. Le build Docker du frontend utilise Node 22.
- Une connexion Internet est nécessaire pour Open Waters AIS, Open-Meteo et la première construction des images.

Ports publiés sur l'hôte par les fichiers Compose :

| Port hôte | Service | Configuration |
|---|---|---|
| `5433` | PostgreSQL du projet | Valeur par défaut; configurable par `PGPORT`. |
| `8000` | API FastAPI | Fixe dans le Compose du projet. |
| `8501` | Dashboard web | Fixe dans le Compose du projet. |
| `8081` | Interface Airflow | Valeur par défaut; configurable par `AIRFLOW_WEB_PORT`. |

Les ports internes `5432` (PostgreSQL) et `8080` (Airflow webserver) ne sont pas publiés directement sur l'hôte. En développement Vite, le README utilise aussi `5173`; ce port n'est pas publié par les fichiers Compose.

Vérifications locales :

```powershell
git --version
python --version
node --version
npm --version
docker compose version
```

## 3. Configuration

À la racine du dépôt, créer `.env` seulement s'il n'existe pas déjà. Ne pas écraser un `.env` existant : fusionner les variables manquantes manuellement.

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
} else {
    Write-Host ".env existe déjà : ne pas l'écraser; vérifier les variables manquantes sans afficher son contenu."
}
```

Toutes les variables de `.env.example` :

| Variable | Rôle | Valeur à mettre | Secret ? |
|---|---|---|---|
| `AISSTREAM_API_KEY` | Ancienne configuration AISStream; non lue par le code actuel. | Laisser vide. | Oui, si une clé y était placée. |
| `TEST_MINUTES` | Ancien paramètre de test; non lu par le code actuel. | Ne pas s'en servir; la valeur du modèle n'a pas d'effet. | Non |
| `AIS_MAX_ATTEMPTS` | Ancien paramètre de collecte; non lu par le code actuel. | Ne pas s'en servir; la valeur du modèle n'a pas d'effet. | Non |
| `AIRFLOW_API_URL` | Adresse de l'API Airflow vue depuis le conteneur API du dashboard. | Garder l'adresse fournie par le modèle, sauf changement de port ou d'hôte. | Non |
| `AIRFLOW_DAG_ID` | Identifiant du DAG utilisé par l'intégration du dashboard. | Garder l'identifiant du DAG présent dans le dépôt. | Non |
| `AIRFLOW_ADMIN_USERNAME` | Nom du compte admin Airflow et identifiant Basic Auth du dashboard. | Choisir un identifiant local. | Non |
| `AIRFLOW_ADMIN_PASSWORD` | Mot de passe du compte Airflow et du dashboard. | Générer un mot de passe unique. | Oui |
| `AIRFLOW_ADMIN_FIRSTNAME` | Prénom d'affichage du compte admin. | Nom fictif ou valeur locale. | Non |
| `AIRFLOW_ADMIN_LASTNAME` | Nom d'affichage du compte admin. | Nom fictif ou valeur locale. | Non |
| `AIRFLOW_ADMIN_EMAIL` | Adresse associée au compte admin Airflow. | Garder une adresse de test fictive ou en choisir une locale; ne pas publier d'adresse personnelle. | Non |
| `AIRFLOW_METADATA_PASSWORD` | Mot de passe du PostgreSQL interne aux métadonnées Airflow. | Générer un mot de passe distinct. | Oui |
| `AIRFLOW_FERNET_KEY` | Chiffrement des connexions et variables Airflow. | Générer une clé Fernet. | Oui |
| `AIRFLOW_WEBSERVER_SECRET_KEY` | Clé secrète de session du webserver Airflow. | Générer une valeur aléatoire distincte. | Oui |
| `AIRFLOW_WEB_PORT` | Port hôte de l'interface Airflow. | Garder le port du modèle ou choisir un port libre. | Non |
| `AIRFLOW_UID` | UID utilisé par les conteneurs Airflow pour les fichiers. | Garder la valeur du modèle sous Windows, sauf besoin particulier. | Non |
| `PGPORT` | Port hôte du PostgreSQL du projet; également transmis à Airflow. | Garder le port par défaut ou choisir un port libre et utiliser le même partout. | Non |

Le code AIS actuel se connecte au WebSocket Open Waters sans clé. Le code météo appelle les API Forecast et Marine d'Open-Meteo sans clé. Aucune clé API n'est nécessaire pour ces deux sources dans l'état actuel du dépôt.

Docker Compose charge `.env`, mais les scripts Python lancés directement depuis PowerShell ne le lisent pas automatiquement. Ils utilisent les valeurs par défaut de `consumer/db_config.py`; si le port est personnalisé, définir aussi `PGPORT` dans le terminal qui lance les scripts, par exemple `$env:PGPORT = "5434"` si ce port a été choisi. Ne jamais afficher ni partager `PGPASSWORD`.

Les secrets requis par Airflow peuvent être générés avec la bibliothèque standard de Python; aucune dépendance Python externe n'est requise pour cette commande. La première commande vérifie que les modules standard existent, la seconde génère les valeurs à copier **localement** dans `.env` :

```powershell
python -c "import base64, secrets; print('Bibliothèque standard disponible')"
python -c "import base64,secrets; print('AIRFLOW_METADATA_PASSWORD=' + secrets.token_hex(24)); print('AIRFLOW_ADMIN_PASSWORD=' + secrets.token_urlsafe(24)); print('AIRFLOW_FERNET_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()); print('AIRFLOW_WEBSERVER_SECRET_KEY=' + secrets.token_urlsafe(32))"
```

Ne collez jamais la sortie de génération dans une conversation, un ticket ou une capture d'écran. Les valeurs sont générées à chaque exécution; conservez-les uniquement dans votre `.env` local.

## 4. Lancement pas à pas

Depuis la racine du dépôt, vérifier puis lancer PostgreSQL, l'API et le dashboard :

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env up --build -d
docker compose --env-file .env ps
```

- Dashboard : `http://localhost:8501`
- Documentation FastAPI : `http://localhost:8000/docs`
- Santé de l'API : `http://localhost:8000/api/health`

Sur une première installation, la base PostgreSQL est vide. Certaines cartes du dashboard resteront donc vides ou indisponibles jusqu'à la création des tables et des premières données (voir la section suivante).

Ensuite, vérifier et démarrer le stack Airflow indépendant :

```powershell
docker compose --env-file .env -f airflow\docker-compose.yml config --quiet
docker compose --env-file .env -f airflow\docker-compose.yml up --build -d
docker compose --env-file .env -f airflow\docker-compose.yml ps
```

- Interface Airflow : `http://localhost:8081` (ou le port défini par `AIRFLOW_WEB_PORT`).
- Connexion : utiliser les valeurs locales de `AIRFLOW_ADMIN_USERNAME` et `AIRFLOW_ADMIN_PASSWORD`, sans les inscrire dans un document partagé.
- Le DAG attendu est `tanger_med_pipeline`.

Le PostgreSQL des métadonnées Airflow est distinct du PostgreSQL du projet. Pour arrêter sans supprimer les volumes :

```powershell
docker compose --env-file .env stop
docker compose --env-file .env -f airflow\docker-compose.yml stop
```

Ne lancez pas `docker compose down -v` sans comprendre et accepter la suppression des volumes de données.

## 5. Premières données et lancement du pipeline

Le dépôt contient `data/sample_ais.jsonl` comme fixture de replay. Le replay ajoute des événements à Bronze et les partitionne selon l'heure UTC de réception, pas selon l'heure de l'événement inscrite dans le fichier. Le fichier exemple contient une ligne; relancer le replay ajoute de nouveau cet événement à Bronze.

Créer un environnement Python local et installer les dépendances nécessaires :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-test.txt
python -m pip install websockets
```

Replay rapide du fichier exemple, avec provenance `simulated` :

```powershell
python consumer\ais_consumer.py --replay data\sample_ais.jsonl --speed 0 --source simulated
```

La collecte live est continue et nécessite Internet; arrêter avec `Ctrl+C` :

```powershell
python consumer\ais_consumer.py
```

Pour traiter la partition UTC créée par un replay ou la collecte, récupérer immédiatement sa date et son heure UTC dans PowerShell :

```powershell
$utcNow = [DateTime]::UtcNow
$partitionDate = $utcNow.ToString("yyyy-MM-dd")
$partitionHour = $utcNow.ToString("HH")
```

Puis lancer les étapes dans l'ordre. PostgreSQL doit être démarré :

```powershell
python consumer\validate.py --date $partitionDate --hour $partitionHour
python consumer\record_metrics.py --date $partitionDate --hour $partitionHour
python consumer\load_silver.py --date $partitionDate --hour $partitionHour
python consumer\transform.py --date $partitionDate --hour $partitionHour
python consumer\gold.py --date $partitionDate --hour $partitionHour
```

`weather.py` est une tâche séparée qui contacte Open-Meteo et écrit dans PostgreSQL; elle nécessite Internet :

```powershell
python consumer\weather.py
```

Pour lancer la chaîne dans Airflow, ouvrir l'interface, choisir `tanger_med_pipeline`, puis utiliser **Trigger DAG**. Le DAG horaire traite la partition de `data_interval_start` en UTC. Vérifier que cette date/heure correspond à la partition Bronze disponible; le DAG ne collecte pas lui-même les événements AIS. Dans Airflow, la tâche météo est indépendante et s'exécute en parallèle de la chaîne AIS.

La page **Pipeline** du dashboard propose aussi des contrôles manuels par partition. Ils écrivent en Silver/PostgreSQL et le backfill reconstruit les tables Gold : ne les tester qu'avec une partition connue, idéalement dans une base de test isolée.

## 6. Vérifications

- **Dashboard** : après le pipeline, vérifier les KPI, la carte des dernières positions, les zones et le trafic horaire. La météo apparaît après l'exécution réussie de `weather.py`.
- **Page Pipeline** : vérifier les étapes, l'aperçu des sorties, les métriques qualité et, si Airflow est joignable, les runs/logs. Les métriques apparaissent après une validation ayant appelé `record_metrics.py`.
- **Airflow** : dans le DAG, vérifier la chaîne `validate → record_metrics → load → transform → gold`. Les tâches en succès apparaissent vertes. `fetch_weather` est indépendante; une indisponibilité réseau peut la faire échouer sans arrêter la chaîne AIS.
- **PostgreSQL** : les scripts créent `silver_positions`, `silver_enriched`, `gold_zone_summary`, `gold_latest_position` et `gold_hourly_traffic`. `pipeline_run_metrics` est créée par l'enregistrement de métriques; `weather_observations` par le script météo.

Lister les tables du PostgreSQL du projet sans inscrire les identifiants dans la commande :

```powershell
docker compose exec warehouse sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "\dt"'
```

Lancer les tests unitaires et le lint depuis la racine, dans l'environnement Python activé :

```powershell
python -m pytest -q
ruff check consumer dashboard\api.py airflow\dags tests
```

La CI exécute aussi `npm ci` puis `npm run build` dans `dashboard/frontend`, et valide les deux fichiers Compose avec `--env-file .env.example`.

## 7. Dépannage

| Symptôme | Cause probable | Correction |
|---|---|---|
| Erreur Docker `npipe` ou daemon inaccessible | Docker Desktop est arrêté, démarre encore ou le moteur Linux n'est pas prêt. | Ouvrir Docker Desktop, attendre que le moteur soit prêt, puis vérifier `docker info` et réessayer. |
| `port is already allocated` / port déjà utilisé | Un autre processus écoute sur `5433`, `8000`, `8501` ou `8081`. | Vérifier le port concerné; libérer ce port ou modifier `PGPORT` / `AIRFLOW_WEB_PORT` lorsque configurable. Pour `8000` et `8501`, le mapping Compose actuel est fixe. |
| `empty compose file` ou aucun service trouvé | Commande lancée depuis le mauvais dossier, mauvais chemin `-f`, ou mauvais checkout. | Revenir à la racine du dépôt; vérifier `Test-Path docker-compose.yml` et `Test-Path airflow\docker-compose.yml`, puis relancer `docker compose ... config --quiet`. Les deux fichiers Compose existent dans cette version du dépôt. |
| Erreur indiquant qu'une variable Airflow requise manque | `.env` absent, ou les variables obligatoires contiennent encore des valeurs de remplacement. | Créer `.env` sans écraser un existant, générer les quatre secrets Airflow requis et revalider avec le Compose Airflow. Ne pas partager le fichier. |
| Dashboard vide, tables absentes ou erreurs de données | Le PostgreSQL du projet est neuf; aucune validation, aucun chargement ni Gold n'a encore été exécuté. | Rejouer le fichier exemple, traiter sa partition UTC dans l'ordre indiqué et rafraîchir le dashboard. |
| Logs Airflow indisponibles dans la page Pipeline | Airflow n'est pas démarré, l'URL de l'API est incorrecte, ou les identifiants Basic Auth ne correspondent pas. | Vérifier le webserver et `AIRFLOW_API_URL` (qui se termine par `/api/v1` dans la version actuelle), corriger les variables locales, puis recréer le service API du dashboard. |
| Conteneurs lents, arrêtés ou tués | Mémoire allouée à Docker insuffisante, surtout si les deux stacks tournent ensemble. | Allouer idéalement 8 Go à Docker ou arrêter les applications non nécessaires; le README conseille au moins 4 Go. |
| Le changement de mot de passe PostgreSQL n'est pas pris en compte | Le volume PostgreSQL existe déjà; la variable de mot de passe de l'image n'initialise le compte qu'avec un répertoire de données neuf. | Garder le volume et mettre à jour le mot de passe du rôle dans PostgreSQL ainsi que les configurations clientes de façon coordonnée. Ne supprimer un volume que si ses données peuvent être perdues et que cette décision est explicite. |
| Le DAG ne trouve aucun fichier Bronze pour son heure | Le replay/consumer a écrit une autre partition UTC, ou le consumer n'a pas tourné. | Vérifier les dossiers `data\bronze\date=...\hour=...` sans publier leur contenu et traiter/rejouer une partition correspondant à l'intervalle Airflow. |
| Le graphe Airflow n'est pas entièrement vert | Une étape a échoué; la météo peut aussi échouer indépendamment si Open-Meteo n'est pas joignable. | Ouvrir le log de la tâche en échec; vérifier d'abord la partition Bronze, PostgreSQL, puis l'accès réseau si la tâche météo est concernée. |

## 8. Règles d'équipe

- Une branche par sujet (`feat/...`, `fix/...`, `test/...`, `ci/...`, `docs/...`) et une Pull Request vers `main`.
- Ne jamais ajouter `.env`, mot de passe, clé, jeton, archive ou données personnelles à Git.
- Ne jamais envoyer une capture d'écran de `.env`, même partiellement.
- Vérifier `git status` avant une Pull Request et contrôler le contenu staged avant commit.
- Ne jamais lancer `docker compose down -v` sans avoir compris quels volumes seraient effacés et sans accord explicite de l'équipe.

## 9. Consignes pour un assistant IA

Avant de diagnostiquer, vérifier avec le collègue : OS et shell utilisés, Docker Desktop démarré, ports occupés, présence de `.env` (sans l'ouvrir), et commande exacte lancée.

Procéder dans cet ordre : vérifier la racine et les fichiers Compose; valider la configuration; démarrer PostgreSQL et vérifier son état; produire une partition Bronze; lancer les étapes du pipeline; vérifier les tables et enfin Airflow/dashboard.

L'assistant ne doit **jamais** demander, afficher ou recopier un mot de passe, une clé, un jeton, ni le contenu de `.env`. Pour diagnostiquer, demander la commande exécutée et le message d'erreur, après retrait des valeurs sensibles. Ne pas demander une capture de l'écran contenant `.env`. Ne pas démarrer un backfill, modifier une base ou supprimer un volume sans confirmation explicite.

## 10. Limites connues et points à vérifier

- `.env.example` contient encore `AISSTREAM_API_KEY`, `TEST_MINUTES` et `AIS_MAX_ATTEMPTS`; ces variables ne sont pas utilisées par le code actuel. La source AIS présente est Open Waters.
- `.env.example` ne déclare pas `PGDATABASE`, `PGUSER` ni `PGPASSWORD`. Le Compose du projet définit directement ses paramètres locaux PostgreSQL, tandis qu'Airflow permet des valeurs de repli pour ces variables. Ne pas supposer que changer `.env` change le mot de passe PostgreSQL du projet.
- Le README comporte des informations de statut anciennes : son tableau d'avancement indique encore qu'Airflow et le dashboard restent à valider, alors que leurs fichiers et fonctionnalités sont présents. Il mentionne aussi le contrat v2 dans un titre alors que `contracts/contract.yaml` est en v3, et décrit `ON CONFLICT DO NOTHING` alors que le chargeur actuel met à jour les métadonnées en conflit; se fier au code courant pour ces points.
- Le README indique Node.js 22+ pour le développement, alors que la CI épingle Node 24.14.1 et que le build Docker utilise Node 22. Utiliser Node 24.14.1 pour reproduire la CI.
- La CI teste Python 3.10.9; l'image de l'API utilise Python 3.12. La compatibilité de tout le parcours local Windows avec une autre version Python n'est pas certifiée ici.
- Le DAG ne collecte pas l'AIS : il traite une partition Bronze existante. Les partitions sont en UTC; une différence de date/heure empêche de trouver les fichiers.
- Les données et les volumes PostgreSQL sont locaux. Le backfill manuel et `gold.py` écrivent dans la base; Gold est reconstruit à partir de toute la table enrichie.
- Le dashboard lit les sorties PostgreSQL; une base vide n'affiche pas de résultats. L'accès réel à Airflow et aux API météo dépend de services disponibles et d'Internet, et n'est pas garanti par la validation statique de Compose.
- Les commandes de génération de secrets affichent les valeurs dans le terminal; leur sortie ne doit jamais être partagée.
