# Virtual Learn

Laboratoire virtuel de sciences expérimentales pour le secondaire (Cameroun, MINESEC, collèges en priorité).
Phase actuelle : cadrage (aucun code). Stack : à décider (point 6, POC).

- Lire `docs/DECISIONS.md` en début de session : décisions définitives et points de cadrage restants.
- Cadrage un point à la fois ; enregistrer chaque décision dans `docs/DECISIONS.md`.
- Cible matérielle : PC modestes des écoles (le poste de dev n'est pas représentatif).

- Lire `docs/architecture/ENGINEERING_PRINCIPLES.md` et `docs/architecture/RESOURCE_BUDGETS.md` avant toute implémentation ; respecter séparation calcul/rendu, réutilisation, budgets et tests ciblés. Ces propositions n'annulent pas les décisions validées.
- Éviter builds complets et processus inutiles ; utiliser branches/worktrees isolés, contrats partagés, mesurer ressources et ne jamais exposer données privées.
