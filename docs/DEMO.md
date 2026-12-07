# Démonstration du Studio du pipeline

## Préparer l'écran

Avant la présentation, démarre les services nécessaires sur ta machine avec Docker Desktop :

```powershell
docker compose --env-file .env.example config --quiet
docker compose up --build -d

docker compose --env-file .env.example -f airflow/docker-compose.yml config --quiet
docker compose --env-file .env -f airflow/docker-compose.yml up --build -d
```

Ouvre deux onglets :

- Dashboard du projet : `http://localhost:8501`
- Interface Airflow : `http://localhost:8081`

Le premier écran du jury doit être la page **Pipeline** du dashboard, sur une exécution déjà disponible si possible.
N'exécute pas de backfill ni ne modifie les données pendant la démonstration tant que chaque action n'a pas été expliquée.

## Scénario en 6 actions

### 1. Montrer le pipeline vert

Dans le dashboard :

1. Ouvre la page **Pipeline**.
2. Place le curseur sur le haut du **Studio du pipeline**.
3. Montre le graphe des tâches existantes : validation, métriques, chargement Silver, transformation, Gold et météo.

Dans Airflow, ouvre `tanger_med_pipeline`, puis :

1. Ouvre **Graph**.
2. Sélectionne une exécution récente.
3. Montre que les tâches principales sont vertes.

À l'écran :

- Le graphe du Studio affiche les mêmes tâches dans leur configuration actuelle.
- Les nœuds verts ou réussis viennent de la dernière exécution Airflow.
- Les tâches obligatoires `validate_bronze_to_silver` et `load_silver_to_postgres` portent un verrou.

Résultat attendu : le pipeline par défaut reste inchangé, avec les dépendances existantes.

### 2. Ajouter `detect_teleportation`

Dans le **Studio du pipeline** :

1. Clique sur la carte disponible `Détecter les sauts de position`.
2. Le panneau de paramètres s'ouvre.
3. Vérifie le paramètre `Vitesse maximale plausible (nœuds)`.
4. Saisis une valeur pour la démonstration, par exemple `60`.
5. Clique sur **Enregistrer**.

Le bouton affiche d'abord **Synchronisation avec Airflow…** puis **Pipeline mis à jour ✅** lorsque `last_parsed_time` confirme la relecture.

À l'écran :

- Une nouvelle tâche `detect_teleportation` apparaît dans le graphe.
- Le bouton de suppression de cette tâche est actif.
- Le DAG conserve les deux tâches obligatoires verrouillées.

La tâche est optionnelle : elle reste absente du fichier `pipeline-config/pipeline_spec.yaml` tant qu'elle n'est pas ajoutée depuis l'application.

### 3. Faire apparaître la tâche dans Airflow

Attends environ 5 à 10 secondes après l'enregistrement, puis dans Airflow :

1. Rafraîchis la page du DAG `tanger_med_pipeline`.
2. Ouvre **Graph**.
3. Cherche `detect_teleportation`.

À l'écran :

- La nouvelle tâche apparaît dans le graphe Airflow.
- Son statut est `not executed` ou similaire tant qu'aucun run n'est lancé.
- Une flèche montre sa dépendance avec `transform_enrich`.

Si la tâche n'apparaît pas immédiatement, attends encore quelques secondes : le scheduler utilise un délai court de re-lecture pour la démonstration.

### 4. Déclencher une exécution et montrer le résultat

Dans Airflow :

1. Ouvre `tanger_med_pipeline`.
2. Clique sur **Trigger DAG**.
3. Confirme avec un run manuel.

Puis reviens sur le dashboard et suis le panneau inférieur :

- Les journaux Airflow passent de la tâche en cours aux tâches vertes.
- Les métriques du pipeline se mettent à jour après la partition traitée.
- Les éventuelles anomalies apparaissent dans **Anomalies détectées**.
- Les éventuelles alertes de zone apparaissent dans **Alertes**.

Si aucune donnée n'est visible dans les nouveaux panneaux :

- Vérifie qu'une partition Silver existe pour l'heure du run.
- Vérifie que `detect_teleportation` a réussi.
- Vérifie PostgreSQL avec la requête suivante :

```powershell
docker compose exec warehouse psql -U radar -d tanger_med -c "SELECT count(*) AS anomalies FROM silver_anomalies;"
docker compose exec warehouse psql -U radar -d tanger_med -c "SELECT count(*) AS alertes FROM pipeline_alerts;"
```

Ne présente pas le nombre `0` comme un échec : cela peut simplement signifier qu'aucune anomalie ou alerte ne dépasse les seuils choisis.

### 5. Supprimer la tâche depuis l'application

Dans le **Studio du pipeline** :

1. Sélectionne `detect_teleportation`.
2. Clique sur **Supprimer**.
3. Confirme la suppression.
4. Clique sur **Enregistrer**.

À l'écran :

- `detect_teleportation` disparaît du graphe Studio.
- Le dashboard affiche à nouveau **Synchronisation avec Airflow…**.
- Après re-lecture, retourne dans Airflow Graph : la tâche disparaît.

Les tables `silver_anomalies` et `pipeline_alerts` ne sont pas supprimées par cette opération.
Seule la configuration du pipeline est modifiée.

### 6. Revenir à la version précédente

Dans le **Studio du pipeline** :

1. Clique sur **Revenir à la version précédente**.
2. Confirme.
3. Attends l'indication de synchronisation.

À l'écran :

- Le nouveau pipeline retrouve la configuration enregistrée juste avant la suppression.
- `detect_teleportation` réapparaît dans le graphe Studio.
- L'historique indique la nouvelle version créée par le rollback.
- Après re-lecture d'Airflow, la tâche réapparaît aussi dans le DAG.

Ce rollback est une restauration de configuration, pas une suppression des données déjà enregistrées.

## Résultats à montrer au jury

À la fin des six actions, garde visibles :

- le graphe vert du DAG,
- la nouvelle tâche dans Airflow,
- le résultat dans les panneaux Anomalies ou Alertes,
- l'indication de synchronisation avec Airflow,
- la version restaurée dans l'historique.

## Trois problèmes probables

### 1. La tâche n'apparaît pas dans Airflow

**Symptôme :** Airflow Graph ne montre pas `detect_teleportation` après l'enregistrement.

**Cause probable :**

- L'intervalle de re-lecture n'est pas écoulé.
- Airflow n'est pas démarré.
- Le fichier partagé n'est pas monté en lecture seule.
- Le calendrier n'a pas été rafraîchi.

**Solution :**

1. Vérifie `Pipeline mis à jour ✅` dans le Studio.
2. Attends au moins 10 secondes.
3. Rafraîchis Airflow.
4. Vérifie la configuration Compose avec `docker compose --env-file .env -f airflow/docker-compose.yml config --quiet`.
5. Vérifie que `pipeline-config/pipeline_spec.yaml` contient la nouvelle étape.

Ne redémarre pas Airflow inutilement.

### 2. Les nouvelles tables sont absentes

**Symptôme :** les panneaux Anomalies ou Alertes sont vides ou indiquent une erreur.

**Cause probable :**

- Aucun run n'a encore exécuté les nouvelles étapes.
- La tâche était absente du DAG au moment du Trigger.
- Le script n'a pas trouvé de partition Silver.
- PostgreSQL du projet n'est pas démarré.

**Solution :**

1. Vérifie que PostgreSQL répond :

```powershell
docker compose exec warehouse pg_isready -U radar -d tanger_med
```

2. Vérifie les journaux de la tâche dans Airflow.
3. Vérifie qu'un fichier `data/silver/date=.../hour=.../silver.jsonl` existe.
4. Déclenche une nouvelle exécution sur une partition valide.

### 3. Le rollback refuse ou revient à une mauvaise version

**Symptôme :** HTTP `409` ou aucune modification visible.

**Cause probable :**

- Une autre sauvegarde a changé la version depuis l'ouverture du Studio.
- Il n'existe pas encore de version précédente.
- Le navigateur conserve une ancienne copie du spec.

**Solution :**

1. Rafraîchis la page du Studio.
2. Vérifie le numéro de version affiché.
3. Relance **Revenir à la version précédente** une seule fois.
4. Consulte `GET /api/pipeline/history` dans la documentation API si nécessaire.

Ne lance aucun `docker compose down -v` ni aucune commande de réinitialisation Git pendant la démonstration.
