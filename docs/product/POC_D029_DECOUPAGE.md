# Découpage du POC expérientiel (D-029) — proposition

Statut : **proposition à réestimer conjointement** (D-029, D-027). Rien n'est engagé ici : le calendrier D-024 reste la référence, aucune issue n'est créée et aucune affectation n'est faite avant accord commun. Les charges sont des hypothèses de départ, à confronter aux estimations de chaque développeur.

## 1. Principes du découpage

- Un lot = un livrable vérifiable, une condition de sortie mesurable, une seule étape de D-029.
- Les deux moteurs partagent les **données**, pas le code : fiche E5 en données, fixtures et tolérances, scénario de mesure scripté, assets (principe « ne pas forcer un code exécutable commun C# / TypeScript »). Chaque prototype implémente son propre noyau headless contre les mêmes cas de référence.
- Les étapes 2 à 4 ne démarrent qu'après l'ADR moteur (D-029 : « après le choix du moteur »).
- Les préalables restent des préalables (D-001, D-012) : ils ne sont pas chiffrés dans le POC.

## 2. Préalables (hors charge POC, déjà au backlog)

| Préalable | Référence | Bloque |
|---|---|---|
| Fiche E5 validée par le référent | VL-S01, D-001 | P1.1 et la suite |
| Relevé du PC d'école le plus ancien | D-012 | P1.5, P2.5, P3.x, P4.2 |
| Protocole de benchmark | VL-S02 | P1.5 |
| Contrat calcul/rendu et données d'expérience | VL-S03, VL-S13 | P1.1 |
| Instruments, cas de référence et tolérances E5 | VL-S08, VL-S09 | P1.1 |
| Pipeline d'assets | VL-S10 | P1.2 |
| Fiches E3 et E8 validées | VL-S11 | P3.1, P3.2 |
| Persistance : driver SQLite et pile DC-01 à DC-05 tranchés après le choix du moteur | D-015, roadmap Database & Storage | P2.4 |

## 3. Lots

Charges en heures : optimiste / probable / pessimiste, puis espérance PERT (o + 4m + p) / 6.

### Étape 1 — comparaison Babylon.js / Unity sur le même E5 minimal

Périmètre : fiche E5 § 10 (série pile + interrupteur + lampe + 10 Ω, multimètre V⎓/A⎓, dépassement, signe −, fusible ; tests T1-T5, T8, T10, T12-T15, T17).

| Lot | Livrable | Condition de sortie | Dépend de | o / m / p | E |
|---|---|---|---|---|---|
| P1.1 | Jeu de référence E5 partagé : expérience en données, fixtures et tolérances des tests retenus, scénario de mesure scripté identique | Fixtures relues ; scénario exécutable sans intervention | préalables | 6 / 10 / 16 | 10,3 |
| P1.2 | Assets E5 partagés (pile, interrupteur, lampe, résistor, multimètre, fils) | Mêmes fichiers chargés par les deux moteurs ; budgets d'assets respectés | VL-S10 | 8 / 14 / 24 | 14,7 |
| P1.3 | Prototype Babylon.js : noyau headless TypeScript + rendu + branchement à la souris + lampe | Tests du périmètre verts headless ; scénario de mesure rejoué | P1.1, P1.2 | 24 / 36 / 56 | 37,3 |
| P1.4 | Prototype Unity : noyau headless C# + rendu + mêmes interactions | Mêmes conditions que P1.3 | P1.1, P1.2 | 24 / 36 / 56 | 37,3 |
| P1.5 | Mesures D-015 sur le PC le plus ancien pour les deux prototypes | 30 i/s, chargement < 15 s, installation < 2 Go, 0 plantage en 30 min : mesurés et consignés | P1.3, P1.4 | 4 / 6 / 10 | 6,3 |
| P1.6 | Test à l'aveugle (3-5 enseignants), temps de développement réel, ADR moteur | ADR accepté par les deux cofondateurs (VL-S06) | P1.5 | 4 / 8 / 12 | 8,0 |

### Étape 2 — tranche E5 de bout en bout (moteur retenu)

| Lot | Livrable | Condition de sortie | Dépend de | o / m / p | E |
|---|---|---|---|---|---|
| P2.1 | Modèle E5 complet : dérivation, calibres, erreurs de manipulation simulées (§ 6) | Tous les tests scientifiques E5 verts headless | P1.6 | 10 / 16 / 26 | 16,7 |
| P2.2 | Catalogue et parcours de manipulation complet (étapes 1-6, textes en fichiers de langue, D-021) | Parcours joué de bout en bout sans blocage | P2.1 | 12 / 20 / 32 | 20,7 |
| P2.3 | Compte rendu et correction automatique (§ 7, tolérance dérivée de la notice) | Cas de correction justes et faux couverts par des tests | P2.2 | 8 / 14 / 22 | 14,3 |
| P2.4 | Persistance locale transactionnelle et export local | Coupure simulée sans perte de travail remis ; export relu | P1.6, préalable persistance | 10 / 16 / 28 | 17,0 |
| P2.5 | Mesures de bout en bout (frame pacing, latence de sauvegarde, endurance 30 min, reprise) | Budgets du standard end-to-end mesurés sur le PC cible | P2.3, P2.4 | 4 / 8 / 12 | 8,0 |

### Étape 3 — sondes de capacité E3 et E8

Périmètres : fiches E3 § 10 et E8 § 10. Ce ne sont pas des TP complets.

| Lot | Livrable | Condition de sortie | Dépend de | o / m / p | E |
|---|---|---|---|---|---|
| P3.1 | Sonde E3 : liquide en récipient (niveau, ménisque, versement), immersion, lecture analogique | Tests E3 de la sonde verts ; i/s mesuré avec le rendu du liquide | P1.6, VL-S11 | 14 / 22 / 36 | 23,0 |
| P3.2 | Sonde E8 : moteur de réactions à règles, turbidité et couleur, flamme, papier pH | Tests E8 de la sonde verts ; règle ajoutée en données seulement ; i/s avec 6 tubes et une flamme | P3.1 | 16 / 26 / 42 | 27,0 |
| P3.3 | Rapport de réutilisation | Part de capacités réutilisées, lois nouvelles, temps réel, i/s : chiffrés | P3.2 | 2 / 4 / 6 | 4,0 |

### Étape 4 — preuve LAN minimale à deux PC

| Lot | Livrable | Condition de sortie | Dépend de | o / m / p | E |
|---|---|---|---|---|---|
| P4.1 | Envoi du compte rendu poste élève → poste enseignant, réception durable (Inbox/Outbox, idempotente) | Doublon et coupure réseau sans perte ni double réception, prouvés par tests | P2.3, P2.4 | 14 / 24 / 40 | 25,0 |
| P4.2 | Démonstration sur deux PC réels | Parcours rejoué sur le matériel relevé ; résultat consigné | P4.1 | 3 / 5 / 8 | 5,2 |

### Clôture

| Lot | Livrable | Condition de sortie | Dépend de | o / m / p | E |
|---|---|---|---|---|---|
| P5 | Synthèse du POC et révision de D-024 | Réestimation conjointe actée en décision | P2.5, P3.3, P4.2 | 2 / 4 / 6 | 4,0 |

## 4. Lecture de charge (hypothèses)

| Étape | Espérance (h) |
|---|---|
| 1 — comparaison | 114 |
| 2 — tranche E5 | 77 |
| 3 — sondes E3/E8 | 54 |
| 4 — LAN 2 PC | 30 |
| Clôture | 4 |
| **Total** | **279** (Monte Carlo triangulaire : P50 288 h, P80 301 h) |

- **Chemin critique** (dépendances seules) : P1.2 → P1.3 → P1.5 → P1.6 → P2.1 → P2.2 → P2.3 → P4.1 → P4.2 → P5, environ 152 h. En pratique la capacité est la contrainte, pas les dépendances.
- **Capacité D-024** : environ 8 h/semaine (porteur) + 4 h/semaine (2e dev), moins 20 % de marge, soit environ 9,6 h utiles par semaine.
- **Étape 1** : P50 118 h, P80 127 h, soit 12 à 13 semaines. La fenêtre janvier-février 2027 (8-9 semaines) ne tient pas avec ces hypothèses (probabilité simulée < 1 %). Le prototype Unity confié seul au 2e dev (environ 3,2 h utiles/semaine) prendrait à lui seul une dizaine de semaines.
- **Coût propre de D-029** : l'étape 2 correspond à la tranche verticale VL-S07 déjà prévue au MVP. Le surcoût de l'extension est surtout l'étape 3 et l'étape 4, environ 84 h, soit 9 semaines de capacité.
- Limite : le Monte Carlo suppose des lots indépendants ; une sous-estimation commune à tous les lots le rendrait optimiste.

## 5. Leviers à arbitrer ensemble

1. **Fenêtre de l'étape 1** : élargir à mars, ou réduire encore l'E5 minimal (par exemple sans fusible ni éclairage progressif de la lampe), ou répartir autrement les deux prototypes.
2. **Ordre des étapes 2 à 4** : la sonde E3 (P3.1) peut démarrer dès l'ADR, en parallèle de la tranche E5, si un second contributeur est disponible.
3. **LAN** : l'étape 4 peut glisser après la démo de juin, puisque D-024 n'exige pas le mode classe LAN pour la démo.
4. **Persistance** : P2.4 réutilise la pile DC-01 à DC-05 et le runner de migrations DB-06 dès que le moteur est choisi (D-015).

## 6. Après accord

- Une issue par lot, rattachée aux Epics existantes (VL-E05/E06/E07 pour l'étape 1-2, VL-E10/E11 pour l'étape 4, VL-E18 pour les sondes), sans nouvelle Epic.
- Révision de D-024 dans DECISIONS.md avec les dates réestimées.

## Historique

| Version | Date | Changements |
|---|---|---|
| 0.1 | 2026-12-03 | Première proposition : 17 lots en 4 étapes + clôture, charges hypothétiques PERT, lecture de capacité D-024. |
