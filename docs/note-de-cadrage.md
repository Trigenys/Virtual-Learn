# Note de cadrage — Virtual Learn

Version 1.4 (projet de révision) · 2026-11-30 · Projet porté par Trigenys · Statut : arbitrages proposés, accord de la cofondatrice enregistré ; ratification commune requise.
Synthèse des décisions D-001 à D-028 : [DECISIONS.md](DECISIONS.md) fait foi en cas d'écart.

## 1. Objet

Virtual Learn est le laboratoire numérique de sciences expérimentales pour le secondaire camerounais (sous-système francophone, programmes MINESEC). Il permet de réaliser en classe, sur les PC existants des établissements, des travaux pratiques du programme sans matériel ni réactifs.

- **Clients** : établissements, collèges privés en priorité, qui paient une licence annuelle ; élèves indépendants en offre secondaire (D-002 à D-005, D-019).
- **Promesse** : un laboratoire fluide et réaliste sur des PC modestes, utilisable sans internet (D-007, D-012), aligné sur les activités expérimentales officielles (D-025).
- **Positionnement (D-028)** : on vend un laboratoire numérique d'établissement (TP du programme, simulateur), jamais une « appli » ; tout document externe suit la [charte de communication](charte-communication.md).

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

**Mode classe LAN (D-013)** : chaque PC élève calcule sa propre expérience ; le poste enseignant pilote (lancer le TP, bloquer les écrans, suivre l'avancement, projeter, ramasser les comptes rendus). Groupes de 2-3 élèves par PC. Découverte automatique du poste enseignant, aucun internet requis ; licence vérifiée à l'installation puis périodiquement (mécanisme à définir en conception). Secours sans réseau : PC autonomes, comptes rendus par clé USB.

**Mobile / web, après la V1 (D-014)** : calcul local, pas de streaming ; Android 8+ et 3 Go de RAM ; expériences téléchargées une à une (~20-50 Mo), utilisables hors ligne ; version web pour les PC personnels.

## 5. Choix technique (D-015, D-024)

- **POC comparatif Babylon.js / Unity** sur l'expérience E5 (circuit + multimètre + incertitude), en version minimale (D-024), janvier-février 2027. Maintien du mode classe sur 2 PC et du test sur Android bas de gamme prévus par D-015 : à confirmer.
- **Critères**, mesurés sur le PC d'école le plus ancien : 30 i/s, chargement < 15 s, installation < 2 Go, aucun plantage en 30 min ; test à l'aveugle « labo ou jeu ? » auprès de 3-5 enseignants ; temps de développement réel.
- **Règle** : à résultats proches, Babylon.js ; Unity s'il est nettement plus réaliste ou fluide. Godot écarté.
- **Architecture imposée** : moteur scientifique séparé du rendu et couvert par des tests automatiques ; expériences décrites en données ; packs téléchargeables.
- **Outils** : Blender piloté par script / MCP for Blender ; Unity en mode batch + scripts éditeur, MCP for Unity si Unity est retenu.

## 6. Offre et tarifs

**Différenciation (D-016)** : tout ce qui sert à faire cours est réservé à la licence établissement (mode classe, tableau de bord et export des notes, installation multi-PC, rendu PC complet, comptes élèves pour la maison à partir du mobile/web, 2e semestre 2028). L'abonnement élève couvre la révision individuelle : un compte, un appareil, rendu allégé.

**Grille provisoire (D-017)** — licence établissement, pack PCT collège, forfait annuel HT :

| Effectif | Forfait annuel HT |
|---|---|
| < 300 élèves | ≈ 300 000 FCFA |
| 300 à 800 | ≈ 600 000 FCFA |
| > 800 | ≈ 900 000 FCFA |

Abonnement élève (avec le mobile/web, 2e semestre 2028) : ≈ 1 000 FCFA/mois ou 6 000 FCFA/an.

- Lancement : programme écoles pionnières, tarif fondateur (-50 % la 1re année) pour 5-10 écoles, contre retour et recommandation (D-017, D-019).
- Encaissement V1 : facture, virement ou Mobile Money + code d'activation.
- **Validation (D-026)** : entretiens de 5-10 directeurs ([fiche-entretien-directeur.pdf](fiche-entretien-directeur.pdf)) ; une tranche est maintenue si au moins 60 % des directeurs interrogés (6 sur 10) la jugent acceptable ou bon marché, sinon la grille est corrigée.

## 7. Stratégie commerciale (D-019)

- Cible : collèges privés de Yaoundé et Douala ; la démo s'adresse à l'enseignant de PCT.
- Prospection par démonstrations groupées (fédérations, animations pédagogiques, écoles pilotes hôtes), visites individuelles pour conclure.
- Pilote d'un trimestre sous convention : prix de 1re année fixé d'avance, objectifs chiffrés, passage automatique en payant.
- Leviers : « frais de laboratoire numérique » intégrés à la scolarité, remise sur contrat de 2-3 ans, caution d'inspecteurs pédagogiques, positionnement en complément de l'initiative MINESEC.
- Règle : le coût de signature d'une école reste < 1/3 de son revenu de 1re année. L'abonnement élève n'entre pas dans les prévisions.
- **Objectifs** : 20 collèges en démo groupée en juin 2027, 10 pilotes, au moins 6 écoles payantes en janvier 2028.

## 8. Cadre juridique et données (D-020, D-022)

- Structure : Trigenys (Trigenys Group), entreprise fondée par les deux cofondateurs, porte Virtual Learn et d'autres projets (D-027). D-020 prévoyait une SARLU (OHADA) via le CFCE avant juin 2027, financée par les premiers paiements des pilotes (D-022) : forme (SARL à deux associés), rattachement et calendrier à trancher (voir § 12).
- Prix affichés HT ; TVA 19,25 % au-delà du seuil ; aucune exonération supposée.
- Données personnelles (loi 2024/017) : le mode classe n'envoie aucune donnée élève (noms stockés sur les PC de l'école, licence vérifiée par identifiant d'école) ; l'école est responsable du traitement. Abonnement élève ouvert par le parent. Aucune donnée élève hors du Cameroun sans autorisation de l'APDP.
- À vérifier dès décembre 2026 : agrément MINESEC « prestataire de services informatiques ».
- Contrats : écoles vérifiées dans le répertoire MINESEC, paiement par trimestre d'avance, clause de résiliation ; CGV publiées ; cessions de droits de l'enseignant référent et des prestataires ; registre des licences 3D ; ni copie de manuels ni logos de marques réelles.
- Avant juin 2027 : consultation juridique ciblée sur les contrats. Après les premiers revenus : relecture complète par un juriste camerounais, marque OAPI (classes 9 et 41, ~600-800 k FCFA, après une recherche d'antériorité gratuite).

## 9. Organisation et budget

- **Équipe (D-023, D-024, D-027)** : deux cofondateurs. Le porteur développe seul le simulateur (~8 h/semaine) ; la cofondatrice prend tout le reste : relevé, démos, prospection, administratif, licences, installateur, site (~4 h/semaine).
- **Gouvernance (D-027)** : la cofondatrice est associée et co-décisionnaire. Toute décision importante est prise d'un commun accord ; elle apporte son avis et son expertise, teste, et valide tout livrable avant qu'il parte vers l'extérieur.
- **Appuis (D-022, D-023)** : une école partenaire de référence, dirigée par un proche du porteur, sert d'école de relevé, de test et de premier site pionnier ; son principal introduit l'enseignant PCT référent (associé, rémunéré à la performance sur les écoles qu'il apporte) et d'autres chefs d'établissement.
- **Budget (D-022)** : moins de 1 M FCFA avant les premiers revenus, dont ~300-400 k FCFA de déplacements, démos et consultation juridique ciblée. Outils et ressources gratuits (moteurs, Blender, modèles 3D CC0). Toute autre dépense attend les paiements des pilotes.

## 10. Planning (D-024)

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
| Concurrence (simulations MINESEC, EcoVirtual Lab) | Veille ; positionnement en complément ; fonctionnement hors ligne sur PC modestes |

## 12. Points encore ouverts

Attendus du terrain :
1. Résultat du relevé PC : confirmation de la configuration minimale (dont le couple CPU / GPU) et de l'exclusion de Windows 7.
2. Validation des expériences 6e-5e par l'enseignant référent ; place de la PCT en 6e-5e (matière « Sciences » ?).
3. Résultat des entretiens de prix : grille D-017 confirmée ou corrigée.
4. Agrément MINESEC requis ou non.

À trancher d'un commun accord par les cofondateurs :

5. Structure juridique : accord de la cofondatrice sur le principe d'un produit porté et facturé par Trigenys Group SARL, sans société dédiée ; ratification commune, constitution effective, calendrier et modalités juridiques à confirmer (D-020, D-022, D-027).
6. Supports de démonstration : répartition proposée ci-dessous, acceptée par la cofondatrice ; ratification commune restante.
7. Étude tarifaire : proposition A-03 acceptée par la cofondatrice, ratification commune et enquête terrain restantes.
8. Périmètre du POC minimal : maintien ou non du mode classe 2 PC et du test Android.
9. Nom du produit : Expertise Labs, candidat principal proposé (A-05) ; validation commune et vérifications d'antériorité restantes.

Prochaine étape : fiche détaillée de l'expérience E5 (base du POC), puis lancement du POC en janvier 2027.

## 13. Arbitrages préparatoires du 30 novembre 2026

Accord de la cofondatrice ; ces éléments ne remplacent pas les décisions D-001 à D-028 avant ratification conjointe.

- Structure : Virtual Learn est un produit de Trigenys Group SARL, sans entité dédiée. Constitution et capacité de contracter à vérifier avant le premier engagement commercial ; droits de propriété intellectuelle à formaliser. Aucun capital ou partage de parts n'est arrêté ici.
- Maquettes UX/UI haute fidélité et landing page : responsabilité du périmètre application/UX.
- Prototype visuel du laboratoire 3D et vidéo conceptuelle immersive : responsabilité du périmètre simulation/3D.
- Brochure commerciale : rédaction et réalisation communes.
- Validation des cinq supports par les deux cofondateurs avant diffusion ; indiquer clairement leur caractère conceptuel et ne pas les présenter comme un produit fonctionnel. Respecter la charte de communication et le protocole de prix sans annonce préalable du tarif.
- Expertise Labs est le candidat principal de naming ; l'arbitrage tarifaire proposé a reçu l'accord de la cofondatrice. Le périmètre POC élargi a reçu l'accord de la cofondatrice, sans ratification commune à ce stade.

- A-03 — Étude tarifaire : accord de la cofondatrice pour conserver la grille D-017 à titre d'hypothèse et proposer 15 établissements minimum (5 par tranche), objectif 30 (10 par tranche), Douala et Yaoundé, entretiens répartis entre les cofondateurs. Seuil indicatif de 60 % par tranche, arrondi au supérieur ; les réponses acceptables ou bon marché comptent. Distinguer intérêt, acceptabilité, intention d'achat et engagement concret. Échantillon exploratoire non représentatif ; réviser selon les résultats et la capacité terrain. Ratification commune requise avant modification de D-026 et du protocole officiel.

- A-05 — Naming : Expertise Labs est le candidat principal proposé pour remplacer le nom de travail Virtual Learn, avec la signature « by Trigenys ». Positionnement : laboratoire numérique de sciences expérimentales ; signature éditoriale proposée : « Comprendre par l’expérience. » Le nom associe maîtrise des compétences et pratique scientifique, convient à un public francophone et anglophone et permet une extension à d’autres disciplines. Le caractère courant des mots limite potentiellement la distinctivité ; la proximité de noms tiers, dont ExperLabs, nécessite une vérification. Avant adoption publique : accord des deux cofondateurs, recherche OAPI à l’identique et en similarité, OMPI (classes 9 et 41, 42 selon services), contrôle des domaines et identifiants, test de prononciation et de perception. Identifiants envisagés, non réservés : `expertiselabs.trigenys.com`, `expertiselabs.com`, `Trigenys/Expertise-Labs`, `expertise-labs`. Aucun changement du dépôt, des identifiants techniques ou de la communication externe avant ratification et vérifications. La disponibilité juridique et numérique n’est pas établie.
