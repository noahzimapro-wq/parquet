# Parquet · NBA matchs et stats

Site NBA en français, à l'heure de Paris : programme de la nuit, scores en direct,
résultats avec box scores, classement, fiches des 30 équipes et des joueurs, leaders.

- `index.html` : le site (une seule page, aucune dépendance).
- `scripts/update.py` : le robot qui récupère les données publiques d'ESPN et écrit `data/`.
- `.github/workflows/update.yml` : lance le robot toutes les 10 minutes.

Les logos officiels sont remplacés par des monogrammes aux couleurs des équipes.
