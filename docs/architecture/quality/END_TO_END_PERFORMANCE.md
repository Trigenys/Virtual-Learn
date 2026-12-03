# End-to-End Performance Standard — Expertise Labs (nom candidat)

Statut : exigence transversale proposée, accord de la cofondatrice pour intégration ; ratification commune et calibration sur machines réelles restantes. Aucune performance démontrée. D-012/D-015/D-024 restent les références ratifiées. [Architecture des données V3](../data/DATA_ARCHITECTURE_V3.md), [budgets matériels](../RESOURCE_BUDGETS.md).

## 1. Invariant produit
Toute l'expérience doit rester fluide : démarrage, catalogue, menus, navigation, déplacement caméra, manipulation d'instruments, mesures, rapport, transition TP, dashboard enseignant et réseau. La fluidité n'est pas une moyenne FPS ; préserver la réactivité et la stabilité du frame pacing pendant les tâches concurrentes. Aucune optimisation ne réduit la précision scientifique, la lisibilité des instruments, l'accessibilité, la sécurité ou la durabilité des travaux.
Cible de référence : Windows 10 x64, ancien double cœur, 4 Go de RAM, Intel HD 4000 ou mieux, 1366x768, HDD et GPU à mémoire partagée ; confirmer configuration et pilotes sur terrain. Tester le poste enseignant aussi, pas uniquement le poste élève.

## 2. Budgets et mesures
Toutes les cibles additionnelles sont initiales, non mesurées ; préciser environnement, charge, état chaud/froid et dénominateurs avant validation. Mesures utilisateur de bout en bout, attente en file comprise, pas seulement durée d'une fonction.
| Mesure | Cible initiale |
|---|---|
| Rendu actif sur minimum | 30 FPS stables, budget nominal 33,3 ms/image |
| Rendu sur machine recommandée à définir | 60 FPS, budget 16,7 ms/image |
| Frame pacing | p50/p95/p99, 1% lows, nombre/durée de hitches ; seuils p95/p99 à calibrer, proposition p95 <=33,3 ms, p99 <=50 ms hors transitions explicitement mesurées |
| Feedback visuel interaction / menu p95 | <=100 ms |
| Navigation entre vues déjà chargées p95 | <=200 ms |
| Mesure électrique statique simple p95 | <=100 ms (commande vers affichage validé) |
| Catalogue local p95 | <=500 ms |
| Démarrage à froid TP | <15 s (action -> TP utilisable, pas écran de chargement) |
| Autosave p95 | <=100 ms, capture/queue/commit mesurés ; aucun blocage perceptible |
| Soumission locale p95 | <=250 ms, attente incluse ; état non sauvegardé explicite si échec |
| ACK LAN nominal p95 | <=2 s de soumission locale à confirmation distante durable ; charge nominale = 20 soumissions simultanées au plus, bundles <=324 Kio (D-030) |
| Rafale 40 postes | <=10 s jusqu'au dernier ACK durable, à valider sur rapports représentatifs |
| Dashboard p95 | <=500 ms entre donnée acceptée et affichage, sous charge nominale |
| SQL par frame | 0 |
| Perte travail en cours | RPO <=30 s nominal, âge réel de la révision persistée |
| Soumission confirmée | aucune perte silencieuse pour interruption simple sous hypothèses de durabilité |
| Changement profil / perte LAN | pas de reset scientifique, pas de freeze causé par attente réseau |
| Mémoire persistance | <=32 Mio, mesurer caches/structures et attribution |
| Mémoire app | 1–1,5 Go steady souhaités, <=2 Go peak si OS réactif sans paging soutenu |
| CPU | <=60 % moyenne proposée en séance représentative, pas critère isolé |
| Installation | <2 Go cible historique ; <=1,5 Go initial souhaité |

Mesurer input-to-present (instrumentation ou vidéo si possible), frame times réellement présentés et CPU/GPU distincts, queues, pauses GC, mémoire privée/working set, shared GPU sans double comptage, disk latency/IOPS/paging, cold/warm load, délais réseau/ACK, débit et backlog. Ne pas déduire la latence utilisateur du FPS. Enregistrer aussi les maxima et frames >50/100/250 ms, y compris transitions ; aucun masquage des hitches par moyennes. Les seuils relatifs de régression doivent être calibrés sur répétabilité, hardware et baseline ; pas de score inventé. Une cible manquée déclenche profilage et correction ou arbitrage explicite, non un succès automatique.

## 3. Chemin interactif et isolation de performance
UI/input -> commande typée -> feedback visuel -> état scientifique validé -> rendu. Les résultats provisoires restent distingués des résultats validés ; ne pas afficher une fausse mesure pour gagner en réactivité. Décomposer les tâches lourdes, appliquer des résultats cohérents par révision, gérer annulation des chargements périmés.
- Aucun SQL, accès disque/réseau bloquant, sérialisation massive, attente synchrone de worker, génération PDF ou évaluation lourde dans la boucle interactive. Instrumenter aussi les intégrations d'assets, uploads GPU et compilation de shaders sur main/render thread ; async n'implique pas absence de hitch. Préparer en amont quand faisable, intégrer par lots bornés.
- Le solveur électrique statique réagit aux changements pertinents. Le solveur dynamique suit son temps scientifique, pas les FPS ; interpolation visuelle sans modifier résultats et gestion explicite du retard de simulation, jamais sauts de calcul silencieux.
- Workers logiques de persistance, snapshot, réseau, chargement, évaluation et maintenance ; ne pas imposer un thread ou processus par responsabilité. Sur double cœur, pool/concurrence limités, files bornées en éléments et octets, backpressure, priorités et équité, éviter surabonnement CPU. Pas d'orchestrateur global bloquant. Les politiques de ressources sont locales aux composants.
- Suspendre/étaler maintenance, mises à jour, backups, exports lourds et revalidation exhaustive pendant séances, selon limites de durabilité ; transactions critiques restent prioritaires. Si la machine manque de ressources, signaler le mode dégradé plutôt que perdre des données ou mentir sur la progression.
- Charger uniquement TP actif et ressources communes nécessaires ; preload opportuniste seulement avec marge CPU/RAM/disque ; libération explicite à la sortie, caches bornés, pas de double chargement complet de scènes sans budget. Les transitions doivent fournir feedback immédiat, progression réelle, annulation sûre.
- Politique adaptative : profil graphique selon capacités + mesures soutenues, temporisation/hystérésis/cooldown, qualité 3D (résolution, LOD, ombres, reflets, textures, particules) adaptable. UI et graduations restent lisibles ; invariants scientifiques et état sauvegardé inchangés. Pas de réduction arbitraire du pas scientifique. Baked lighting, normal maps, matériaux partagés, LOD, culling, instancing et pooling selon profilage.

## 4. Benchmark end-to-end
Comparer builds distribuables Unity/Babylon sur même E5 minimal, machine/driver/résolution/scénario/fixtures/assets équivalents, >=3 essais et logs bruts, cold/warm. Après choix moteur, scénario complet proposé A-04 et sondes E3/E8 ; ne pas dupliquer inutilement tous les TP. Les tests LAN complets ne sont pas des prérequis historiques du comparatif minimal.
Scénario : lancement -> catalogue -> E5 utilisable -> manipulations et mesures -> autosave concomitante -> commande enseignant -> coupure/reconnexion LAN -> rapport local -> ACK distant -> consultation dashboard -> changement TP -> répétition pendant heures. Vérifier interaction pendant tous les chevauchements ; ne pas limiter benchmark à scène 3D vide.
Campagne progressive :
- Charge enseignant : 10/20/40/60/100 clients synthétiques, tailles de rapports représentatives, rafale de clôture, ACK perdus, latence, retries ; confirmer capacité nominale par relevé et tester au moins deux machines physiques pour UX/LAN. Synthétique ne remplace pas classe réelle.
- Endurance : séances répétées, ouvertures/fermetures et changements de TP, fuites et dérive de latence, cache et WAL.
- Contention disque : HDD, assets et autosave, lecteurs longs, exports, backup/maintenance ; limite réserve disque et disk full.
- Pression mémoire : 4 Go et mémoire disponible réduite, GPU partagé, paging ; intégration assets et GC.
- Réseau : pertes/délais/reconnexion groupée, file pleine, messages dupliqués/hors ordre, panne coordinateur, remplacement contrôlé, versions incompatibles.
- Résilience : kill processus et arrêts brutaux dans transactions, installation et snapshots ; vraie coupure uniquement sur banc de test sûr, restauration et vérification de données, aucune double soumission.
- Historique : années synthétiques, rapports et anciennes versions de packs, requêtes dashboard/pagination, migration et restauration.
- Science : mêmes résultats et tolérances entre niveaux de qualité, différentes fréquences d'images et après reprise ; invariants scientifiques prioritaires.
POC : mesure E5 comparable et isolation de base ; extension A-04 si ratifiée : parcours complet et LAN 2 PC. MVP : contention et endurance, tests synthétiques progressifs. Avant V1/mode LAN complet : charge classe nominale, reconnexions, recovery, historique, compatibilité et validation terrain. Aucun engagement de date supplémentaire sans arbitrage.

## 5. Definition of Done et intégration CI
Chaque fonctionnalité doit définir scénario, métrique, cible et preuve adaptés à son risque ; succès fonctionnel seul insuffisant. Contrôles automatisables : dépendances interdites, absence I/O bloquante dans chemins critiques (analyse/revue/tests instrumentés), tailles de files, scientific fixtures, invariants DB, déduplication, tests de contrats et régressions sur datasets fixes. Mesures graphiques et latence perçue sur matériel cible, avec procédure reproductible et résultats versionnés anonymisés.
CI/AppFactory : contrôles légers ciblés à chaque PR, régression élargie aux jalons, benchmark matériel sur banc local (les runners cloud ne représentent pas Intel HD4000/HDD). Prévoir gates après implémentation, pas de prétention que CI ou profils sont déjà opérationnels. Un seuil non applicable doit être justifié, une dérogation explicite ratifiée avec plan de correction. Ne pas bloquer les préparations indépendantes par des Epics parentes.
Responsabilités : application/UX/BD/LAN/CI et simulation/science/3D appliquent chacune ces exigences ; mesures bout en bout et acceptation communes. Voir #7, #8, #12, #14, #17, #19, #24, #25, #26, #28, #29, #35, #36.

## Références
- https://web.dev/articles/rail (repère de réactivité UI, pas garantie pour moteur natif)
- https://docs.unity3d.com/Manual/profiler-introduction.html
- https://doc.babylonjs.com/features/featuresDeepDive/scene/optimize_your_scene
- https://sqlite.org/wal.html
