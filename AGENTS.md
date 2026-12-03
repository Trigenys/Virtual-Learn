# Agent instructions — Virtual Learn / Expertise Labs

Read [CLAUDE.md](CLAUDE.md), [decisions](docs/DECISIONS.md), [product roadmap](docs/ROADMAP.md) and the applicable architecture docs before changes. Respect RAIDER, existing governance and TSES/TDES. No stack choice, product scope or commercial calendar change by implication.

## Feuille de route canonique et discipline de progression

- Lire [Database & Storage Engineering — roadmap canonique](docs/architecture/data/DATABASE_STORAGE_ROADMAP.md) avant tout travail de données/stockage. Les 34 critères et 12 sous-jalons ont des IDs stables ; ne jamais reconstruire une checklist concurrente depuis un résumé de chat. `next` signifie reprendre l'ID suivant documenté. Avant chaque incrément, rechercher les composants internes réutilisables, bibliothèques et bonnes pratiques, avec coûts, sécurité, compatibilité et preuves. Rattacher les découvertes aux IDs existants. Aucun changement de périmètre/ordre/critère/intitulé sans PR de changement explicitement approuvée selon D-027. Après chaque incrément, actualiser l'état, preuves, limites, bloqueurs et prochain ID dans la roadmap canonique et le suivi GitHub. Ne pas assimiler PROTO à VALIDÉ, ni passer au backend métier sans gate explicite. Ne pas empêcher le POC/science en parallèle.

Keep evidence linked to the actual commit and distinguish local tests, CI and production qualification. No claim of completion or tool execution without evidence.

## Réconciliation des issues — AppFactory Project Automation

- Avant une livraison, identifier l'issue existante et les critères d'acceptation exacts. Pour une issue strictement d'implémentation, utiliser le marqueur `<!-- appfactory-reconciliation: implementation -->` et les IDs `appfactory-criterion` prévus par le [contrat officiel](https://github.com/EagleFox31/appfactory-project-automation/blob/main/docs/issue-reconciliation-merge.md). Ne jamais modifier la portée d'une issue opérationnelle pour la rendre éligible.
- Dans la PR de livraison, utiliser `Refs #N` et ajouter `.appfactory/reconciliation/pr-<numéro>.json` avec la révision exacte de l'issue et les IDs prouvés. Partial laisse l'issue ouverte ; full/close exige tous les critères, sans tâche non mappée. Aucun `Closes` prématuré ni record rétroactif modifié.
- La fermeture automatique exige la fusion sur `main` par un mainteneur autorisé, la CI ST-06 exacte verte sur `main`, la validation du record par le moteur réutilisable et le readback de l'issue, puis la synchronisation Project. Une fusion intermédiaire n'est pas une livraison finale. Ne pas assimiler les tests à une preuve d'exploitation. Pour les critères de déploiement, matériel et ratification, suivre le processus distinct de réconciliation avec preuve d'acceptation, ou conserver le blocage. Le workflow ST-06 n'est pas une preuve suffisante pour les travaux métier hors périmètre. Ne pas créer de CI factice de fermeture.
