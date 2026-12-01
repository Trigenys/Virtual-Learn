# Virtual Learn

Laboratoire virtuel de sciences expérimentales pour le secondaire (Cameroun, MINESEC, collèges en priorité).
Phase actuelle : cadrage (aucun code). Stack : à décider (point 6, POC).

- Lire `docs/DECISIONS.md` en début de session : décisions définitives et points de cadrage restants.
- Cadrage un point à la fois ; enregistrer chaque décision dans `docs/DECISIONS.md`.
- Cible matérielle : PC modestes des écoles (le poste de dev n'est pas représentatif).

- Lire `docs/architecture/ENGINEERING_PRINCIPLES.md` et `docs/architecture/RESOURCE_BUDGETS.md` avant toute implémentation ; respecter séparation calcul/rendu, réutilisation, budgets et tests ciblés. Ces propositions n'annulent pas les décisions validées.
- Éviter builds complets et processus inutiles ; utiliser branches/worktrees isolés, contrats partagés, mesurer ressources et ne jamais exposer données privées.

- Lire aussi `docs/architecture/data/DATA_ARCHITECTURE_V3.md` et `docs/architecture/quality/END_TO_END_PERFORMANCE.md`. Fluidité de bout en bout : aucun I/O bloquant dans le chemin interactif, aucun SQL par frame, science indépendante du FPS ; files/caches bornés, pas de thread par composant, pas de perte silencieuse de travaux. Mesurer p95/p99, contention et latence utilisateur, pas seulement FPS. Toute PR concernée décrit scénario, budget, preuve de non-régression et limites ; ne pas prétendre que les cibles sont atteintes sans mesure sur matériel représentatif. Ne pas anticiper un choix final de SGBD/moteur ni élargir le POC sans ratification.

- Avant travail moteur ou données, lire `docs/architecture/science/SCIENTIFIC_ENGINE_ARCHITECTURE.md` et `docs/architecture/ENGINEERING_PATTERN_CATALOGUE.md`. Rechercher les capacités existantes avant de dupliquer du code ; privilégier composition et contrats typés, prefabs versionnés, headless tests, packs déclaratifs et modèles scientifiques séparés du rendu. Ne pas créer un ECS maison, introduire un framework, du parallélisme ou une infrastructure distribuée sans ADR/mesures justifiant le coût. Aucune mutation scientifique directe depuis UI, aucun script arbitraire dans pack ; ne pas présenter un journal partiel comme replay déterministe. Le MCD V3.2 doit découler des contrats moteur ; ne pas convertir chaque composant en table. Documenter preuve de réutilisation, science et fluidité. Préserver D-001 et la ratification commune.

- Le `docs/architecture/data/CONCEPTUAL_DATA_MODEL.md` et `docs/architecture/data/DOMAIN_INVARIANTS.md` sont au statut **PROPOSÉ**. Utiliser pour revue des contrats et du MCD, pas comme schéma SQL final ou autorisation de coder. Respecter les frontières RAM/packs/DB et les invariants ; ne pas transformer automatiquement un concept en table. Consigner les arbitrages et obtenir ratification avant MLD définitif.

- Lire `docs/architecture/data/MCD_V3_2_CONSISTENCY_REVIEW.md` avant modélisation ou implémentation. StateIdentity = (run, execution epoch, revision) ; jamais réutiliser une identité divergente après restauration. ReadingToken opaque pour capture d'indication, accès systèmes explicites, agrégats ciblés, FK composées et scope obligatoire, soumission portable et idempotence métier, dépendances transitives, preuves indépendantes des checkpoints. Ne pas promettre exactly-once global, failover automatique sûr ni replay complet sans preuves. Tests de propriétés, état, concurrence, fault injection et profilage selon phase. V3.2 reste PROPOSÉ, pas de ratification ni choix de stack implicite.
