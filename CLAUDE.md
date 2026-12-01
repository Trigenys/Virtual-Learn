# Virtual Learn

Laboratoire virtuel de sciences expérimentales pour le secondaire (Cameroun, MINESEC, collèges en priorité).
Phase actuelle : cadrage (aucun code). Stack : à décider (point 6, POC).

- Lire `docs/DECISIONS.md` en début de session : décisions définitives et points de cadrage restants.
- Cadrage un point à la fois ; enregistrer chaque décision dans `docs/DECISIONS.md`.
- Cible matérielle : PC modestes des écoles (le poste de dev n'est pas représentatif).

- Lire `docs/architecture/ENGINEERING_PRINCIPLES.md` et `docs/architecture/RESOURCE_BUDGETS.md` avant toute implémentation ; respecter séparation calcul/rendu, réutilisation, budgets et tests ciblés. Ces propositions n'annulent pas les décisions validées.
- Éviter builds complets et processus inutiles ; utiliser branches/worktrees isolés, contrats partagés, mesurer ressources et ne jamais exposer données privées.

- Lire aussi `docs/architecture/data/DATA_ARCHITECTURE_V3.md` et `docs/architecture/quality/END_TO_END_PERFORMANCE.md`. Fluidité de bout en bout : aucun I/O bloquant dans le chemin interactif, aucun SQL par frame, science indépendante du FPS ; files/caches bornés, pas de thread par composant, pas de perte silencieuse de travaux. Mesurer p95/p99, contention et latence utilisateur, pas seulement FPS. Toute PR concernée décrit scénario, budget, preuve de non-régression et limites ; ne pas prétendre que les cibles sont atteintes sans mesure sur matériel représentatif. Ne pas anticiper un choix final de SGBD/moteur ni élargir le POC sans ratification.
