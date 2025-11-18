
# Rapport technique — Projet RSE SNCF

## Objectifs

Ce projet vise à automatiser la collecte, le nettoyage et l’enrichissement des indicateurs RSE SNCF, en croisant des données historiques (bilans, indicateurs, DPEF) et des données temps réel issues de l’API Navitia. L’objectif est de faciliter l’analyse, la visualisation et le suivi des performances RSE du groupe SNCF.

## Démarche et recherche

1. **Recensement des sources de données**

	 - Les fichiers historiques sont stockés dans `data/` :
		 - `indicateurs-rse-2016.csv` (indicateurs sociaux, environnementaux, gouvernance)
		 - `indicateurs-dpef-rse-sncf-reseau-depuis-2018.csv` (DPEF, indicateurs annuels)
		 - `bilans-des-emissions-de-gaz-a-effet-de-serre-sncf.csv` (bilans GES)
	 - Les données temps réel sont collectées via l’API Navitia pour une liste de gares (`data/all_stations.txt`), générée dynamiquement.

	 - Les scripts traitent et enrichissent les données : création de champs dates, geo_point, estimation CO₂, structuration pour Elasticsearch.

2. **Automatisation de la collecte**

	 - `scripts/simple_historical_etl.py` : ETL minimaliste, lecture/cleaning des CSV, structuration, enrichissement, indexation possible dans ES.
	 - `scripts/list_navitia_stations.py` : génération dynamique de la liste des gares à interroger (adaptable au périmètre choisi).
	 - `scripts/simple_realtime_poll.py` : polling API Navitia, enrichissement (CO₂, distance, geo_point), robustesse (gestion d’erreurs, logs), indexation directe dans ES.

	 - Les logs d’exécution (`logs/realtime_cron.log`, `logs/etl_rse_navitia.log`) permettent de suivre la cadence et la qualité du polling.

3. **Automatisation par cron**

	 - Un cron job exécute le polling toutes les 5 minutes, assurant un flux continu de données temps réel dans Elasticsearch.
	 - Le script Bash gère l’environnement, les paramètres, la journalisation et peut être adapté pour la rotation des logs ou l’activation d’un virtualenv.

4. **Indexation et analyse**

	 - Indexation directe dans Elasticsearch (elasticsearch-py), compatible Logstash si besoin.
	 - Les mappings sont adaptés : date, geo_point, float pour les KPIs.
	 - Les dashboards Kibana exploitent ces données pour des visualisations dynamiques et des KPIs en temps réel.

## Choix techniques

- **ETL minimaliste** : le script historique utilise pandas pour transformer les CSV, sans surcouche complexe.
- **Collecte temps réel** : le poller Navitia enrichit chaque départ avec des estimations CO2 et des coordonnées, et écrit les résultats en JSONL et dans Elasticsearch.
- **Gestion des identifiants** :

	 - Par défaut, chaque collecte crée de nouveaux documents pour conserver l’historique (pas de déduplication, ce qui permet d’analyser l’évolution des indicateurs dans le temps).
	 - Option : activer la déduplication via la variable d’environnement `PRESERVE_NAVITIA_ID` pour ne garder que les dernières valeurs.
- **Automatisation** :

	 - Le script Bash gère l’environnement, les paramètres, la journalisation et peut être adapté pour la rotation des logs ou l’activation d’un virtualenv.
- **Liste des gares** :

	 - Générée dynamiquement pour adapter le périmètre de la collecte (mobilité, ponctualité, etc.).
- **Logs** :

	 - Les logs d’exécution permettent de suivre le déroulement, la robustesse du polling et de diagnostiquer les éventuels problèmes.


## Analyse des résultats

- **Indicateurs extraits** :

	 - Les indicateurs RSE historiques sont nettoyés et structurés pour faciliter l’analyse (ex : émissions de CO₂, nombre d’accidents, taux de formation, etc.).
	 - Les données temps réel Navitia permettent de suivre l’activité en gare, les départs, et d’estimer l’impact environnemental en continu (co2_g_est, distance_km_est, etc.).
- **Comparaison historique vs temps réel** :

	 - Les agrégats (moyennes, totaux) sont comparés entre les données historiques et les données collectées en temps réel.
	 - Les dashboards Kibana montrent l’évolution des indicateurs, la répartition par mode, gare, période, etc.
- **Visualisation** :

	 - Les dashboards Kibana comportent :
		 - ≥5 visualisations (histogrammes, pie chart, métriques)
		 - ≥2 KPIs numériques (moyenne de co2_g_est, distance_km_est, émissions évitées)
		 - Visualisations sur données historiques ET temps réel

- **Limites et pistes d’amélioration** :

	 - Les données historiques sont figées, tandis que les données temps réel évoluent à chaque collecte (polling toutes les 5 min).
	 - La qualité des estimations CO₂ dépend des facteurs et distances par mode de transport : possibilité d’affiner ces paramètres.
	 - Améliorations possibles : granularité, fréquence de collecte, rotation des logs, mapping ES, enrichissement des dashboards.

## Annexes

- **Extraits de code** :

	 - Voir les scripts dans le dossier `scripts/` pour la logique de transformation et de collecte (extraits fournis sur demande).
- **Exemples de requêtes Elasticsearch** :

	 - Agrégation par gare, par période, par mode de transport, etc. (exemple : sum(co2_g_est) by stop_area, avg(distance_km_est) by mode)
- **Sources de données** :

	 - Tous les fichiers sources sont dans le dossier `data/` (CSV Open Data SNCF, liste des gares Navitia).
- **Logs d’exécution** :

	 - Voir `logs/realtime_cron.log` et `logs/etl_rse_navitia.log` pour le suivi des collectes et la robustesse du polling.
