# ADR-0001 — Choix du moteur de rendu

Statut : proposé / décision non prise.

Contexte : besoin de simulation interactive réaliste sur matériel scolaire modeste, sans internet.

Options retenues pour le POC : Babylon.js et Unity. Comparer le même circuit E5 minimal, mêmes instruments, mêmes actions et tests scientifiques validés. Les moteurs restent isolés jusqu'à la décision.

Critères : 30 i/s, chargement < 15 s, installation < 2 Go, aucun plantage en 30 min sur le PC scolaire de référence, perception pédagogique et temps de développement réel. Périmètre additionnel LAN deux postes / Android à confirmer, non imposé.

Règle issue du cadrage : à résultats proches Babylon.js ; Unity si nettement plus réaliste ou fluide. La décision finale requiert les preuves du benchmark et l'accord des cofondateurs.

Résultats : à renseigner après exécution. Aucun moteur n'est sélectionné à ce jour.
