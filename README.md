# Projet RSE SNCF

## Présentation technique

Ce projet automatise la collecte, le nettoyage et l'enrichissement des indicateurs RSE SNCF, ainsi que l'intégration de données temps réel Navitia.

Ce projet est conforme au cahier des charges du mini-projet ELK SNCF : extraction, ingestion, dashboards, KPIs et analyse complète.

### Ce qui a été mis en place


- **Scripts d'ETL historique** :
  - `scripts/simple_historical_etl.py` lit, nettoie et structure les fichiers CSV RSE, puis peut indexer les données dans Elasticsearch.
- **Collecte temps réel Navitia** :
  - `scripts/simple_realtime_poll.py` interroge l'API Navitia pour les départs en gare, enrichit chaque départ (CO₂ estimé, distance, geo_point), et indexe dans Elasticsearch.
- **Automatisation par cron** :
  - Un cron job exécute le polling toutes les 5 minutes via `scripts/run_cron.sh`, avec journalisation dans `logs/realtime_cron.log` et `logs/etl_rse_navitia.log`.
- **Gestion des identifiants Elasticsearch** :
  - Par défaut, chaque collecte crée de nouveaux documents pour conserver l'historique (pas de déduplication). Option : activer la déduplication via la variable d'environnement `PRESERVE_NAVITIA_ID`.
- **Liste des gares Navitia** :
  - `scripts/list_navitia_stations.py` permet de générer dynamiquement la liste des `stop_area` à interroger.

### Exemples de KPIs et visualisations

- Moyenne de CO₂ estimé par départ
- Moyenne de distance estimée
- Moyenne d’émissions évitées
- Histogrammes et médianes par minute/10 minutes
- Répartition par mode de transport (pie chart)
- Évolution temporelle des indicateurs

### Fichiers de données

- Les fichiers sources sont dans le dossier `data/`.
- Les résultats nettoyés et enrichis sont écrits dans `data/sncf_rse_clean_simple.csv` et `data/navitia_live_simple.jsonl`.

### Documentation et analyse

Le fichier [`docs/rapport_technique.md`](docs/rapport_technique.md) contiendra :
- Les choix techniques détaillés
- Les objectifs de recherche
- Les analyses et interprétations des résultats

Le rapport technique détaille la conformité au cahier des charges, la chaîne de traitement, les KPIs et visualisations, et les conseils pour la soutenance.

## Pour aller plus loin

- Adapter les dashboards pour exploiter l'historique des données temps réel
- Mettre en place une rotation des logs si besoin
- Personnaliser la fréquence et le périmètre de collecte via le cron et la liste des gares

---

Livrables fournis :
- Scripts Python (`scripts/`)
- README.md
- Rapport technique (`docs/rapport_technique.md`)
- Dashboard Kibana (captures et export possible)
- Logs d’exécution
- Données sources et enrichies (`data/`)

Pour toute question ou amélioration, voir le rapport technique ou contacter l'équipe projet.
