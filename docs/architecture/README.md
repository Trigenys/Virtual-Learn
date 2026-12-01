# Architecture logique — proposition

Aucune stack finale n'est choisie. Ce document décrit les frontières logiques, non une structure de code imposée.

- **Science Engine** : calcul pur, unités, mesures, erreurs, états déterministes ; indépendant de la fréquence d'images.
- **Simulation Runtime** : interactions, scène et rendu ; appelle le moteur via un contrat explicite, ne calcule pas les résultats scientifiques.
- **Experiment Packs** : schémas versionnés de paramètres, instruments, étapes et objectifs ; ressources traduisibles ; validation avant chargement.
- **Application Shell** : catalogue, navigation et modes enseignant/élève.
- **Classroom** : orchestration LAN ; chaque poste calcule localement ; messages versionnés ; secours autonome et export USB.
- **Reports & Local Storage** : comptes rendus, sessions, résultats, données conservées localement.
- **Licensing & Distribution** : activation établissement, packs et mises à jour ; aucune identité élève nécessaire à la vérification.

## Contrats à spécifier
Actions de simulation → état scientifique → mesures → rendu ; manifeste des packs ; protocole LAN ; format de compte rendu ; format de licence et politique d'expiration. Aucun contrat réseau ne présuppose une stack.

## Contraintes
Machine de référence à confirmer sur le terrain ; Windows 10 64 bits, 4 Go, GPU intégré cible, 30 i/s en expérience, installation < 2 Go. Hors ligne ; résultats scientifiques identiques aux deux niveaux de qualité ; droits d'actifs vérifiés. L'architecture doit tenir compte de la sécurité des OS et du réseau local.

## ADR
Voir [ADR-0001](adr/0001-rendering-engine.md). Les décisions acceptées doivent être enregistrées selon le processus existant. Ne pas déduire une autorisation de coder de ce document.

## Référentiels transversaux
- [Principes d'ingénierie](ENGINEERING_PRINCIPLES.md)
- [Budgets et benchmark](RESOURCE_BUDGETS.md)
- [Recherche rendu](RENDERING_RESEARCH.md)

- [Architecture des données V3 : persistance et anti-saturation](data/DATA_ARCHITECTURE_V3.md)
- [Standard de performance de bout en bout](quality/END_TO_END_PERFORMANCE.md)

Ces référentiels consolidés constituent des propositions à ratifier et mesurer. La fluidité couvre toutes les interactions et tous les modules, pas seulement le rendu ; budgets, files bornées, chemins critiques non bloquants et tests de contention sont transversaux.

## Scientific Engine
- [Architecture du moteur scientifique](science/SCIENTIFIC_ENGINE_ARCHITECTURE.md)
- [Catalogue des patterns d'ingénierie](ENGINEERING_PATTERN_CATALOGUE.md)
Le noyau scientifique générique (nom interne proposé Expertise Scientific Engine) est distinct du produit pédagogique. Composition ECS-compatible, ports physiques typés, modèles/solveurs, ordonnancement, publication d'état, replay et SDK headless sont des orientations à ratifier. ECS complet et optimisations spécifiques à départager par preuve. Le MCD V3.2 puis le MLD doivent découler de ces contrats ; pas de mapping systématique des composants runtime en tables.

## MCD V3.1 — PROPOSÉ (non ratifié)
- [Modèle conceptuel orienté moteur](data/CONCEPTUAL_DATA_MODEL.md)
- [Invariants, agrégats, classification et cycles de vie](data/DOMAIN_INVARIANTS.md)
Revue des cardinalités et arbitrages métier avant MLD final. Les modèles ECS/RAM et les packs ne sont pas automatiquement des tables SQLite.

- [Registre de revue V3.2 : cohérence, récupération et intégrité temps réel](data/MCD_V3_2_CONSISTENCY_REVIEW.md) — **PROPOSÉ**, 12 vérifications SQL exploratoires, tests moteur et arbitrages restants.

## Baseline logique et politiques opérationnelles V3.2
- [MLD V3.2](data/LOGICAL_DATA_MODEL.md) — **PROPOSÉ** : runtime, packs, relationnel et échanges, scopes, grants et parcours d'accès.
- [Politiques opérationnelles](data/OPERATIONAL_DATA_POLICIES.md) — **PROPOSÉ** : remises, autorité, rétention, licence offline, SchoolOS, formats UUID/snapshots. Baseline précise pour dictionnaire et DDL ; ratification commune, validation juridique, contrats et mesures avant release.

## Sécurité et validation OWASP
[Security Verification Baseline](security/SECURITY_VERIFICATION_BASELINE.md) — PROPOSÉ : TCASVS, ASVS, API Top 10, supply chain, threat model, 18 contrôles internes, critères de preuve et gates AppFactory.

## Dictionnaire V3.2.1 — PROPOSÉ
- [Dictionnaire opérationnel](data/DATA_DICTIONARY.md) : types, scopes, classification, mutabilité, rétention et contraintes.
- [Contrats scientifiques et d'échange](data/SCIENTIFIC_AND_EXCHANGE_CONTRACTS.md) : authoring, ECS/RAM, preuves, snapshots, LAN/USB, SchoolOS et Entitlement v1.

## Suivi canonique de l'ingénierie des données et du stockage
[Database & Storage Roadmap v1.0](data/DATABASE_STORAGE_ROADMAP.md) : checklist unique de 34 critères, détail Storage de 12 sous-jalons, preuve et prochain ID. Ne pas remplacer par une nouvelle liste de suivi.
