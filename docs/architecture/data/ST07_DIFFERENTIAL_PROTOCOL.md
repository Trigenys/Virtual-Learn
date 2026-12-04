# ST-07 — Qualification différentielle ZIP32 / TholosVault

Date : 2026-12-04. Hypothèses, pas résultats. Rattachement #53.

## Méthodologie
- [Kalibera et Jones, ISMM 2013](https://kar.kent.ac.uk/33611/) : répétitions selon niveaux de variabilité et précision visée.
- [Mytkowicz, Diwan, Hauswirth et Sweeney, ASPLOS 2009](https://sape.inf.usi.ch/publications/asplos09.html) : biais de mesure et variation de l'ordre.
- [SPEC CPU 2017 run rules](https://www.spec.org/cpu2017/Docs/runrules.html) : transparence et répétitions ; aucune conformité SPEC revendiquée.
- Réutilisation du lecteur borné et du staging #95/#96, pas de parseur de benchmark.
- Quatre corpus synthétiques déterministes (zones partagées, compressible, haute entropie, petits objets). Même manifeste exact et même jeu d'objets uniques pour les deux formats ; la déduplication CAS logique est neutralisée. Mesure des tailles physiques et de la capacité à mutualiser des sous-régions entre objets différents. Niveau numérique 6 des deux codecs, **pas** égalité du coût ou du taux de compression. Parité désactivée pour ce comparatif isolé ; profil de résilience séparé.
- Une chauffe non comptée, 5 paires pilote par corpus, ordre pseudo-aléatoire fixé, nouveau processus Python à chaque mesure, fichiers staging neufs. Cache OS non purgé ; pas d'affirmation cold-cache. Les sorties sont contrôlées par SHA-256 hors intervalle de staging, y compris nettoyage.
- Mesure wall staging jusqu'à yield, CPU parent seul, Linux : CPU cumulé des enfants et maxRSS parent / plus grand enfant séparés (pas de RSS arbre de processus). Windows : métriques enfants et RSS null, pas zéro. Octets matérialisés à yield (pas pic disque, fichier anonyme exclu). Création archive : une observation descriptive, pas benchmark fiable. Pas de chronométrage TUF, CAS, SQL ou activation : ces étapes sont qualifiées fonctionnellement séparément.
- JSON brut avec provenance, empreintes binaires/corpus/archives, ordre et échantillons, médiane/min/max. p95/p99 non publiés avec moins de 100 observations ; 100 ne garantit pas précision statistique. Pas d'intervalle de confiance ni décision de format à ce stade. CI debug, pas benchmark release.
- Suivant : résultats pilote réels, analyse des biais/coût de lancement, build release, mesure RSS arbre et disque haut niveau sur Windows/Linux, corpus scientifiques droits validés, réplication et intervalles, qualification terrain et scénarios d'échec. Ne pas extrapoler aux PC d'écoles.
