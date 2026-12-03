# Fiche d'expérience E8 — Tests d'identification des ions (3e)

Version 0.1 du 2026-12-03 · Statut : **brouillon, à valider** (enseignant référent pour le contenu, cofondatrice avant toute diffusion, D-027).
Rôle : spécification de la **sonde de capacité E8** du POC élargi (D-029) et de la version complète. Rien n'est développé avant validation (D-001) ; la sonde n'est construite que dans le moteur retenu, après la comparaison sur E5 (D-029), et seulement si le temps le permet pour la démo (D-025).

## 1. Identification

| Élément | Valeur |
|---|---|
| Niveau / matière | 3e, PCT (classe d'examen, BEPC, D-025) |
| Source programme | *Progression annuelle de PCT 2021/2022, fiches simplifiées*, Inspection de pédagogie chargée de l'enseignement des sciences, section PCT (MINESEC), publiée sur sujetexa.com : p. 5, 3e, 1er trimestre, semaine 3, leçon 2 « Test d'identification des ions » (séance 3 anions, séance 4 cations, 1 h chacune) ; p. 11, « Liste des activités expérimentales en 3e », item 4 « Identification des ions Ca²⁺, Cl⁻, SO₄²⁻, Na⁺, K⁺, H₃O⁺, HO⁻ » (items voisins : 3, dissolution de composés ioniques ; 5, mesure du pH). **Version 2021-2022 : vérifier auprès du référent qu'elle est toujours en vigueur.** |
| Durée d'une séance | 2 × 1 h (anions puis cations), TP en groupes de 2-3 élèves par PC (D-013) |
| Prérequis | Leçon 1 (chlorure de sodium, ions), solution aqueuse, notion d'ion et de formule ionique |
| Démo de juin 2027 | Si le temps le permet (D-025) |

La liste des sept ions est **sourcée** (p. 11) ; elle répond à la réserve de la revue de cadrage n° 17. **Les réactifs et les observations ne figurent pas dans la source** : ce sont les tests usuels de l'enseignement secondaire, proposés ici comme hypothèse à valider (§ 9).

## 2. Objectifs pédagogiques

À la fin du TP, l'élève sait :
1. réaliser un **test d'identification** en ajoutant quelques gouttes d'un réactif à un prélèvement de solution ;
2. associer chaque ion du programme à son **réactif** et à l'**observation** attendue (précipité et couleur, couleur de flamme, couleur d'un indicateur) ;
3. écrire l'**équation de précipitation** correspondante (ex. Ag⁺ + Cl⁻ → AgCl) ;
4. distinguer **acide, neutre, basique** (H₃O⁺, HO⁻) avec le papier pH ou un indicateur coloré ;
5. **identifier les ions d'une solution inconnue** par une démarche (tests successifs, témoin, conclusion justifiée).

## 3. Matériel simulé

| Objet | Modèle de référence | Paramètres (données, modifiables) |
|---|---|---|
| Tubes à essais + porte-tubes | 15 mL | 6 tubes |
| Compte-gouttes | 1 goutte = 0,05 mL | volume de goutte |
| Pipette graduée / éprouvette 10 mL | prélèvement de 2 mL | |
| Solutions connues, 0,1 mol/L | NaCl, KCl, Na₂SO₄, CaCl₂, HCl, NaOH | concentrations |
| Eau de chaux | Ca(OH)₂ saturée | [Ca²⁺] = 0,0216 mol/L, pH 12,6 |
| Réactifs (hypothèse, § 9) | nitrate d'argent AgNO₃ 0,1 mol/L ; chlorure de baryum BaCl₂ 0,1 mol/L ; oxalate d'ammonium 0,1 mol/L ; soude NaOH 1 mol/L | concentrations |
| Fil de platine ou nichrome + bec Bunsen | test à la flamme | couleurs (§ 5.4) |
| Papier pH, bleu de bromothymol (BBT) | indicateurs | zones de virage (§ 5.5) |
| Eau distillée | rinçage, témoin | |
| Blouse, lunettes | équipements de protection | |

## 4. Instruments et observations

E8 n'a pas d'instrument à affichage : la mesure est une **observation qualitative** (limpide / trouble / précipité, couleur, couleur de flamme, teinte d'indicateur). Pour rester corrigeable automatiquement, chaque observation est un **état discret** calculé par le moteur (§ 5), puis rendu ; l'élève choisit son observation dans une liste fermée et sa conclusion dans une seconde liste.

Le papier pH est lu par comparaison avec une échelle de teintes (pH entier de 1 à 14) ; le BBT par trois teintes.

## 5. Modèle scientifique (moteur séparé du rendu, D-015)

### 5.1 Composition des tubes
Chaque tube contient une liste d'espèces dissoutes (quantités en mol) et un volume. Un ajout de gouttes additionne quantités et volumes ; les concentrations sont recalculées après chaque ajout. Aucun coefficient d'activité : concentrations analytiques, niveau 3e.

### 5.2 Précipitation (règles + produit de solubilité)
- Une table de **paires d'ions précipitables** porte, pour chaque sel : stœchiométrie, couleur, produit de solubilité apparent Ks.
- Après chaque ajout : Q = produit ionique (ex. [Ag⁺][Cl⁻], [Ca²⁺][HO⁻]²). Si Q > Ks, la quantité précipitée est résolue exactement (équation du 2nd degré pour un sel 1:1, dichotomie pour un sel 2:1), les ions restants sont mis à jour.
- **Observation** selon Q/Ks avant précipitation : ≤ 1 → limpide ; 1 à 10 → trouble léger ; > 10 → précipité net (seuils paramétrables, à valider).
- Valeurs de travail : Ks apparents dérivés des solubilités à 25 °C (sel 1:1 : Ks = s², sel 2:1 : Ks = 4 s³, s en mol/L). **À reporter avec leur source (table de référence, ex. CRC Handbook) dans le pack de données avant implémentation.**

| Sel | Couleur | Solubilité de travail (g/L, 25 °C) | Ks apparent |
|---|---|---|---|
| AgCl | blanc, noircit à la lumière | 0,0019 | 1,76 × 10⁻¹⁰ |
| BaSO₄ | blanc | 0,0025 | 1,15 × 10⁻¹⁰ |
| CaC₂O₄ (oxalate de calcium) | blanc | 0,0067 | 2,74 × 10⁻⁹ |
| Ca(OH)₂ | blanc | 1,6 | 4,03 × 10⁻⁵ |
| Ag₂SO₄ | blanc | 8,3 | 7,55 × 10⁻⁵ |
| CaSO₄ | blanc | 2,0 | 2,16 × 10⁻⁴ |
| Ag₂O (« AgOH ») | brun | 0,013 | 1,26 × 10⁻⁸ (exprimé en [Ag⁺][HO⁻]) |

Les sels de sodium, de potassium, les nitrates et les chlorures (sauf AgCl) sont traités comme solubles : pas de précipité.

### 5.3 Noircissement de AgCl
Un précipité de AgCl exposé à la lumière passe du blanc au gris violacé ; la durée est accélérée (paramètre, 30 s par défaut) et présentée comme telle.

### 5.4 Test à la flamme
Couleur dominante par cation : Na⁺ jaune-orangé ; K⁺ violet pâle ; Ca²⁺ rouge brique ; aucune couleur pour l'eau distillée. La couleur du sodium **masque** celle du potassium dans un mélange (le verre de cobalt est une extension, § 10). Fil non nettoyé : la couleur du test précédent persiste (erreur simulée).

### 5.5 pH et indicateurs
- pH calculé pour un acide fort et une base forte : pH = −log[H₃O⁺] ou 14 + log[HO⁻] ; solutions salines neutres → 7 ; eau de chaux selon [HO⁻] = 2 × 0,0216.
- Papier pH : teinte de l'entier le plus proche. BBT : jaune si pH < 6,0 ; vert de 6,0 à 7,6 ; bleu au-delà.

### 5.6 Résultats identiques sur toutes les machines
Calculs en double précision, sans aléa ni dépendance au rendu (D-012).

## 6. Déroulé du TP (version complète)

**Séance 1, anions** :
1. Consignes de sécurité (lunettes, blouse, nitrate d'argent tachant, ne pas goûter, ne pas pipeter à la bouche) ; affichées et rappelées avant le premier ajout.
2. **Cl⁻** : 2 mL de NaCl + 3 gouttes de AgNO₃ → précipité blanc qui noircit à la lumière ; témoin avec l'eau distillée (rien).
3. **SO₄²⁻** : 2 mL de Na₂SO₄ + 3 gouttes de BaCl₂ → précipité blanc.
4. **HO⁻ et H₃O⁺** : papier pH et BBT sur HCl, NaOH, NaCl.
5. Équations de précipitation à compléter.

**Séance 2, cations** :
6. **Ca²⁺** : 2 mL de CaCl₂ + 3 gouttes d'oxalate d'ammonium → précipité blanc ; variante soude (5 gouttes de NaOH 1 mol/L → précipité blanc, § 9).
7. **Na⁺, K⁺, Ca²⁺** : test à la flamme sur NaCl, KCl, CaCl₂.
8. **Solution inconnue** (tirée dans une liste de données) : l'élève choisit ses tests, conclut, justifie.
9. **Compte rendu** : tableau ion / réactif / observation / équation, conclusion sur l'inconnue (§ 7).

**Erreurs de manipulation simulées, sans pénalité bloquante** : tube non rincé (ions du test précédent présents, faux positif possible), réactif ajouté en trop grand excès, soude trop diluée pour Ca²⁺ (limpide), eau de chaux confondue avec une solution chlorurée (précipité brun d'Ag₂O avec AgNO₃, pas un test de Cl⁻), fil de flamme non nettoyé, oubli des lunettes (rappel, pas de blocage). Chaque erreur affiche une explication courte et figure dans le compte rendu.

## 7. Compte rendu et correction automatique

- Observation juste si l'élève choisit l'état calculé par le moteur pour **son** tube (y compris s'il s'est trompé de manipulation : l'observation est jugée sur ce qu'il a fait, la conclusion sur la démarche).
- Conclusion juste si l'ion désigné est cohérent avec les observations faites ; pour l'inconnue, la conclusion doit s'appuyer sur au moins un test positif par ion annoncé.
- Équations vérifiées par comparaison avec une liste d'écritures acceptées (ordre des réactifs, flèche).
- Export vers le poste enseignant (mode classe, D-013) ou par clé USB (mode de secours).

## 8. Tests scientifiques automatiques (D-001)

Paramètres : 2,00 mL de solution à 0,1 mol/L, réactif à 0,1 mol/L, 3 gouttes de 0,05 mL (volume total 2,15 mL ; [ion de la solution] = 0,09302 mol/L ; [ion du réactif] = 0,006977 mol/L), sauf mention.

| N° | Montage | Attendu |
|---|---|---|
| T1 | NaCl + AgNO₃ | Q = 6,49 × 10⁻⁴, Q/Ks ≈ 3,7 × 10⁶ → précipité net blanc ; AgCl formé ≈ 1,5 × 10⁻⁵ mol ; [Ag⁺] restant ≈ 2,0 × 10⁻⁹ mol/L |
| T2 | Na₂SO₄ + AgNO₃ (3 gouttes) | Q/Ks ≈ 0,06 → limpide (pas de faux positif Cl⁻) |
| T3 | Na₂SO₄ + AgNO₃ (2 mL + 2 mL) | Q = 1,25 × 10⁻⁴, Q/Ks ≈ 1,7 → trouble léger |
| T4 | Na₂SO₄ + BaCl₂ | Q/Ks ≈ 5,7 × 10⁶ → précipité net blanc |
| T5 | CaCl₂ + oxalate d'ammonium | Q/Ks ≈ 2,4 × 10⁵ → précipité net blanc |
| T6 | CaCl₂ + NaOH 1 mol/L, 5 gouttes | Q ≈ 1,10 × 10⁻³, Q/Ks ≈ 27 → précipité net |
| T7 | CaCl₂ + NaOH 1 mol/L, 3 gouttes | Q/Ks ≈ 11 → au seuil (net) ; documente la sensibilité au nombre de gouttes |
| T8 | CaCl₂ + NaOH 0,1 mol/L, 3 gouttes | Q/Ks ≈ 0,11 → limpide |
| T9 | Eau de chaux saturée + AgNO₃ | Q/Ks ≈ 2,2 × 10⁴ pour Ag₂O → précipité brun, aucun AgCl |
| T10 | NaCl + BaCl₂ ; KCl + oxalate | limpide (pas de faux positif) |
| T11 | pH : HCl 0,1 ; HCl 0,01 ; NaCl ; NaOH 0,1 ; eau de chaux | 1,0 ; 2,0 ; 7,0 ; 13,0 ; 12,6 ; BBT jaune, jaune, vert, bleu, bleu |
| T12 | Flamme : NaCl, KCl, CaCl₂, mélange NaCl + KCl, eau | jaune-orangé ; violet ; rouge brique ; jaune-orangé (K masqué) ; aucune |
| T13 | Conservation : tout mélange de T1-T10 | quantités de chaque élément conservées à 10⁻¹² mol près ; Q ≤ Ks × (1 + 10⁻⁹) après résolution |
| T14 | Ajouts goutte à goutte contre ajout en une fois (même total) | état final identique à 10⁻¹² près |
| T15 | Même scène en qualité standard et élevée | résultats identiques au bit près |

## 9. Points à valider par l'enseignant référent

1. La progression 2021-2022 est-elle toujours en vigueur pour la 3e ? Les sept ions du programme sont-ils bien Ca²⁺, Cl⁻, SO₄²⁻, Na⁺, K⁺, H₃O⁺, HO⁻ ?
2. **Réactifs attendus** pour chaque ion et concentrations usuelles en classe (AgNO₃, BaCl₂, oxalate d'ammonium, soude).
3. Test de Ca²⁺ : oxalate d'ammonium, soude (avec quelle concentration), ou les deux ?
4. Test à la flamme : pratiqué en classe ou seulement décrit ? Verre de cobalt connu ?
5. Indicateur attendu pour H₃O⁺ / HO⁻ : papier pH, BBT, hélianthine, phénolphtaléine ?
6. Couleurs et observations exactes attendues dans les copies (ex. « précipité blanc qui noircit à la lumière »).
7. Règles de sécurité affichées dans les salles de TP et produits interdits aux élèves.
8. Forme du compte rendu habituel, erreurs d'élèves fréquentes, place des équations au BEPC.

## 10. Sonde de capacité du POC (D-029) et version complète

La sonde n'est **pas** un TP complet : elle vérifie que le moteur retenu après E5 porte un **moteur de réactions à règles** (chimie, état discret observé) et un rendu de liquides colorés et troubles, en réutilisant les capacités d'E3.

| Sonde E8 (POC) | Version complète |
|---|---|
| 3 solutions : NaCl, Na₂SO₄, CaCl₂ ; eau distillée | KCl, HCl, NaOH, eau de chaux, inconnues |
| Réactifs : AgNO₃, BaCl₂, oxalate d'ammonium | Soude pour Ca²⁺, BBT |
| Précipité (trouble, couleur), noircissement AgCl | Erreurs simulées (rinçage, excès) |
| Flamme Na⁺ ; papier pH sur HCl et NaOH | Flamme K⁺, Ca²⁺ ; masquage ; compte rendu, équations, export |
| Tests T1, T2, T4, T5, T10, T11 (partiel), T13-T15 | Autres tests |

**Capacités réutilisées** : liquides en récipient et transferts (prélèvement, versement, gouttes) d'E3 ; graine, déterminisme et textes en fichiers de langue d'E5 (D-021). **Nouvelles capacités** : moteur de réactions à règles (table de paires, Ks, résolution exacte), rendu de turbidité et de couleur, flamme, indicateurs colorés ; réutilisables par E4 (combustions) et E9 (si confirmée). **Mesures de la sonde** (catalogue de patterns) : temps de développement, part de capacités réellement réutilisées depuis E3, nombre de règles ajoutées en données seulement, i/s sur le PC d'école le plus ancien avec 6 tubes et une flamme.

## 11. Description en données (illustration, D-015)

```yaml
id: E8
niveau: 3e
materiel:
  - { type: tube, id: T1, volume_max_ml: 15 }
  - { type: solution, id: NACL, especes: { Na+: 0.1, Cl-: 0.1 } }
  - { type: reactif, id: AGNO3, especes: { Ag+: 0.1, NO3-: 0.1 }, goutte_ml: 0.05 }
regles:
  - { sel: AgCl, ions: { Ag+: 1, Cl-: 1 }, ks: 1.76e-10, couleur: blanc, lumiere: noircit }
  - { sel: BaSO4, ions: { Ba2+: 1, SO4_2-: 1 }, ks: 1.15e-10, couleur: blanc }
etapes:
  - { id: chlorure, consigne: txt.e8.etape2, actions: [prelever: { NACL: 2.0 }, gouttes: { AGNO3: 3 }], observation: liste_fermee }
```

Les textes (`txt.*`) sont dans des fichiers de langue (D-021). Ajouter un ion ou un réactif = ajouter une règle en données, sans code.

## 12. Historique

| Version | Date | Changements |
|---|---|---|
| 0.1 | 2026-12-03 | Première rédaction (VL-S11, sonde D-029) ; ions sourcés (progressions PCT 2021-2022, p. 5 et 11), réactifs en hypothèse. |
