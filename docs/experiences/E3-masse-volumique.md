# Fiche d'expérience E3 — Masse volumique (balance + éprouvette, 5e)

Version 0.1 du 2026-12-03 · Statut : **brouillon, à valider** (enseignant référent pour le contenu, cofondatrice avant toute diffusion, D-027).
Rôle : spécification de la **sonde de capacité E3** du POC élargi (D-029) et de la version complète. Rien n'est développé avant validation (D-001) ; la sonde n'est construite que dans le moteur retenu, après la comparaison sur E5 (D-029).

## 1. Identification

| Élément | Valeur |
|---|---|
| Niveau / matière | 5e, PCT (D-025, **niveau à confirmer**) |
| Source programme | Aucune source officielle trouvée pour la 5e : les progressions harmonisées PCT 2021-2022 (sujetexa.com) ne couvrent que la 4e et la 3e au collège, et la masse volumique n'apparaît dans aucune de leurs listes d'activités expérimentales. Place dans le programme à fournir par l'enseignant référent (§ 9). |
| Durée d'une séance | 1 h (TP en groupes de 2-3 élèves par PC, D-013) |
| Prérequis | Masse et unités (g, kg), volume et unités (mL, L, cm³), lecture d'une graduation |
| Démo de juin 2027 | Oui (E5 + E3, D-025) |

## 2. Objectifs pédagogiques

À la fin du TP, l'élève sait :
1. mesurer une **masse** à la balance (tare, lecture, unité) ;
2. mesurer un **volume de liquide** à l'éprouvette graduée (œil au niveau du **bas du ménisque**) ;
3. mesurer le **volume d'un solide** par déplacement d'eau (V₂ − V₁) ;
4. calculer une **masse volumique** ρ = m / V en g/cm³ (et g/mL), *conversion en kg/m³ à confirmer (§ 9)* ;
5. **identifier un matériau** en comparant ρ à un tableau, et relier « flotte / coule » à la comparaison avec l'eau.

## 3. Matériel simulé

| Objet | Modèle de référence | Paramètres (données, modifiables) |
|---|---|---|
| Balance électronique | portée 600 g, résolution 0,1 g | § 4 |
| Éprouvettes graduées | 100 mL (graduée tous les 1 mL), 250 mL (tous les 2 mL) | masse à vide 120,0 g / 180,0 g ; capacité totale 115 mL / 280 mL |
| Bécher | 250 mL | réserve de liquide, versement contrôlé |
| Liquides | eau, huile végétale | ρ à 25 °C : eau 0,997 g/mL, huile 0,92 g/mL (valeur indicative) |
| Solides réguliers | cylindres de 20,0 cm³ | aluminium 2,70 ; fer 7,87 ; cuivre 8,96 g/cm³ |
| Solide irrégulier | caillou | V = 15,0 cm³, ρ = 2,60 g/cm³ (indicatif) |
| Solide flottant | cube de bois | V = 20,0 cm³, ρ = 0,60 g/cm³ (indicatif) |
| Tige fine | pour enfoncer un solide flottant | volume négligeable |
| Tableau des masses volumiques | page consultable | valeurs de référence (données) |

Le matériel réel des collèges (balance électronique ou Roberval avec masses marquées, contenance des éprouvettes) est **à confirmer par l'enseignant référent**. Les masses volumiques des matériaux et liquides sont des valeurs de tables usuelles, à reporter avec leur source dans le pack de données avant implémentation.

## 4. Balance (valeurs typiques à vérifier sur une notice réelle)

- **Affichage** : grammes, 1 décimale ; touche **TARE** (remise à zéro avec le récipient posé) ; « Err » au-delà de la portée (600 g), sans dommage.
- **Arrondi** : au 0,1 g le plus proche ; le dernier chiffre peut fluctuer de ±1 point pendant 1 s après la pose, puis se stabilise (indicateur « stable »).
- **Précision** : ±0,1 g (1 point) ; mode « instrument idéal » pour les tests.
- **Erreur de mesure réaliste** : écart propre tiré une fois par balance dans la précision de la notice (graine fixée), comme le multimètre d'E5.

## 5. Modèle scientifique (moteur séparé du rendu, D-015)

### 5.1 Grandeurs et lois
- Chaque objet porte une masse m et un volume V (ρ = m / V), chaque liquide une masse volumique ρ_L. Aucune résolution itérative : calculs directs en double précision.
- **Niveau dans l'éprouvette** : V_lu = V_liquide + V_immergé des objets présents. Objet qui coule (ρ > ρ_L) : V_immergé = V. Objet qui flotte (ρ < ρ_L) : V_immergé = m / ρ_L (équilibre, poussée d'Archimède, capacité réutilisable par E7). Objet enfoncé par la tige : V_immergé = V.
- **Masse sur la balance** : somme des masses posées (récipient + liquide + objets), moins la tare.
- **Débordement** : si V_lu dépasse la capacité totale, le surplus est perdu (liquide renversé, signalé) ; au-delà de la dernière graduation, lecture impossible (message).

### 5.2 Lecture de l'éprouvette
- Le niveau est affiché avec un **ménisque** concave (eau, huile) ; la lecture correcte se fait au bas du ménisque, l'œil à sa hauteur.
- **Parallaxe** : œil au-dessus du niveau → lecture trop grande ; œil en dessous → lecture trop petite. Le rendu le montre ; le simulateur connaît la valeur vraie.
- L'élève saisit sa lecture à la graduation près (1 mL sur l'éprouvette de 100 mL) ; une demi-graduation est acceptée.

### 5.3 Résultats identiques sur toutes les machines
Calcul en double précision, indépendant de la fréquence d'images et du niveau de qualité (D-012).

## 6. Déroulé du TP (version complète)

1. **Découverte** : balance (tare, portée), éprouvette (graduation, ménisque), consignes.
2. **Masse volumique de l'eau** : peser l'éprouvette vide, y verser 50 mL d'eau, peser à nouveau → m = différence, ρ = m / V ≈ 1 g/mL. Variante : tare avec l'éprouvette posée.
3. **Masse volumique de l'huile** : même méthode ; comparer à l'eau.
4. **Solide régulier** (cylindre inconnu parmi aluminium / fer / cuivre) : masse à la balance, volume par déplacement (50 → 70 mL) → ρ → identification au tableau.
5. **Solide irrégulier** (caillou) : même méthode ; constater que le calcul géométrique est impossible.
6. **Solide qui flotte** (bois) : constater qu'il flotte, que le déplacement simple sous-estime V, puis l'enfoncer avec la tige → ρ < 1 g/cm³ ; relier flotte / coule à ρ.
7. **Compte rendu** : tableau (m, V₁, V₂, V, ρ, matériau), conclusions à compléter, auto-vérification (§ 7).

**Erreurs de manipulation simulées, sans pénalité bloquante** : oubli de la tare ou masse de l'éprouvette non retranchée, lecture au haut du ménisque, œil mal placé (parallaxe), solide lâché trop vite (éclaboussure : une goutte sort, volume faussé, signalé), éprouvette trop petite (débordement), dépassement de la portée de la balance, bois non enfoncé. Chaque erreur affiche une explication courte et figure dans le compte rendu.

## 7. Compte rendu et correction automatique

- L'élève saisit ses lectures ; le simulateur connaît la valeur affichée (balance) et le niveau vrai (éprouvette) au moment de la mesure.
- Lecture de balance juste si elle correspond à l'affichage (± 1 point) ; lecture d'éprouvette juste à une demi-graduation près.
- ρ calculée juste si elle est cohérente avec **les lectures de l'élève** (calcul refait à 1 % près), et ρ jugée exacte si elle tombe dans l'intervalle obtenu en propageant les tolérances : m ± 0,1 g, V = V₂ − V₁ ± 1 mL (deux lectures à ± 0,5 mL). Exemple : aluminium, m = 54,0 ± 0,1 g, V = 20 ± 1 cm³ → ρ ∈ [2,57 ; 2,85] g/cm³.
- Identification juste si l'élève choisit le matériau du tableau le plus proche de sa ρ ; les volumes d'échantillons (20 cm³) séparent fer (7,49-8,29) et cuivre (8,53-9,44) malgré la tolérance.
- Export vers le poste enseignant (mode classe, D-013) ou par clé USB (mode de secours).

## 8. Tests scientifiques automatiques (D-001)

Paramètres : ρ_eau = 0,99705 g/mL (25 °C), instrument idéal sauf mention, valeurs exactes du § 3.

| N° | Montage | Attendu |
|---|---|---|
| T1 | 50,0 mL d'eau, balance tarée avec l'éprouvette | m = 49,8525 g, affichage « 49.9 » |
| T2 | Éprouvette 100 mL + 50,0 mL d'eau, sans tare | affichage « 169.9 » |
| T3 | 50,0 mL d'huile, tare | affichage « 46.0 » |
| T4 | Cylindre d'aluminium dans 50,0 mL d'eau | niveau 70,0 mL ; masse « 54.0 » ; ρ = 2,70 g/cm³ |
| T5 | Cylindres de fer et de cuivre | masses « 157.4 » et « 179.2 » ; niveau 70,0 mL |
| T6 | Caillou dans 50,0 mL d'eau | niveau 65,0 mL ; masse « 39.0 » ; ρ = 2,60 g/cm³ |
| T7 | Bois posé dans 50,0 mL d'eau | flotte ; V_immergé = 12,0355 cm³ ; niveau 62,04 mL (lecture « 62 ») |
| T8 | T7 enfoncé avec la tige | niveau 70,0 mL ; ρ = 0,60 g/cm³ |
| T9 | 90,0 mL d'eau + cylindre de 20 cm³, éprouvette 100 mL (capacité 115 mL) | niveau 110 mL au-delà de la graduation → lecture impossible, pas de débordement |
| T10 | 100,0 mL d'eau + cylindre de 20 cm³ | 5 mL renversés, niveau 115 mL, débordement signalé |
| T11 | Balance : 650 g posés | affichage « Err », aucune valeur fausse |
| T12 | Instrument réaliste, 1 000 tirages de graine | toutes les lectures dans la précision de la notice |
| T13 | Sonde de tolérance : lectures extrêmes acceptées (V ± 1 mL, m ± 0,1 g) pour les 5 solides | ρ dans l'intervalle du § 7 ; identification correcte pour les trois métaux |
| T14 | Même scène en qualité standard et élevée | résultats identiques au bit près |
| T15 | Lecture apparente : œil 2 cm au-dessus puis au-dessous du ménisque | apparente > vraie puis apparente < vraie ; valeur vraie inchangée |

## 9. Points à valider par l'enseignant référent

1. La masse volumique est-elle bien au programme de **5e** (sinon quel niveau) ? Intitulé exact et trimestre.
2. Matériel réel : balance électronique ou Roberval (masses marquées) ; résolution ; éprouvettes disponibles (50, 100, 250 mL).
3. Unités attendues : g/cm³ et g/mL seulement, ou aussi kg/m³ et g/L ?
4. La notion « flotte si ρ < ρ_eau » est-elle attendue en 5e ou réservée à E7 (4e, Archimède) ?
5. Méthode du solide flottant (tige ou lest) : à garder, ou hors programme ?
6. Matériaux usuels en classe (aluminium, fer, cuivre, caillou, bois) et tableau de référence employé.
7. Forme du compte rendu habituel et erreurs d'élèves les plus fréquentes à ajouter au § 6.

## 10. Sonde de capacité du POC (D-029) et version complète

La sonde n'est **pas** un TP complet : elle vérifie que le moteur scientifique et le rendu retenus après la comparaison E5 s'étendent à un autre domaine (mécanique des liquides, mesures de masse et de volume) sans réécrire les capacités d'E5.

| Sonde E3 (POC) | Version complète |
|---|---|
| Balance (tare, « Err »), éprouvette 100 mL, bécher, eau | Huile, éprouvette 250 mL, tableau consultable |
| Cylindre d'aluminium, caillou, bois (flotte) | Fer, cuivre, tige, éclaboussure |
| Ménisque et parallaxe rendus, lecture saisie | Compte rendu, export, mode classe |
| Tests T1, T2, T4, T6-T11, T14, T15 | Autres tests |

**Capacités réutilisées d'E5** : instrument à affichage numérique (résolution, arrondi, dépassement, écart tiré par graine, mode idéal) ; graine et déterminisme ; textes en fichiers de langue (D-021). **Nouvelles capacités** : liquide en récipient (niveau, ménisque, versement, débordement), immersion et flottaison (réutilisable par E7), lecture analogique à graduation. **Mesures de la sonde** (catalogue de patterns) : temps de développement, part de capacités réellement réutilisées, nouvelles lois, i/s et chargement sur le PC d'école le plus ancien avec le rendu du liquide.

## 11. Description en données (illustration, D-015)

```yaml
id: E3
niveau: 5e
materiel:
  - { type: balance, id: B1, modele: balance_600g_0g1 }
  - { type: eprouvette, id: EP1, capacite_ml: 100, graduation_ml: 1, masse_vide_g: 120.0 }
  - { type: liquide, id: EAU, rho_g_ml: 0.99705 }
  - { type: solide, id: S1, materiau: aluminium, volume_cm3: 20.0 }
  - { type: solide, id: S3, materiau: bois, volume_cm3: 20.0 }
etapes:
  - { id: eau, consigne: txt.e3.etape2, mesures: [m_EP1_vide, m_EP1_eau, V_eau], calcul: rho }
  - { id: solide_regulier, consigne: txt.e3.etape4, mesures: [m_S1, V1, V2], calcul: rho, identification: tableau_rho }
```

Les textes (`txt.*`) sont dans des fichiers de langue (D-021).

## 12. Historique

| Version | Date | Changements |
|---|---|---|
| 0.1 | 2026-12-03 | Première rédaction (VL-S11, sonde D-029). |
