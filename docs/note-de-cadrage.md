# Note de cadrage — Virtual Learn

Version 1.0 · 2026-11-29 · Synthèse des décisions D-001 à D-026 (`docs/DECISIONS.md` fait foi en cas d'écart).

## 1. Objet

Virtual Learn est un laboratoire virtuel de sciences expérimentales pour le secondaire camerounais (sous-système francophone, programmes MINESEC). Il permet de réaliser en classe, sur les PC existants des établissements, les travaux pratiques du programme sans matériel ni réactifs.

- **Clients** : établissements (collèges privés en priorité), qui paient une licence annuelle ; élèves indépendants en offre secondaire (D-002 à D-005).
- **Promesse** : un labo fluide et réaliste sur des PC modestes, utilisable sans internet, aligné sur les activités expérimentales officielles (D-007, D-012).

## 2. Périmètre de la V1

| Inclus | Exclu de la V1 |
|---|---|
| PCT, collège complet (6e à 3e) | SVT (2029), lycée |
| 10 expériences (2 / 2 / 3 / 3 par niveau) | Mobile et web (2e semestre 2028) |
| Version PC Windows, hors ligne | Paiement en ligne élèves |
| Mode classe en réseau local (complet en oct. 2027, D-024) | Sous-système anglophone (après SVT) |
| Compte rendu de TP, tableau de bord enseignant | Devoirs à la maison, suivi parents |

Logiciel traduisible dès le départ (textes dans des fichiers de langue) (D-011, D-021).

## 3. Les 10 expériences (D-025)

| Niveau | Expérience |
|---|---|
| 6e *(à confirmer)* | E1 Changements d'état (températures de fusion et d'ébullition) · E2 Circuit simple (conducteurs / isolants) |
| 5e *(à confirmer)* | E3 Masse volumique (balance + éprouvette) · E4 Combustions du carbone et du fer (eau de chaux) |
| 4e | E5 Intensité et tension au multimètre (expérience du POC) · E6 Résistance, loi d'Ohm · E7 Poids au dynamomètre, poussée d'Archimède |
| 3e (BEPC) | E8 Tests d'identification des ions · E9 pH, réaction acide-base · E10 Installation domestique (simple allumage, va-et-vient) |

- Démo de juin 2027 : E5 + E3, et E8 si le temps le permet.
- 4e-3e issues des progressions harmonisées PCT 2021-2022 ; 6e-5e à valider avec l'enseignant référent (fiche `avis-enseignant-experiences`), sans changer la répartition.
- Chaque expérience fait l'objet d'une fiche validée avant tout développement (D-001).

## 4. Exigences produit

**Matériel cible (D-012)** : Windows 10 64 bits, double cœur ~2014, 4 Go de RAM, GPU intégré Intel HD 4000, écran 1366×768. 30 images/s en expérience, installation < 2 Go, fonctionnement hors ligne. Deux niveaux de qualité automatiques, résultats scientifiques identiques. Windows 7 non supporté, sous réserve du relevé terrain (`fiche-releve-pc.md`).

**Mode classe LAN (D-013)** : chaque PC élève calcule sa propre expérience ; le poste enseignant pilote (lancer le TP, bloquer les écrans, suivre l'avancement, projeter, ramasser les comptes rendus). Groupes de 2-3 élèves par PC. Découverte automatique du poste enseignant, aucun internet requis. Secours sans réseau : PC autonomes, comptes rendus par clé USB.

**Mobile / web, après la V1 (D-014)** : calcul local, pas de streaming ; Android 8+ et 3 Go de RAM ; expériences téléchargées une à une (~20-50 Mo), utilisables hors ligne.

## 5. Choix technique (D-015)

- **POC comparatif Babylon.js / Unity** sur l'expérience E5 (circuit + multimètre + incertitude), mode classe sur 2 PC, test sur Android bas de gamme.
- **Critères**, mesurés sur le PC d'école le plus ancien : 30 i/s, chargement < 15 s, installation < 2 Go, aucun plantage en 30 min ; test à l'aveugle « labo ou jeu ? » auprès de 3-5 enseignants ; temps de développement réel.
- **Règle** : à résultats proches, Babylon.js ; Unity s'il est nettement plus réaliste ou fluide. Godot écarté.
- **Architecture imposée** : moteur scientifique séparé du rendu et couvert par des tests automatiques ; expériences décrites en données ; packs téléchargeables.
- **Outils** : Blender piloté par script / MCP for Blender ; Unity en mode batch + scripts éditeur, MCP for Unity si Unity est retenu.

## 6. Offre et tarifs

**Différenciation (D-016)** : tout ce qui sert à faire cours est réservé à la licence établissement (mode classe, tableau de bord et export des notes, installation multi-PC, rendu PC complet, comptes élèves pour la maison). L'abonnement élève couvre la révision individuelle : un compte, un appareil, rendu allégé.

**Grille provisoire (D-017)**, pack PCT collège, forfait annuel HT :

| Effectif | Prix annuel |
|---|---|
| < 300 élèves | ≈ 300 000 FCFA |
| 300 à 800 | ≈ 600 000 FCFA |
| > 800 | ≈ 900 000 FCFA |
| Abonnement élève | ≈ 1 000 FCFA/mois ou 6 000 FCFA/an |

- Lancement : -50 % la 1re année pour 5-10 écoles pilotes, contre retour et recommandation.
- Encaissement V1 : facture, virement ou Mobile Money + code d'activation.
- **Validation (D-026)** : entretiens de 5-10 directeurs (`fiche-entretien-directeur`) ; une tranche est maintenue si au moins 60 % des directeurs interrogés (6 sur 10) la jugent acceptable, sinon la grille est corrigée.

## 7. Stratégie commerciale (D-019)

- Cible : collèges privés de Yaoundé et Douala ; la démo s'adresse à l'enseignant de PCT.
- Prospection par démonstrations groupées (fédérations, animations pédagogiques, écoles pilotes hôtes), visites individuelles pour conclure.
- Pilote d'un trimestre sous convention : prix de 1re année fixé d'avance, objectifs chiffrés, passage automatique en payant.
- Leviers : « frais de labo virtuel » intégrés à la scolarité, remise sur contrat de 2-3 ans, caution d'inspecteurs pédagogiques, positionnement en complément de l'initiative MINESEC.
- Règle : le coût de signature d'une école reste < 1/3 de son revenu de 1re année. L'abonnement élève n'entre pas dans les prévisions.
- **Objectifs** : 20 collèges en démo groupée en juin 2027, 10 pilotes, au moins 6 écoles payantes en janvier 2028.

## 8. Cadre juridique et données (D-020)

- SARLU (OHADA) créée via le CFCE avant juin 2027, financée par les premiers paiements.
- Prix affichés HT ; TVA 19,25 % au-delà du seuil ; aucune exonération supposée.
- Données personnelles (loi 2024/017) : le mode classe n'envoie aucune donnée élève (noms stockés sur les PC de l'école, licence vérifiée par identifiant d'école) ; l'école est responsable du traitement. Abonnement élève ouvert par le parent. Aucune donnée élève hors du Cameroun sans autorisation de l'APDP.
- À vérifier dès décembre 2026 : agrément MINESEC « prestataire de services informatiques ».
- Contrats : écoles vérifiées dans le répertoire MINESEC, paiement par trimestre d'avance, clause de résiliation ; CGV publiées ; cessions de droits de l'enseignant référent et des prestataires ; registre des licences 3D ; ni copie de manuels ni logos de marques réelles.
- Marque OAPI (classes 9 et 41) et relecture complète par un juriste : après les premiers revenus.

## 9. Organisation et budget

- **Équipe (D-023)** : le porteur développe le simulateur (~8 h/semaine) ; le second développeur prend tout le reste : relevé, démos, prospection, administratif, licences, installateur, site (~4 h/semaine).
- **Appuis** : une école dirigée par un proche du porteur sert d'école de relevé, de test et de pilote ; son principal introduit l'enseignant PCT référent (rémunéré par commission) et d'autres chefs d'établissement.
- **Budget (D-022)** : moins de 1 M FCFA avant les premiers revenus, dont ~300-400 k FCFA de déplacements, démos et consultation juridique ciblée. Outils et ressources gratuits (moteurs, Blender, modèles 3D CC0). Toute autre dépense attend les paiements des pilotes.

## 10. Planning (D-024)

| Période | Livrable |
|---|---|
| Déc. 2026 | Relevé PC (3-5 écoles), test des prix, validation des expériences, agrément MINESEC vérifié |
| Janv. → fév. 2027 | POC Babylon.js / Unity ; **décision moteur fin février** |
| Mars → mai 2027 | Socle (moteur scientifique, rendu, compte rendu) + 2 expériences ; **démo prête fin mai** (2-3 expériences + projection) |
| Juin 2027 | Démos groupées, pilote à l'école d'appui, SARLU |
| Juil. → août 2027 | Expériences 3-4, licences, installateur |
| **Sept. 2027** | **Lancement V1** avec 4-5 expériences |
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
| Pilotes gratuits non convertis | Pilote à -50 % sous convention, passage automatique en payant |
| Non-conformité réglementaire (données, agrément) | Aucune donnée élève hors des écoles en V1 ; vérification de l'agrément en décembre 2026 ; relecture juridique avant juin 2027 |
| Concurrence (simulations MINESEC, EcoVirtual Lab) | Veille ; positionnement en complément ; fonctionnement hors ligne sur PC modestes |

## 12. Points encore ouverts (tous attendus du terrain)

1. Résultat du relevé PC : confirmation de la configuration minimale et de l'exclusion de Windows 7.
2. Validation des expériences 6e-5e par l'enseignant référent ; place de la PCT dans le programme de 6e-5e (matière « Sciences » ?).
3. Résultat des entretiens de prix : grille D-017 confirmée ou corrigée.
4. Agrément MINESEC requis ou non.

Prochaine étape après la note : fiche détaillée de l'expérience E5 (base du POC), puis lancement du POC en janvier 2027.
