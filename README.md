# Tanger Med Live Radar

Squelette du pipeline AIS temps reel pour Tanger Med.

## Structure

- `consumer/` : futur consommateur AIS.
- `airflow/` : DAGs, plugins et configuration Docker Compose.
- `contracts/` : contrat des evenements AIS.
- `tests/` : tests pytest.
- `docs/` : rapport et journaux des tentatives.
- `data/` : echantillons locaux.

## Configuration

Copier `.env.example` vers `.env` et renseigner la cle AIS localement.
Ne jamais versionner `.env` ni ajouter la cle aux rapports ou aux journaux.

Les fichiers `contract.yaml` et `airflow/docker-compose.yml` sont des
emplacements reserves; leur configuration sera ajoutee dans les etapes
correspondantes.
