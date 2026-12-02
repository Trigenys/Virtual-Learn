# Agent instructions — Virtual Learn / Expertise Labs

Read [CLAUDE.md](CLAUDE.md), [decisions](docs/DECISIONS.md), [product roadmap](docs/ROADMAP.md) and the applicable architecture docs before changes. Respect RAIDER, existing governance and TSES/TDES. No stack choice, product scope or commercial calendar change by implication.

## Feuille de route canonique et discipline de progression

- Lire [Database & Storage Engineering — roadmap canonique](docs/architecture/data/DATABASE_STORAGE_ROADMAP.md) avant tout travail de données/stockage. Les 34 critères et 12 sous-jalons ont des IDs stables ; ne jamais reconstruire une checklist concurrente depuis un résumé de chat. `next` signifie reprendre l'ID suivant documenté. Avant chaque incrément, rechercher les composants internes réutilisables, bibliothèques et bonnes pratiques, avec coûts, sécurité, compatibilité et preuves. Rattacher les découvertes aux IDs existants. Aucun changement de périmètre/ordre/critère/intitulé sans PR de changement explicitement approuvée selon D-027. Après chaque incrément, actualiser l'état, preuves, limites, bloqueurs et prochain ID dans la roadmap canonique et le suivi GitHub. Ne pas assimiler PROTO à VALIDÉ, ni passer au backend métier sans gate explicite. Ne pas empêcher le POC/science en parallèle.

Keep evidence linked to the actual commit and distinguish local tests, CI and production qualification. No claim of completion or tool execution without evidence.
