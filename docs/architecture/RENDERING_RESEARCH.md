# Étude du réalisme graphique et de la performance — Virtual Learn

Statut : étude de référence, hypothèses techniques à éprouver, pas un résultat de benchmark ni un choix de direction artistique. Version détaillée de l'analyse du 30 novembre 2026. Les décisions validées et [RESOURCE_BUDGETS.md](RESOURCE_BUDGETS.md) restent les références pour les contraintes et la méthode d'essai.

## 1. Niveau de réalisme envisageable

La cible à explorer est un environnement 3D immersif semi-photoréaliste, avec des instruments particulièrement réalistes, même sur des machines modestes (Windows 10 x64, 4 Go de RAM, GPU Intel HD 4000 ou supérieur, 1366 × 768). Transférer une grande partie du travail graphique vers la production des assets plutôt que recalculer continuellement des effets complexes chez le client. L'objectif de 30 FPS n'est pas démontré à ce jour.

## 2. Benchmark des applications existantes

| Référence | Apport à Virtual Learn | Limites de la comparaison |
|---|---|---|
| [Labster](https://www.labster.com/) | Laboratoire 3D, instruments interactifs, immersion et scénarios scientifiques. | L'analyse cite 4 Go RAM, double cœur, Intel UHD 600 ou supérieur et fonctionnement en ligne ; les recommandations actuelles doivent être revérifiées sur la [documentation officielle](https://help.labster.com/). Ce GPU n'est pas équivalent au HD 4000. |
| [PraxiLabs](https://praxilabs.com/) | Représentation des instruments, réactifs, manipulations chimiques et verrerie. | La [documentation historique](https://praxilabs.com/upload/en/simple-user-guide.pdf) ne prouve pas les performances sur notre parc cible. |
| [Portal 2](https://store.steampowered.com/app/620/Portal_2/) | Espaces fermés, éclairage travaillé, interactions 3D, immersion ; référence de rendu sur matériel ancien. | Configuration minimale publiée : Intel HD 2000. Ni la résolution ni les FPS de Virtual Learn n'en sont déductibles. Moteur et contenu différents. |
| [PhET](https://phet.colorado.edu/) | Ergonomie pédagogique, simplicité des interactions, manipulation et mesure ; [accès hors ligne](https://phet.colorado.edu/en/offline-access). | Référence pédagogique, pas plafond de réalisme 3D. |

Ambition : combiner la qualité immersive des environnements de Portal 2, la pertinence pédagogique de PhET et la représentation des laboratoires de Labster, sans copier leur identité ni leurs ressources.

## 3. Références visuelles et niveau de rendu

Ces axes sont des références de recherche, non des décisions artistiques imposées :

- **Environnement** : laboratoire complet avec paillasses, armoires, fenêtres, mobilier et éclairage naturel précalculé. Référence technique : espaces intérieurs optimisés, tels que ceux de Portal 2.
- **Instruments** : géométrie et apparence proches du matériel réel ; graduations lisibles, boutons manipulables, métal, plastique, caoutchouc et verre. Privilégier les détails là où ils servent les interactions.
- **Éclairage** : ombres douces, profondeur, réflexions simplifiées, éclairage indirect précalculé.
- **Immersion** : continuité de l'espace 3D et des interactions UI ; choix esthétique et modalités de navigation laissés au responsable UX/UI, validation commune de l'intégration.

Les illustrations de la conversation étaient des références externes, pas des captures de Virtual Learn ni des résultats mesurés sur HD 4000. Les titres utiles pour retrouver des références : « Behind the scenes of a Labster simulation » (Chemistry World), « Interior Laboratory Low Poly » (Fab), « Realistic Multimeter 3D Model » (TurboSquid), « Finished Beaker Assets » (Blender Artists), « Light Modes » (Unity Manual), « Lowpoly Art Deco Interior ». Aucun droit d'intégration de ces images ou modèles dans le produit n'est présumé. Les liens temporaires d'images de conversation ne sont pas archivés.

## 4. Techniques de rendu

### 4.1 Baked Lighting

Précalculer en production les ombres statiques, rebonds de lumière et éclairage indirect ; stocker les résultats dans des lightmaps. Utiliser des textures d'occlusion ambiante et des environnements de réflexion précalculés lorsque nécessaire. Les objets mobiles peuvent utiliser des sondes d'éclairage ou une lumière dynamique limitée. L'éclairage précalculé est un candidat prioritaire pour le rapport réalisme/performance.

Référence : [Blender Cycles Baking](https://docs.blender.org/manual/en/latest/render/cycles/baking.html), [Unity URP optimisation](https://docs.unity.cn/6000.1/Documentation/Manual/urp/configure-for-better-performance.html).

### 4.2 High Poly to Low Poly Baking

Créer un modèle détaillé, produire une version optimisée avec UVs, transférer les détails via normal maps et AO. Exemple illustratif : 250 000 triangles source vers 3 000 distribués, soit 98,8 % de réduction. Ce n'est ni un budget systématique ni un benchmark ; la silhouette, les graduations et les surfaces manipulables imposent leurs propres contraintes. LOD pour les distances différentes.

### 4.3 PBR Materials

Utiliser des matériaux physiquement plausibles : métal brossé, plastique des multimètres, caoutchouc des câbles, bois, verre, céramique et surfaces peintes. Base color, roughness, metallic, normal et AO selon le besoin. Sur le profil standard, simplifier les shaders et les passes, conserver les caractéristiques essentielles. Le verre peut employer des réflexions préfiltrées et une transparence simplifiée ; vérifier la lisibilité des volumes et du ménisque.

### 4.4 Simulation visuelle intelligente

| Phénomène | Technique optimisée à tester |
|---|---|
| Liquide versé | Mesh animé et shader, volume piloté par l'état scientifique |
| Réaction chimique | Transition de couleur pilotée par le moteur scientifique |
| Précipitation | Particules limitées et textures |
| Flamme | Particules et animations précalculées |
| Reflets du verre | Cubemap précalculée |
| Câbles électriques | Courbes et géométrie simplifiée |
| Ampoule allumée | Matériau émissif |
| Affichage du multimètre | Texture dynamique ou UI intégrée lisible |

Le moteur scientifique reste l'autorité sur les résultats. Le moteur graphique choisit la représentation efficace. Une simplification graphique ne doit jamais modifier les valeurs, unités, comportements scientifiques ni masquer un indice nécessaire au TP.

## 5. Outils de production et optimisation

- [Blender](https://www.blender.org/) : modélisation, UV, retopologie, baking, animation et automatisation Python/batch.
- [Poly Haven](https://polyhaven.com/) : modèles, textures et HDRI CC0 ; vérifier les conditions des assets effectivement retenus.
- [ambientCG](https://ambientcg.com/) : matériaux PBR CC0.
- [glTF/GLB](https://www.khronos.org/gltf/) : échanges d'assets ; ne pas supposer que tous les shaders/lightmaps propres aux moteurs sont transférables.
- [Meshoptimizer](https://github.com/zeux/meshoptimizer/tree/master/gltf) : optimisation géométrique et compression.
- [KTX2/Basis Universal](https://www.khronos.org/ktx/) : compression de textures ; mesurer la compatibilité et le coût de transcodage sur le GPU ancien.

Maintenir un registre des licences, origines et versions d'assets ; ne pas utiliser des modèles commerciaux sans autorisation.

## 6. Unity ou Babylon.js

| Critère | Unity + URP | Babylon.js |
|---|---|---|
| Exécution cible | Windows natif, DirectX 11 à valider | WebGL, wrapper Windows et accélération GPU à valider |
| Éclairage | Outils de baking et pipeline configurable | Lightmaps importées ou intégrées, optimisations de scène |
| Profilage | Profiler CPU/GPU et outils d'analyse de rendu | Instrumentation, Scene Optimizer et outils navigateur |
| UI et évolutivité | UI intégrée au runtime natif | TypeScript, intégration web naturelle, portabilité |
| Risque matériel | Compatibilité DX11, pilotes, coût du runtime | Compatibilité WebGL, pilotes, surcharge du navigateur/wrapper |

Unity URP est une piste initiale pour tester le potentiel graphique natif ; Babylon.js est une piste pour l'intégration UX/UI et la portabilité. Il ne s'agit pas d'un choix final. Les deux doivent être comparés sur le même E5, les mêmes assets, le même niveau visuel, la même résolution et la même machine.

Sources techniques : [URP performance](https://docs.unity.cn/6000.1/Documentation/Manual/urp/configure-for-better-performance.html), [Babylon.js optimisation de scène](https://doc.babylonjs.com/features/featuresDeepDive/scene/optimize_your_scene/), [Intel support graphique](https://www.intel.com/content/www/us/en/support/articles/000005733/graphics.html). Le support ancien des pilotes HD 4000 constitue un risque : vérifier l'accélération effective, la version du pilote et les builds distribués, non uniquement les éditeurs.

## 7. Budget graphique indicatif

30 FPS correspond à environ 33,3 ms par image. Première répartition illustrative, à calibrer :

| Poste | Budget indicatif |
|---|---:|
| Rendu graphique | 20 ms |
| Simulation et interactions | 5 ms |
| UI | 3 ms |
| Autres traitements | 2 ms |
| Marge | 3,3 ms |

CPU et GPU peuvent travailler en parallèle ; ces budgets ne constituent pas une décomposition mesurée du frame time. Mesurer séparément CPU/GPU, p95/p99, 1% lows, mémoire, paging et stabilité selon [RESOURCE_BUDGETS.md](RESOURCE_BUDGETS.md). Commencer avec des textures 512–1024 px pour la majorité des objets, matériaux partagés, éclairage baked, qualité adaptable. Garder UI et graduations en résolution native. Limiter effets plein écran, lumières dynamiques, transparences superposées et ressources chargées simultanément. Vérifier la consommation sur les postes de développement comme sur les postes clients.

## 8. Pipeline de production 3D réutilisable

1. Références photographiques du matériel scientifique réel.
2. Modélisation haute définition dans Blender et ressources CC0.
3. Optimisation géométrique : low poly, LOD, UV.
4. Baking : normal maps, AO, éclairage statique.
5. Compression et export : GLB, textures et assets optimisés, import adapté à chaque moteur.
6. Bibliothèque de composants : factories/registries, paramètres et comportements réutilisables.
7. Benchmark matériel : RAM, CPU, GPU, FPS, frame times, disque et stabilité.
8. Validation scientifique, visuelle et technique du composant avant intégration dans différents TP.

Automatiser les étapes répétitives avec scripts Blender et validation des assets ; borner les tâches lourdes de baking et de build selon les ressources disponibles. Ne pas recopier un instrument déjà validé dans chaque expérience.

## 9. Prochaine expérimentation et critères de décision

Construire une scène de laboratoire de référence strictement comparable dans Unity et Babylon.js. Augmenter progressivement la qualité graphique (géométrie, textures, matériaux, ombres, transparences, effets et résolution 3D) en mesurant chaque palier sur le PC cible. Documenter les coûts et les gains visuels, puis retenir le meilleur profil stable. Évaluer également la lisibilité des instruments, l'immersion et l'ergonomie avec des enseignants.

Le POC E5 complet et les sondes E3/E8 constituent une proposition de périmètre élargi, à ratifier conjointement. Les comparaisons entre moteurs doivent précéder les investissements importants dans un pipeline spécifique.

**Conclusion :** déplacer la complexité vers la chaîne de production, conserver l'exactitude scientifique et fixer un standard visuel à partir de mesures réelles. Le niveau de réalisme maximum n'est pas encore établi.
