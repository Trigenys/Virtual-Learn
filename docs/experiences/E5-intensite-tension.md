# Fiche d'expérience E5 — Intensité et tension au multimètre (4e)

Version 0.2 du 2026-12-03 · Statut : **brouillon, à valider** (enseignant référent pour le contenu, cofondatrice avant toute diffusion, D-027).
Rôle : spécification de l'expérience du POC (D-015, D-024) et de la version complète (mars-mai 2027). Rien n'est développé avant validation (D-001).

## 1. Identification

| Élément | Valeur |
|---|---|
| Niveau / matière | 4e, PCT, partie électricité (D-025) |
| Source programme | Progressions harmonisées PCT 2021-2022, liste des activités expérimentales 4e (à citer précisément par l'enseignant référent) |
| Durée d'une séance | 1 h à 1 h 30 (TP en groupes de 2-3 élèves par PC, D-013) |
| Prérequis | Circuit simple, schéma normalisé, sens conventionnel du courant |
| Démo de juin 2027 | Oui (E5 + E3, D-025) |

## 2. Objectifs pédagogiques

À la fin du TP, l'élève sait :
1. brancher un multimètre en **ampèremètre** (en série) et en **voltmètre** (en dérivation), sur les bonnes bornes ;
2. choisir le **calibre adapté** (le plus petit calibre supérieur à la valeur attendue) et réagir à un dépassement ;
3. lire une valeur avec son unité et interpréter un signe « − » (bornes inversées) ;
4. établir les lois : **unicité de l'intensité** et **additivité des tensions** en série ; **additivité des intensités** et **égalité des tensions** en dérivation ;
5. reconnaître qu'une mesure a une précision limitée (notice de l'appareil), sans calcul d'incertitude formel au collège *(à confirmer, § 9)*.

## 3. Matériel simulé

| Objet | Modèle de référence | Paramètres (données, modifiables) |
|---|---|---|
| Pile plate | 4,5 V | f.é.m. E = 4,5 V, résistance interne r = 1,0 Ω ; variante « pile usée » E = 4,2 V, r = 3 Ω |
| Interrupteur | à levier | ouvert / fermé |
| Lampes (×2) | 3,5 V – 0,2 A | caractéristique I(U) en table (§ 5.2), seuil de grillage |
| Résistors (×4) | 10 Ω, 47 Ω, 100 Ω, 220 Ω | valeur ± tolérance 5 % tirée une fois par résistor |
| Fils | rouge / noir | résistance nulle |
| Multimètre (×2) | type DT-830B, 3½ chiffres | § 4 |
| Notice du multimètre | page consultable | précisions par calibre |

Le matériel de référence (pile, lampe, modèle de multimètre) reflète ce qu'on trouve dans les collèges : **à confirmer par l'enseignant référent**.

## 4. Multimètre (modèle DT-830B, valeurs typiques à vérifier sur une notice réelle)

- **Bornes** : COM, VΩmA, 10A. **Sélecteur** : OFF, V⎓ (200 mV, 2 V, 20 V, 200 V, 600 V), A⎓ (200 µA, 2 mA, 20 mA, 200 mA, 10 A). Le POC se limite au continu.
- **Affichage** : 3½ chiffres (±1999 points), signe « − » si le courant entre par COM, **« 1 » à gauche** en cas de dépassement de calibre.
- **Résolutions** : 200 mV → 0,1 mV ; 2 V → 1 mV ; 20 V → 0,01 V ; 200 V → 0,1 V ; 600 V → 1 V ; 200 µA → 0,1 µA ; 2 mA → 1 µA ; 20 mA → 0,01 mA ; 200 mA → 0,1 mA ; 10 A → 0,01 A.
- **Résistance interne** : voltmètre 1 MΩ ; ampèremètre (shunt) 1 kΩ / 100 Ω / 10 Ω / 1 Ω / 0,01 Ω selon le calibre (200 µA → 10 A).
- **Précision** : V⎓ ±(0,5 % + 2 points) ; A⎓ ±(1 % + 2 points), 200 mA ±(1,2 % + 2 points), 10 A ±(2 % + 2 points).
- **Fusible** : 250 mA sur la borne VΩmA ; la borne 10A n'est pas protégée (comme l'appareil réel). Fusible grillé → l'appareil affiche 0 en ampèremètre jusqu'au remplacement (action « changer le fusible », comptée dans le compte rendu).
- **Erreur de mesure réaliste** : chaque multimètre reçoit, à sa création, un écart propre tiré dans les limites de la notice (graine fixée) ; le dernier chiffre peut fluctuer de ±1 point. Un mode « instrument idéal » sert aux tests.

## 5. Modèle scientifique (moteur séparé du rendu, D-015)

### 5.1 Résolution du circuit
- Circuit = graphe de bornes reliées par des dipôles. Résolution par **analyse nodale modifiée** en courant continu ; multimètres inclus comme dipôles (shunt en ampèremètre, 1 MΩ en voltmètre).
- Lampes non linéaires → itération de Newton amortie (pas de tension limité, comme les simulateurs de type SPICE ; convergence < 10⁻⁹ A, 50 itérations max). La table de la lampe étant linéaire par morceaux, Newton peut osciller entre deux segments : repli automatique par **dichotomie** quand une seule lampe est non linéaire (courbe croissante, convergence garantie), sinon par montée progressive de la tension de la pile. Message d'erreur interne seulement si le repli échoue ; jamais une valeur fausse affichée.
- Recalcul à chaque modification du circuit (branchement, interrupteur, calibre), pas à chaque image.
- Cas dégénérés gérés : branche ouverte (I = 0), court-circuit franc (r de la pile seule limite le courant), nœud flottant.

### 5.2 Lampe 3,5 V – 0,2 A (table indicative, à remplacer par une mesure réelle)

| U (V) | 0 | 0,1 | 0,5 | 1,0 | 2,0 | 3,0 | 3,5 | 4,5 |
|---|---|---|---|---|---|---|---|---|
| I (A) | 0 | 0,040 | 0,080 | 0,110 | 0,150 | 0,185 | 0,200 | 0,230 |

Interpolation linéaire par morceaux. Éclat proportionnel à P / P_nominale (0 sous ~5 %). Grille si P > 2 × P_nominale pendant plus de 0,5 s (état définitif, lampe à remplacer).

Points de fonctionnement avec cette table (pile 4,5 V, r = 1 Ω) : lampe seule 4,28 V / 223 mA (136 % de P_nominale, ne grille pas) ; lampe + 10 Ω 2,61 V / 171 mA (64 %, bien visible) ; lampe + 100 Ω 0,13 V / 43 mA (0,8 %, **lampe éteinte**). La lampe n'est donc jamais associée au résistor de 100 Ω.

### 5.3 Résultats identiques sur toutes les machines
Calcul en double précision, indépendant de la fréquence d'images et du niveau de qualité (D-012).

## 6. Déroulé du TP (version complète)

1. **Découverte** : bornes et sélecteur du multimètre, notice.
2. **Circuit série** pile + interrupteur + lampe + résistor 10 Ω (la lampe éclaire, § 5.2). Mesurer I en plusieurs points (avant, entre, après les dipôles) → unicité de l'intensité.
3. **Tensions en série** : U_pile, U_lampe, U_résistor → additivité.
4. **Calibre** : mesurer I sur 20 mA (dépassement), 200 mA (bon calibre, « 167.3 »), 10 A (« 0.17 », précision perdue) → règle du calibre adapté.
5. **Circuit en dérivation** : deux résistors (100 Ω et 220 Ω) en dérivation → additivité des intensités, égalité des tensions.
6. **Compte rendu** : tableau des mesures (valeur, unité, calibre), conclusions à compléter, auto-vérification avec tolérance (§ 7).

**Erreurs de manipulation simulées, sans pénalité bloquante** : ampèremètre en dérivation (fusible grillé), voltmètre en série (lampe éteinte, U ≈ U_pile), bornes inversées (signe −), mauvaise borne (10A au lieu de mA), dépassement de calibre, sélecteur sur OFF ou mauvaise fonction. Chaque erreur affiche une explication courte et figure dans le compte rendu.

## 7. Compte rendu et correction automatique

- L'élève saisit ses valeurs lues ; le simulateur connaît la valeur affichée au moment de la mesure.
- Valeur juste si elle correspond à l'affichage (± 1 point) avec la bonne unité.
- Conclusion juste si l'élève coche la bonne loi. Écart toléré entre somme et total : **somme des précisions de la notice** des lectures concernées (± (a % + n points) chacune), plus l'écart que le simulateur calcule pour les mêmes montages avec un instrument idéal (effet de l'appareil inséré dans le circuit). Un taux fixe de 2 % rejetterait des mesures correctes : jusqu'à 2,3 % d'écart possible sur T6 (tensions) et 3,3 % sur T7 (intensités).
- Export vers le poste enseignant (mode classe, D-013) ou par clé USB (mode de secours).

## 8. Tests scientifiques automatiques (D-001)

Paramètres : E = 4,5 V, r = 1 Ω, résistors exacts (tolérance désactivée), instrument idéal sauf mention.

| N° | Montage | Attendu |
|---|---|---|
| T1 | Série R = 100 Ω, sans appareil | I = 44,554 mA ; U_R = 4,4554 V |
| T2 | T1 + ampèremètre 200 mA (shunt 1 Ω) | I = 44,118 mA, affichage « 44.1 » |
| T3 | T1, ampèremètre sur 20 mA (shunt 10 Ω) | I = 40,54 mA, affichage « 1 » (dépassement) |
| T4 | T1, ampèremètre sur 10 A | affichage « 0.04 » |
| T5 | T2, bornes inversées | affichage « -44.1 » |
| T6 | Série 47 Ω + 100 Ω, voltmètre 20 V | U₁ « 1.43 », U₂ « 3.04 », U_pile « 4.47 » (somme vérifiée) |
| T7 | Dérivation 100 Ω // 220 Ω, sans appareil | I = 64,516 mA ; I₁ = 44,355 mA ; I₂ = 20,161 mA ; U = 4,4355 V |
| T8 | Ampèremètre 200 mA directement aux bornes de la pile | I = 2,25 A → fusible grillé, puis affichage 0 |
| T9 | Voltmètre (1 MΩ) en série avec R = 100 Ω | I ≈ 4,50 µA, affichage « 4.50 » sur 20 V |
| T10 | Série lampe seule | point de fonctionnement sur la table § 5.2 (résidu < 10⁻⁹ A) |
| T11 | Instrument réaliste, 1 000 tirages de graine | toutes les lectures dans la précision de la notice |
| T12 | Même circuit en qualité standard et élevée | résultats identiques au bit près |
| T13 | Série lampe + 10 Ω, sans appareil | I = 171,48 mA ; U_lampe = 2,614 V ; U_R = 1,715 V ; P = 64 % de P_nominale (éclat > 0) |
| T14 | T13 + ampèremètre sur 200 mA / 20 mA / 10 A | I = 167,25 mA, affichage « 167.3 » ; affichage « 1 » (dépassement) ; affichage « 0.17 » |
| T15 | T13, voltmètre 20 V | U_lampe « 2.61 », U_R « 1.71 », U_pile « 4.33 » (somme 4,32 : écart d'un point accepté, § 7) |
| T16 | Instrument réaliste, 1 000 tirages de graine, montages T6, T7, T15 | aucune série de lectures correctes rejetée par la vérification des lois (§ 7) |
| T17 | 1 000 circuits aléatoires du matériel E5 (0 à 2 lampes, résistors, interrupteur, court-circuits) | résidu < 10⁻⁹ A ou erreur interne explicite ; jamais de valeur fausse ; repli du § 5.1 exercé au moins une fois |

## 9. Points à valider par l'enseignant référent

1. Intitulé exact de l'activité dans les progressions 4e et place dans l'année (trimestre).
2. Matériel réellement utilisé en classe : pile 4,5 V, ampoules (tension/intensité), modèle de multimètre, présence de résistors au collège.
3. Lois attendues en 4e : les quatre lois du § 2 sont-elles toutes au programme de 4e (ou une partie en 5e/3e) ?
4. Place de la précision de mesure : simple lecture de la notice, ou formulation « valeur ± précision » attendue ?
5. Forme du compte rendu habituel (tableau, schéma à dessiner, questions).
6. Erreurs d'élèves les plus fréquentes à ajouter au § 6.
7. Circuit série avec lampe : lampe + résistor 10 Ω (cette version) ou deux lampes en série (156 mA, 48 % de P_nominale chacune) ? Un résistor de 10 Ω est-il disponible au collège ?

## 10. Périmètre du POC minimal (janv.-fév. 2027, D-024)

| Inclus | Exclu (version complète) |
|---|---|
| Série pile + interrupteur + lampe + 10 Ω ; résistor 100 Ω seul pour T1-T5 | Circuit en dérivation, 2e multimètre |
| 1 multimètre : V⎓ 2 V / 20 V, A⎓ 20 mA / 200 mA / 10 A, dépassement, signe −, fusible | Calibres µA et 600 V, notice consultable |
| Branchement des fils à la souris sur les bornes | Compte rendu, export, mode classe |
| Lampe qui éclaire selon la puissance | Variante pile usée, tolérance des résistors |
| Tests T1-T5, T8, T10, T12-T15, T17 | Autres tests |

Identique pour Babylon.js et Unity, mesuré selon les critères de D-015 (30 i/s sur le PC d'école le plus ancien, chargement < 15 s, 0 plantage sur 30 min, test à l'aveugle « labo ou jeu ? »). Mode classe 2 PC et test Android : selon la décision commune (point restant n° 4).

## 11. Description en données (illustration, D-015)

```yaml
id: E5
niveau: 4e
materiel:
  - { type: pile, id: P1, fem: 4.5, r_interne: 1.0 }
  - { type: interrupteur, id: K1 }
  - { type: lampe, id: L1, modele: lampe_3v5_0a2 }
  - { type: resistor, id: R1, valeur: 10, tolerance: 0.05 }
  - { type: multimetre, id: M1, modele: dt830b }
etapes:
  - { id: serie_intensite, consigne: txt.e5.etape2, mesures: [I_avant_L1, I_apres_L1] }
  - { id: serie_tensions, consigne: txt.e5.etape3, mesures: [U_P1, U_L1, U_R1], loi: additivite_tensions }
```

Les textes (`txt.*`) sont dans des fichiers de langue (D-021).

## 12. Historique

| Version | Date | Changements |
|---|---|---|
| 0.1 | 2026-11-29 | Première rédaction. |
| 0.2 | 2026-12-03 | Circuit série avec lampe : 10 Ω au lieu de 100 Ω (avec 100 Ω la lampe restait éteinte, 0,8 % de P_nominale) ; tolérance des lois calculée depuis la notice au lieu de 2 % fixes ; repli par dichotomie / montée progressive si Newton ne converge pas ; tests T13-T17 ; point 7 au § 9. Périmètre du POC ratifié par D-029. |
