# ST-08 — KTX2 texture qualification (2026-12-06)

Suite #99 / #54. Réutilisation de fixture() et compare() du laboratoire texture et de compare_normals() / srgb_linear() de normal_mip_oracle. Références : https://github.khronos.org/KTX-Software/ktxtools/ktx_create.html ; https://github.khronos.org/KTX-Software/ktxtools/ktx_extract.html ; https://github.com/KhronosGroup/KTX-Software/releases/tag/v4.4.2. La documentation web est actuellement 5.0 ; compatibilité des commandes 4.4.2 reste à confirmer par exécution. Le binaire officiel 4.4.2 est un candidat de laboratoire, version exigée et SHA-256 exécutable enregistré, mais ni digest indépendant du package ni DLL ne sont épinglés. Installation explicite par opératrice, pas de téléchargement/exécution automatique d'installateur.

## Protocole
Trois fixtures synthétiques existantes (opaque, alpha, normales), PNG/WebP lossless, KTX2 RGBA8 sans compression, ETC1S/BasisLZ, UASTC, UASTC + Zstd niveau 9, trois répétitions, 54 observations attendues et quatre probes mipmap indépendantes (niveaux 0–3). sRGB attribué aux couleurs, linéaire aux normales sans conversion intentionnelle. Contrôle ktx validate, extraction RGBA8 via CLI, alpha exact et régions critiques avec seuil 4/255, normales seuil 3°, contraste 30 % pour graduations. Le rapport conserve les erreurs par configuration ; EXECUTED décrit uniquement l'exécution, pas la conformité scientifique. Les mips sont testés sur une fixture à traits fins, aucun rendu GPU. Temps KTX inclut démarrage CLI, E/S et extraction PNG, Pillow en mémoire : pas de comparaison directe de latence codec. Pas de corpus réel, mémoire/VRAM, transcodage matériel, contrôle DFD indépendant ni seuil métier ratifié.

## Preuves réellement obtenues
run_ktx_lab.py, blob Git 3099b230887532115f3a0b20f7e43780c6e94784, SHA-256 1596a924fcd3ad9f8266fdc3f55cba42e344a8ff9bb5a8f36b67f67139d4f0b3 : source locale et distante concordantes. Linux Pillow 12.3.0, 18/18 observations PNG/WebP, 6/6 configurations acceptées sur les seuils existants, empreintes décodées stables. Tailles PNG / WebP lossless : opaque 958/184, alpha 965/198, normales 241/70 octets. Deux probes de contraste synthétiques réussies (8/8 à niveau 0, 0/8 sur niveau 3 uniforme), refus écrasement du rapport vérifié. Aucun KTX installé ici et DNS GitHub indisponible : zéro exécution réelle KTX2 et aucun résultat de codec revendiqué. Archive portable ST08-KTX2-Lab.zip testée à l'extraction ; embarque le sous-ensemble des fonctions oracle existantes, même logique de fixture et de métriques, pas les modules entiers. Baseline JSON non inclus dans archive, chiffres ci-dessus consignés.

## Handoff
Installer KTX-Software 4.4.2 Windows x64 via release officielle, vérifier ktx --version ; Pillow requis. python run_ktx_lab.py --output ktx-report.json (option --ktx chemin vers ktx.exe). Envoyer JSON même PARTIAL. Aucun coût d'infrastructure, aucun changement de production. ST-08 PARTIEL, D-027 inchangé. Prochain : exécution réelle et comparaison des niveaux, puis corpus réel et budget matériel.


## Qualification réelle — rapport Windows du 6 décembre 2026
Rapport [brut](../../../spikes/glb-reference/results/st08-ktx-windows-2026-12-06.json), commit 2795d6d. SHA-256 original 8087d5d6e3e73094a10f80c09430d337c6f94592f94bb910530f1c8f893a3fcc ; CRLF→LF uniquement, SHA-256 f80ab5e9c428e365fa72bb2f04a35f59978f35a3fcbb6847b50cdf260072ae37, blob Git 5fa76f11faa3b25a4b9f0be35c88c59931df9f80 vérifié. Harness SHA-256 1596a924fcd3ad9f8266fdc3f55cba42e344a8ff9bb5a8f36b67f67139d4f0b3 correspond au banc documenté. KTX v4.4.2, Pillow 13.0.0, SHA-256 déclaré de ktx.exe 9718ed380605db33e18a74621978434cedaf119fa4fe25e142a30cabe02c34ef ; pas de vérification indépendante des DLL ou de l'éditeur. Le rapport ne contient pas de champ OS ; Windows est le contexte du handoff, pas une attestation du JSON.

54/54 observations de niveau de base, 18/18 configurations exécutées, trois répétitions chacune, 18/18 tailles et empreintes encodées/décodées stables. 16/18 configurations acceptées par les oracles (48/54 échantillons), 15/18 configurations avec empreinte RGBA8 décodée égale à la référence (45/54). Les commandes 4.4.2 sont effectivement exécutées selon le rapport, y compris quatre probes mipmap. Pas d'attestation indépendante de l'exécution ni des fichiers KTX produits (non transmis).

| Mode | Opaque | Alpha | Normal | Total octets |
|---|---:|---:|---:|---:|
| PNG | 964 | 967 | 210 | 2141 |
| WebP lossless | 184 | 198 | 70 | 452 |
| KTX2 RGBA8 | 262388 | 262388 | 16628 | 541404 |
| ETC1S | 596 | 715 | 349 | 1660 |
| UASTC | 65744 | 65744 | 4304 | 135792 |
| UASTC-Zstd | 451 | 461 | 285 | 1197 |

ETC1S : opaque/alpha PSNR 44,2155 dB mais 473 pixels de graduations hors tolérance sur chaque fixture, erreur RGB maximale 8/255 (seuil 4), indicateurs max 1, alpha exact sur les deux fixtures. Normal : erreur angulaire maximale 1,17815°, 0/4096 hors seuil 3°, mais hash non exact. UASTC et UASTC-Zstd : égalité des empreintes RGBA8 aux références pour les trois fixtures, pas une propriété générale sans perte. Zstd réduit UASTC de 99,31 % sur opaque, 99,12 % sur le total des trois fixtures, mais WebP lossless reste plus petit ; pas d'équivalence de format GPU ni choix production. Les latences incluent CLI/PNG/E/S pour KTX et mémoire pour Pillow ; non comparables directement.

Mipmap : 4/4 modes exécutés, 16 observations de niveaux extraits, tous 8/8 graduations retenues aux niveaux 0/1 puis 0/8 aux niveaux 2/3 (seuil 30 %). Contraste min niveau 2 RGBA8/UASTC/UASTC-Zstd 10,1179 %, ETC1S 11,1514 %. Le témoin sans compression démontre que le filtrage/réduction suffit à faire échouer le critère, indépendamment des pertes du codec. Les coordonnées de lecture coïncident au niveau 3 selon le protocole ; ce n'est pas une preuve de disparition dans tout rendu réel. Conserver graduations/annotations sémantiques indépendantes de la texture et contrôler la lisibilité par distance, projection, écran et matériel. Le corpus ne couvre pas les textures photographiques, normales complexes, alpha fractionnaire, DFD indépendant, transcodage GPU ou mémoire.

Next : budget de ressources et corpus plus représentatif, mesurer RSS arbre de processus/temps CPU et espace temporaire au chargement, distinguer RAM de VRAM et taille disque du format GPU, puis contrat d'admission et intégration CAS/DC-03 sans dupliquer les mécanismes existants. Seuils et formats non ratifiés, ST-08 PARTIEL, D-027 inchangé.
