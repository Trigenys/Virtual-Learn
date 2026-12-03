# Note de cadrage V2.1 — Expertise Labs (nom candidat)

Version 2.1 · 2026-12-01 · Projet porté par Trigenys · **Statut : baseline documentaire V2.1 approuvée pour intégration, fusionnée dans main le 1er décembre 2026 (PR #30). Ratification détaillée des arbitrages et validations spécifiques selon la section 13.**

Nom de travail du dépôt : Virtual Learn. Expertise Labs est le candidat principal, pas une marque juridiquement validée. Document de travail interne, non destiné à la diffusion commerciale.

Référentiel : [DECISIONS.md](DECISIONS.md), D-001 à D-028 (socle historique applicable) et A-01 à A-05 (arbitrages proposés). En cas de divergence, les décisions ratifiées prévalent. Les dispositions nouvelles sont identifiées comme propositions ; aucune ratification n'est déduite d'une affectation GitHub ou d'un merge.

## 1. Objet

Le projet (nom de travail Virtual Learn, candidat de marque Expertise Labs) est le laboratoire numérique de sciences expérimentales pour le secondaire camerounais (sous-système francophone, programmes MINESEC). Il permet de réaliser en classe, sur les PC existants des établissements, des travaux pratiques du programme sans matériel ni réactifs.

- **Clients** : établissements, collèges privés en priorité, qui paient une licence annuelle ; élèves indépendants en offre secondaire (D-002 à D-005, D-019).
- **Promesse** : un laboratoire fluide et réaliste sur des PC modestes, utilisable sans internet (D-007, D-012), aligné sur les activités expérimentales officielles (D-025).
- **Positionnement (D-028)** : on vend un laboratoire numérique d'établissement (TP du programme, simulateur), jamais une « appli » ; tout document externe suit la [charte de communication](charte-communication.md).

### Identité et positionnement (A-05 — proposé)

**Expertise Labs — by Trigenys**. Signature éditoriale envisagée : « Comprendre par l’expérience. » La marque doit être crédible auprès des établissements, extensible à d’autres sciences et intelligible en français et en anglais. Le terme Labs relève ici du nom propre candidat, non d'un changement de vocabulaire commercial. Adoption soumise à ratification, contrôle OAPI/OMPI et disponibilité numérique ; aucun renommage technique à ce stade.

## 2. Périmètre de la V1

| Inclus | Exclu de la V1 |
|---|---|
| PCT, collège complet (6e à 3e) | SVT (2029), lycée |
| 10 expériences (2 / 2 / 3 / 3 par niveau) | Mobile et web (2e semestre 2028) |
| Version PC Windows, hors ligne | Paiement en ligne élèves |
| Mode classe en réseau local | Sous-système anglophone (après SVT) |
| Compte rendu de TP, tableau de bord enseignant | Devoirs à la maison, suivi parents |

Sources : D-011, D-013, D-016, D-021, D-024. La V1 est livrée progressivement : 10 TP déployés au fil de l'année scolaire 2027-2028 : 4-5 dès la rentrée de septembre 2027, les 10 en mars 2028 par mises à jour ; mode classe LAN complet en octobre 2027 (D-024). Logiciel traduisible dès le départ (textes dans des fichiers de langue).

## 3. Les 10 expériences (D-025)

| Niveau | Expérience |
|---|---|
| 6e *(à confirmer)* | E1 Changements d'état (températures de fusion et d'ébullition) · E2 Circuit simple (conducteurs / isolants) |
| 5e *(à confirmer)* | E3 Masse volumique (balance + éprouvette) · E4 Combustions du carbone et du fer (CO₂ du carbone identifié à l'eau de chaux) |
| 4e | E5 Intensité et tension au multimètre (expérience du POC) · E6 Résistance, loi d'Ohm · E7 Poids au dynamomètre, poussée d'Archimède |
| 3e (BEPC) | E8 Tests d'identification des ions · E9 pH, réaction acide-base · E10 Installation domestique (simple allumage, va-et-vient) |

- Démo de juin 2027 : E5 + E3, et E8 si le temps le permet.
- 4e-3e issues des progressions harmonisées PCT 2021-2022 ; 6e-5e à valider avec l'enseignant référent (fiche [avis-enseignant-experiences.pdf](avis-enseignant-experiences.pdf)), sans changer la répartition.
- Chaque expérience fait l'objet d'une fiche validée avant tout développement (D-001).

## 4. Exigences produit

**Matériel cible (D-012)** : Windows 10 64 bits, double cœur ~2014 (Core i3 / Pentium de 4e génération), 4 Go de RAM, GPU intégré Intel HD 4000 ou supérieur, écran 1366×768. 30 i/s en expérience, installation < 2 Go, fonctionnement hors ligne. Deux niveaux de qualité automatiques, résultats scientifiques identiques. Windows 7 non supporté, sous réserve du relevé terrain ([fiche-releve-pc.md](fiche-releve-pc.md)).

**Mode classe LAN (D-013)** : chaque PC élève calcule sa propre expérience ; le poste enseignant pilote (lancer le TP, bloquer les écrans, suivre l'avancement, projeter, ramasser les comptes rendus). Groupes de 2-3 élèves par PC. Découverte automatique du poste enseignant, aucun internet requis ; licence vérifiée localement à l'installation puis périodiquement, via le service Entitlement partagé (voir section 6, proposition à valider). Secours sans réseau : PC autonomes, comptes rendus par clé USB.

**Mobile / web, après la V1 (D-014)** : calcul local, pas de streaming ; Android 8+ et 3 Go de RAM ; expériences téléchargées une à une (~20-50 Mo), utilisables hors ligne ; version web pour les PC personnels.

## 5. POC, architecture et qualité (D-015, D-024 ; A-04 ratifié, D-029)

- **Socle historique** : comparaison Babylon.js / Unity sur E5 minimal (circuit + multimètre + incertitude), janvier-février 2027. Le calendrier historique demeure la référence jusqu'à la réestimation conjointe de l'extension A-04, ratifiée le 2026-12-03 (D-029).
- **Extension A-04** : comparer d'abord les deux moteurs sur un E5 minimal identique ; après choix du moteur, réaliser le parcours E5 complet, tester les capacités spécifiques E3 et E8, démontrer la persistance/rapport local et un LAN minimal à deux PC. Android est reporté hors V1 dans la proposition. Pas de duplication de trois TP complets dans deux moteurs. La charge et les dates doivent être réévaluées conjointement.
- **Critères**, mesurés sur le PC d'école le plus ancien : 30 i/s, chargement < 15 s, installation < 2 Go, aucun plantage en 30 min ; test à l'aveugle « labo ou jeu ? » auprès de 3-5 enseignants ; temps de développement réel.
- **Règle** : à résultats proches, Babylon.js ; Unity s'il est nettement plus réaliste ou fluide. Godot écarté.
- **Architecture imposée** : moteur scientifique séparé du rendu et couvert par des tests automatiques ; expériences décrites en données ; packs téléchargeables.
- **Outils** : Blender piloté par script / MCP for Blender ; Unity en mode batch + scripts éditeur, MCP for Unity si Unity est retenu.

### Principes d'ingénierie proposés

- **Moteur scientifique générique et réutilisable** : noyau headless, composition ECS-compatible, prefabs, ports physiques typés, solveurs spécialisés, ordonnancement et événements contrôlés, états cohérents, journal/replay et SDK déclaratif. L'ECS complet et les optimisations sont des candidats à mesurer, non des choix imposés. Voir [architecture moteur](architecture/science/SCIENTIFIC_ENGINE_ARCHITECTURE.md) et [catalogue de patterns](architecture/ENGINEERING_PATTERN_CATALOGUE.md). MCD V3.2, MLD V3.2 et dictionnaire V3.2.1 déposés comme propositions ; ne pas imposer un framework ou un périmètre POC élargi sans ratification.

- Architecture modulaire, monorepo candidat, séparation stricte domaine scientifique / rendu / UI / persistance / réseau, contrats versionnés et tests partagés. Factories/registries de composants, Strategy, Adapter, State/Command et événements lorsque justifiés ; pas d'abstraction spéculative.
- Immersion cohérente, instruments manipulables et lisibles, feedback scientifique exact. Maquettes UI sous responsabilité application/UX ; scène et assets 3D sous responsabilité simulation. Aucun effet graphique ne doit modifier le résultat scientifique.
- **Fluidité de bout en bout (proposition approuvée par la cofondatrice)** : navigation, simulation, instruments, sauvegarde, LAN, rapports et tableau de bord restent réactifs sur PC cible ; isolation des traitements lourds, files bornées, backpressure, frame pacing, latences p95/p99 et validation en charge. Aucun compromis scientifique ni perte silencieuse de travaux. Voir [standard de performance](architecture/quality/END_TO_END_PERFORMANCE.md).
- Optimisation sur matériel réel : modèles optimisés, éclairage précalculé, textures et caches bornés, niveaux de qualité mesurés, profilage CPU/GPU/RAM/disque, frame times, sessions répétées. Les budgets additionnels restent des cibles à mesurer, pas des performances obtenues.
- Données : SQLite embarqué par poste candidat, PostgreSQL ultérieur seulement si centralisation nécessaire ; packs scientifiques versionnés et validés, état de simulation en mémoire, persistance locale transactionnelle, assets séparés. MCD/MLD, dictionnaire et contrats logiques déposés au statut proposé ; migrations, schémas exécutables, sécurité, métrologie, restauration et protocole Inbox/Outbox LAN restent à éprouver. La [proposition d'architecture des données V3](architecture/data/DATA_ARCHITECTURE_V3.md) consolide la V2 et les contrôles anti-saturation ; ordonnanceur de persistance, WAL, captures cohérentes, réception LAN durable, charge enseignant et gestion des ressources. Voir [MCD V3.2](architecture/data/CONCEPTUAL_DATA_MODEL.md), [MLD V3.2](architecture/data/LOGICAL_DATA_MODEL.md), [politiques opérationnelles](architecture/data/OPERATIONAL_DATA_POLICIES.md), [dictionnaire V3.2.1](architecture/data/DATA_DICTIONARY.md) et [contrats](architecture/data/SCIENTIFIC_AND_EXCHANGE_CONTRACTS.md). Ratification, MPD, migrations et preuves restent à produire (#35/#36).
- Qualité : fixtures scientifiques et tolérances, validation pédagogique avant implémentation, tests de contrats, hors-ligne, résilience, critères de performance et preuves de reproductibilité. Travail par branches/worktrees, CI ciblée avec régression complète aux jalons, revue humaine des contributions IA ; éviter dépenses d'infrastructure inutiles.

Références : [principes d'ingénierie](architecture/ENGINEERING_PRINCIPLES.md), [budgets de ressources](architecture/RESOURCE_BUDGETS.md), [recherche de rendu](architecture/RENDERING_RESEARCH.md), [architecture](architecture/README.md), [backlog](product/BACKLOG.md). Le choix final de moteur est documenté dans l'ADR après benchmark ; les principes complémentaires et l'architecture des données restent soumis à revue.

### Sécurité et réutilisation des services partagés (proposé)

Appliquer RAIDER et le [standard transversal TSES v1.0](https://github.com/Trigenys/trigenys-engineering-os/pull/13) proposé, via AppFactory. [Référentiel sécurité produit](architecture/security/SECURITY_VERIFICATION_BASELINE.md) : OWASP TCASVS pour desktop, ASVS niveau 2 cible pour surfaces web/API traitant des données scolaires, contrôles de la supply chain, threat modeling, preuves négatives et gates de release. Aucun contrôle OWASP réputé validé sans preuve. Inventorier support et correctifs Windows 10 au relevé matériel ; aucun changement implicite de la cible D-012. Les PR transversales et leur enforcement restent soumis à revue.

## 6. Offre et tarifs

**Différenciation (D-016)** : tout ce qui sert à faire cours est réservé à la licence établissement (mode classe, tableau de bord et export des notes, installation multi-PC, rendu PC complet, comptes élèves pour la maison à partir du mobile/web, 2e semestre 2028). L'abonnement élève couvre la révision individuelle : un compte, un appareil, rendu allégé.

**Licences hors ligne (proposition technique)** : réutiliser Entitlement Service et son format v1 Ed25519 ; [correctif partagé #8](https://github.com/Trigenys/entitlement-service/pull/8) et [blueprint AppFactory #197](https://github.com/Trigenys/appfactory/pull/197). Grants standard de sept jours inchangés ; émission organisation prolongée admin-only, opt-in, plafonnée à 366 jours et à l'échéance d'abonnement. Aucune nouvelle infrastructure d'émission, aucun ES256/JWS parallèle. Les PR ne constituent pas une mise en production ; compatibilité Windows, distribution USB, contrôle des droits, rotation/révocation et conditions commerciales restent à valider. En cas d'expiration, préserver le travail et l'accès aux rapports. Voir P-04 des politiques opérationnelles.

**Grille provisoire (D-017)** — licence établissement, pack PCT collège, forfait annuel HT :

| Effectif | Forfait annuel HT |
|---|---|
| < 300 élèves | ≈ 300 000 FCFA |
| 300 à 800 | ≈ 600 000 FCFA |
| > 800 | ≈ 900 000 FCFA |

Abonnement élève (avec le mobile/web, 2e semestre 2028) : ≈ 1 000 FCFA/mois ou 6 000 FCFA/an.

- Lancement : programme écoles pionnières, tarif fondateur (-50 % la 1re année) pour 5-10 écoles, contre retour et recommandation (D-017, D-019).
- Encaissement V1 : facture, virement ou Mobile Money + code d'activation.
- **Validation historique (D-026)** : entretiens de 5 à 10 directeurs, avec la [fiche actuelle](fiche-entretien-directeur.pdf).
- **Proposition A-03** : 15 établissements minimum (5 par tranche), objectif 30 (10 par tranche), Douala et Yaoundé, entretiens répartis entre les cofondateurs. Présentation sans prix avant les questions spontanées ; puis réaction au tarif de la tranche. Seuil indicatif de 60 % d'avis acceptables ou bon marché par tranche, arrondi au supérieur (3/5, 5/8, 6/10). En dessous du minimum, ne pas conclure sur la tranche. Distinguer intérêt, acceptabilité, intention d'achat et engagement documenté ; analyser les refus et le budget plutôt que baisser automatiquement les prix. Enquête exploratoire, non représentative. Grille D-017 conservée comme hypothèse ; fiche d'entretien à réviser après ratification.

## 7. Stratégie commerciale (D-019)

- Cible : collèges privés de Yaoundé et Douala ; la démo s'adresse à l'enseignant de PCT.
- Prospection par démonstrations groupées (fédérations, animations pédagogiques, écoles pilotes hôtes), visites individuelles pour conclure.
- Pilote d'un trimestre sous convention : prix de 1re année fixé d'avance, objectifs chiffrés, passage automatique en payant.
- Leviers : « frais de laboratoire numérique » intégrés à la scolarité, remise sur contrat de 2-3 ans, caution d'inspecteurs pédagogiques, positionnement en complément de l'initiative MINESEC.
- Règle : le coût de signature d'une école reste < 1/3 de son revenu de 1re année. L'abonnement élève n'entre pas dans les prévisions.
- **Objectifs** : 20 collèges en démo groupée en juin 2027, 10 pilotes, au moins 6 écoles payantes en janvier 2028.

### Coordination du lancement avec SchoolOS (proposé)

Orientation approuvée par la cofondatrice : préparer un lancement commercial coordonné des deux produits, sans rendre Expertise Labs dépendant de SchoolOS pour son fonctionnement ni modifier implicitement D-024. Expertise Labs demeure commercialisable et utilisable seul, hors ligne. Contrats d'interopérabilité proposés RosterSnapshot et GradePublication, import/export contrôlé et adaptateurs indépendants, sans base partagée ni authentification distante obligatoire. Lancement commun, calendrier SchoolOS, périmètre initial et contrat d'intégration sont à ratifier ensemble ; aucun contrat API SchoolOS vérifié dans le dépôt accessible, aucune intégration implémentée. Voir P-05 et les contrats d'échange. Les garanties de confidentialité de D-020 restent applicables ; aucun transfert de données nominatives externe sans validation juridique et autorisation.

### Supports de prospection avant prototype (A-02 — proposé)

| Livrable | Périmètre responsable |
|---|---|
| Maquettes UX/UI haute fidélité | Application / UX |
| Prototype visuel du laboratoire 3D | Simulation / 3D |
| Vidéo conceptuelle immersive | Simulation / 3D |
| Brochure commerciale | Les deux cofondateurs |
| Landing page | Application / UX |

Les cinq livrables sont revus par les deux cofondateurs avant diffusion. Présenter leur caractère conceptuel, sans prétendre disposer d'un simulateur opérationnel. Pour les entretiens tarifaires, utiliser une présentation standardisée sans prix avant les questions ouvertes. La landing page ne doit pas compromettre ce protocole. Respecter la charte de communication.

## 8. Cadre juridique et données (D-020, D-022)

- **A-01 proposé** : Trigenys Group SARL à deux associés porte et exploite le produit, signe les contrats et facture ; pas de société indépendante pour Expertise Labs. Constitution effective et capacité de contracter avant le premier engagement commercial, propriété intellectuelle et comptabilité analytique à formaliser. Répartition du capital, pacte, calendrier, financement et modalités de facturation à confirmer avec les cofondateurs et un conseil juridique. Cette proposition remplacerait le volet SARLU de D-020/D-022 après ratification, sans modifier le reste de ces décisions.
- Prix affichés HT ; TVA 19,25 % au-delà du seuil ; aucune exonération supposée.
- Données personnelles (loi 2024/017) : le mode classe n'envoie aucune donnée élève (noms stockés sur les PC de l'école, licence vérifiée par identifiant d'école) ; l'école est responsable du traitement. Abonnement élève ouvert par le parent. Aucune donnée élève hors du Cameroun sans autorisation de l'APDP.
- À vérifier dès décembre 2026 : agrément MINESEC « prestataire de services informatiques ».
- Contrats : écoles vérifiées dans le répertoire MINESEC, paiement par trimestre d'avance, clause de résiliation ; CGV publiées ; cessions de droits de l'enseignant référent et des prestataires ; registre des licences 3D ; ni copie de manuels ni logos de marques réelles.
- Avant juin 2027 : consultation juridique ciblée sur les contrats. Après les premiers revenus : relecture complète par un juriste camerounais, marque OAPI (classes 9 et 41, ~600-800 k FCFA, après une recherche d'antériorité gratuite).

## 9. Organisation et budget

- **Équipe** : deux cofondateurs. Répartition historique D-023/D-024 conservée comme référence jusqu'à ratification des ajustements opérationnels ci-dessous. La capacité historique n'est pas augmentée par cette révision.
- **Application / UX (EagleFox31)** : architecture globale et données, contrats d'intégration, UX/UI et Design System, navigation, catalogue, séances, rapports, LAN, dashboard, licences, installateur, CI/CD, maquettes UX/UI et landing page.
- **Simulation / 3D (MbowouIbrah)** : fiches et modèles scientifiques avec référent pédagogique, solveurs, instruments, composants scientifiques réutilisables, laboratoire interactif, assets 3D, prototypes moteurs et vidéo conceptuelle.
- **En commun** : brochure commerciale, étude tarifaire proposée, benchmark, contrats science/rendu, arbitrage moteur, intégration verticale, sécurité/qualité/performance et validation externe. GitHub Assignees est la référence des affectations opérationnelles ; les arbitrages majeurs nécessitent accord commun. Backlog actuel : 20 Epics et 13 stories au moment de la consolidation ; voir [issues](https://github.com/Trigenys/Virtual-Learn/issues) et [backlog](product/BACKLOG.md).
- **Gouvernance (D-027)** : la cofondatrice est associée et co-décisionnaire. Toute décision importante est prise d'un commun accord ; elle apporte son avis et son expertise, teste, et valide tout livrable avant qu'il parte vers l'extérieur.
- **Appuis (D-022, D-023)** : une école partenaire de référence, dirigée par un proche du porteur, sert d'école de relevé, de test et de premier site pionnier ; son principal introduit l'enseignant PCT référent (associé, rémunéré à la performance sur les écoles qu'il apporte) et d'autres chefs d'établissement.
- **Budget (D-022)** : moins de 1 M FCFA avant les premiers revenus, dont ~300-400 k FCFA de déplacements, démos et consultation juridique ciblée. Outils et ressources gratuits (moteurs, Blender, modèles 3D CC0). Toute autre dépense attend les paiements des pilotes.

## 10. Planning de référence (D-024)

Le calendrier ci-dessous est conservé en tant que baseline historique. La coordination avec SchoolOS ne crée pas une nouvelle date ni un prérequis technique au lancement d'Expertise Labs tant que le plan commun n'est pas ratifié. A-02, A-03 et A-04 peuvent augmenter la charge de cadrage et du POC ; revoir les estimations, dépendances et capacité réelle avec les deux cofondateurs avant de promettre de nouvelles dates.

| Période | Livrable |
|---|---|
| Déc. 2026 | Relevé PC (3-5 écoles), test des prix, 3 fiches d'expérience (E5 en premier), validation des expériences 6e-5e, agrément MINESEC vérifié (D-020) |
| Janv. → fév. 2027 | POC Babylon.js / Unity ; **décision moteur fin février** |
| Mars → mai 2027 | Socle (moteur scientifique, rendu, compte rendu) + 2 expériences ; **démo prête fin mai** (2-3 expériences + projection) |
| Juin 2027 | Démos groupées, pilote à l'école d'appui |
| Juil. → août 2027 | 3e et 4e expériences développées, licences, installateur |
| **Sept. 2027** | **Lancement V1** : 4-5 TP dès la rentrée |
| Oct. 2027 | Mode classe LAN complet |
| Oct. 2027 → mars 2028 | ~1 expérience par mois jusqu'aux 10 |
| 2e sem. 2028 | Mobile / web + paiement élèves |
| 2029 | SVT |

Point d'étape chaque fin de mois : en cas de retard supérieur à un mois, on réduit le contenu, jamais la qualité. Marge de 20 % intégrée.

## 11. Risques principaux

| Risque | Parade |
|---|---|
| Parc PC plus ancien que prévu (Windows 7, < 4 Go) | Relevé terrain avant le POC ; configuration minimale confirmée ou ajustée sur ses résultats |
| Rendu jugé « jeu » plutôt que « labo » | Test à l'aveugle avec des enseignants dans le POC |
| Retard dû au temps disponible limité | Démo et lancement sur un contenu réduit ; expériences ajoutées par mises à jour |
| Prix refusés par les directeurs | Entretiens de prix avant le lancement, règle de décision D-026 |
| Écoles pionnières non converties | Tarif fondateur (-50 %) sous convention, passage automatique en payant |
| Non-conformité réglementaire (données, agrément) | Aucune donnée élève hors des écoles en V1 ; vérification de l'agrément en décembre 2026 ; consultation juridique ciblée avant juin 2027 |
| OS non maintenu, intégrité et sécurité du LAN | Inventaire éditions/correctifs Windows, threat model, appairage authentifié, TSES/OWASP et tests avant pilote |
| Dépendances interproduits et licences hors ligne | Contrats versionnés, réutilisation du service partagé, vérification client et maintien de l'autonomie |
| Concurrence (simulations MINESEC, EcoVirtual Lab) | Veille ; positionnement en complément ; fonctionnement hors ligne sur PC modestes |

## 12. Points ouverts et conditions de clôture du cadrage

Attendus du terrain :
1. Résultat du relevé PC : confirmation de la configuration minimale (dont le couple CPU / GPU) et de l'exclusion de Windows 7.
2. Validation des expériences 6e-5e par l'enseignant référent ; place de la PCT en 6e-5e (matière « Sciences » ?).
3. Résultat des entretiens de prix : grille D-017 confirmée ou corrigée.
4. Agrément MINESEC requis ou non.

### Ratification commune

| Réf. | Arbitrage consolidé | Statut |
|---|---|---|
| A-01 | Trigenys Group SARL, produit sans société dédiée | Accord de la cofondatrice ; à ratifier |
| A-02 | Cinq supports, deux chacun et brochure commune | Accord de la cofondatrice ; à ratifier |
| A-03 | 15–30 établissements, 60 % par tranche, grille provisoire | Accord de la cofondatrice ; à ratifier |
| A-04 | POC expérientiel, E5 comparatif puis tranche complète, sondes E3/E8, LAN 2 PC, Android reporté | Ratifié (D-029, 2026-12-03) ; à découper et chiffrer |
| A-05 | Expertise Labs, candidat principal | À ratifier et vérifier juridiquement/numériquement |

### Dépendances et décisions techniques

- Fiche E5 validée par le référent et critères scientifiques vérifiés ; fiches E3/E8 à préparer, validation avant implémentation.
- Cible matérielle confirmée ; protocole de benchmark reproductible ; moteur final décidé par ADR après comparaison.
- Architecture des données V3, MCD/MLD V3.2 et dictionnaire V3.2.1 disponibles pour revue ; MPD, migrations, contrats exécutables et preuves à produire dans #35/#36. SQLite candidat, pas un choix de production ratifié.
- Charges du POC élargi, des cinq supports et de l'échantillon terrain à réestimer dans la capacité disponible. Maintenir les engagements historiques jusqu'à arbitrage.
- Constitution juridique, modalités de facturation, propriété intellectuelle et recherche de marque à finaliser.

## 13. Validation de la V2.1

La présente révision consolide le cadrage en un document unique, sans transformer un accord individuel en décision conjointe. Les arbitrages sont détaillés dans [DECISIONS.md](DECISIONS.md), et les propositions techniques dans les documents d'architecture. Les décisions historiques restent intactes jusqu'à ratification explicite.

- [x] Consolidation rédactionnelle des cinq arbitrages et des responsabilités.
- [x] Consolidation des orientations moteur, données, fluidité, sécurité, licence partagée et coordination SchoolOS.
- [x] Accord de la cofondatrice pour consolidation et intégration, [revue APPROVED d'Ibrahim](https://github.com/Trigenys/Virtual-Learn/pull/30#pullrequestreview-6135254582) le 1er décembre 2026 à 16:16:29 UTC sur le commit `74029e2208151892f1cca821f26e3be04bc115ec` ; [PR #30](https://github.com/Trigenys/Virtual-Learn/pull/30) fusionnée (`21e71ee8d83d910113b8097604a5c9ebdb45dcb4`). La revue ne détaille pas les arbitrages individuels ; aucune nouvelle décision D ni ratification technique n'est inférée. Les cases ci-dessous restent ouvertes lorsque leurs preuves propres manquent.
- [ ] Relecture et accord explicite des deux cofondateurs sur A-01 à A-05 et orientations complémentaires ci-dessus, consignés dans le journal.
- [ ] Arbitrage capacité / coûts / calendrier et conditions de sortie du POC.
- [ ] Ratification formelle des changements apportés à D-015/D-020/D-023/D-024/D-026/D-028 selon les arbitrages adoptés.
- [ ] Synchronisation des supports dérivés HTML/PDF et de la fiche d'entretien avec la version ratifiée ; ne pas diffuser les anciennes versions comme V2.1.
- [ ] Validation des hypothèses terrain et pédagogiques selon leur échéance ; ces vérifications restent ouvertes indépendamment de l'approbation du cadrage.

**Distinction des gates** : ratifier le cadrage = accord sur périmètre, responsabilités, principes, hypothèses et conditions de validation ; ce n'est ni clôturer tous les travaux de la phase Cadrage AppFactory, ni ratifier le MPD, le moteur ou les paramètres commerciaux et juridiques encore proposés. La fusion documentaire peut suivre cet accord, en conservant le statut PROPOSÉ des référentiels techniques. Les travaux MPD et suivants seront traités dans des PR ciblées après fusion ; la sortie de phase et la mise en production restent soumises à leurs preuves propres.

**Prochaine étape opérationnelle** : préparation scientifique E5, instruments et assets de référence, benchmark et contrats en parallèle (issues #18–#20, #31–#36). Aucun développement scientifique non validé ; la phase de préparation peut avancer pendant la revue. Voir [roadmap](ROADMAP.md).
