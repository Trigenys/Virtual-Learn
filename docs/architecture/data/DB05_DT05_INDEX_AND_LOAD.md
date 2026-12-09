# DB-05 / DT-05 — Audit des index et banc de charge SQLite (PROTO, 2026-12-03)

Statut : **PROTO**. Ce document s'appuie sur des mesures faites sur un poste de développement, avec des données synthétiques. Ce n'est pas une qualification sur le PC cible de l'école. Les 34 critères et les 12 sous-jalons de la roadmap sont inchangés.

## 1. Périmètre et environnement

- Code : `spikes/sqlite-core`, modules 001 à 014, puis le nouveau module **015_index_hygiene.sql**. Profils A (poste élève) et T (poste enseignant). Le profil S échoue déjà sur 008/012 et n'est pas couvert.
- Machine : Windows 11 (10.0.26300), 16 cœurs logiques, Python 3.14.7, SQLite 3.50.4 (stdlib). Disque presque plein : 4 Gio libres au démarrage.
- Réglages : WAL, `synchronous=FULL`, `foreign_keys=ON`, `recursive_triggers=ON`, `busy_timeout=5000`.
- Données : générateur déterministe à graine fixe, aucune donnée réelle. Chaque bundle v2 passe par le vrai `portable_bundle.receive` : parse, contrôle des grants, inbox et projection.

## 2. DB-05 — audit des index

Commande : `cd spikes/sqlite-core && python index_audit.py` (code retour 1 tant qu'un constat subsiste ; `--before` désactive 015).

| Mesure | Avant 015 | Après 015 |
|---|---|---|
| Index explicites, profil A | 21 | 21 (−2 redondants, +2 pour la recherche par élève) |
| Index explicites, profil T | 16 | 18 (+2 pour la recherche par élève) |
| Index redondants (index explicite non unique, préfixe d'un autre index non partiel ; un seul signalé par paire identique ; index d'expression exclus) | 2 : `ix_runs_attempt`, `ix_epochs_run` | 0 |
| Clés parentes de FK sans index unique | 0 | 0 |
| Instructions de triggers (258) avec SCAN de table | 0 | 0 |
| Requêtes du catalogue (40 : 20 par profil) avec SCAN non accepté | 1 (profil T : résultats d'un élève par `student_id`) | 0 |
| Colonnes enfants de FK sans index de tête (A / T) | 53 / 50 | 52 / 49 |

- **015** fait deux choses, de façon idempotente (`IF EXISTS` / `IF NOT EXISTS`) :
  - il supprime deux index qui sont le préfixe d'une clé unique déjà présente : `simulation_runs(attempt_id,run_id)` et `execution_epochs(run_id,epoch_id)`. Les plans de requête continuent de passer par ces clés uniques ; un test le vérifie ;
  - il ajoute `ix_group_members_student` sur `session_group_members(student_id)` et `ix_individual_results_member` sur `individual_results(group_member_id)`. Ces deux index servent la recherche des résultats d'un élève, dont la mesure 5 ans (§3.5) a montré le besoin. Cette recherche entre dans le catalogue contrôlé : l'audit échoue si elle repasse en SCAN.
- Coût d'écriture des suppressions, 2000 paires run+epoch en mémoire : 81 → 67 µs lors d'une exécution, 65 → 66 µs lors d'une autre. L'écart reste dans le bruit du poste. Le gain de 015 porte sur le nombre d'index, pas sur un temps mesurable.
- Le surcoût des deux nouveaux index à la notation (une ligne `individual_results` par élève et par travail) n'a pas été isolé.
- Deux SCAN sont acceptés : les CTE récursives `epoch_lineage` et `reading_history`, bornées par une lignée.
- **Une recherche reste volontairement non indexée** : `vw_selection_head WHERE received_id=?`. Elle prend 3,5 ms p95 après 5 ans, ce qui ne justifie pas d'index.
- `vw_official_student_results WHERE student_id=?` était dans ce cas avant la mesure 5 ans. Elle est désormais indexée par 015.
- Après 015, 52 (A) et 49 (T) colonnes enfants de FK n'ont pas d'index de tête. Ces tables sont surtout en ajout seul ou immuables, et la suppression d'un parent y est interdite. L'audit les signale à titre d'information, sans les corriger.
- **Constat de composition** : certaines FK pointent vers une table absente du profil.
  - Profil A : `admission_decisions`, `evaluation_revisions`, `result_decisions` et `selection_history` vers `users` ; `external_scopes` vers `schools`.
  - Profil T : `attempt_authorities` vers `experiment_attempts` ; `scientific_journal` vers `execution_epochs`.
  - SQLite ne contrôle ces FK qu'au moment d'une écriture. Le point est à trancher dans la composition versionnée des modules (DB-06).

## 3. DT-05 — charge

Commande (1 an) :

```
python load_bench.py --clients 55 --years 1 --db <fichier> --out results/dt05_1y_55postes.json
```

Résultats bruts : [results/dt05_1y_55postes.json](../../../spikes/sqlite-core/results/dt05_1y_55postes.json). Le fichier ne garde que le nom de la base et du résultat, pas leur chemin.

Tout le banc tourne avec 015 appliqué : historique, lectures et rafales. Les lectures sont mesurées une seconde fois dans la même exécution, après suppression des deux index de recherche par élève, puis 015 est rejoué avant les rafales. Les deux mesures portent donc sur les mêmes données.

### 3.1 Jeu « 1 an » (cadence P-03)

- Cadence : 55 postes × 2 séances par semaine × 43 semaines, soit 4730 travaux reçus et notés. La notation couvre admission, sélection, évaluation, finalisation et décision.
- Volume : 449 350 preuves reçues, 11 804 résultats individuels.
- Bundle de l'historique : 95 preuves, corps de 16 Kio.
- Base : 834 Mio, soit 181 Kio par travail. Écrire l'historique a pris 129 s, dont 118 s de CPU ; 4,5 Gio lus pour 3,7 Gio écrits.

### 3.2 Rafales concurrentes

- Montage : N postes, un thread et une connexion chacun, départ synchronisé par une barrière.
- Bundles de 324 Kio : 95 preuves et un corps de 250 Kio, proche du plafond v2.
- Base de départ : l'historique 1 an.

| Postes | ACK p50 | ACK p95 | Dernier ACK | BUSY | Échecs | Perdus | RSS pic |
|---|---|---|---|---|---|---|---|
| 10 | 0,23 s | 0,39 s | 0,39 s | 0 | 0 | 0 | 53 Mio |
| 20 | 0,42 s | 1,23 s | 1,45 s | 0 | 0 | 0 | 70 Mio |
| 40 | 1,37 s | 3,25 s | **3,38 s** | 0 | 0 | 0 | 100 Mio |
| 55 | 2,47 s | 5,23 s | 5,31 s | 0 | 0 | 0 | 125 Mio |
| 60 | 2,81 s | 5,65 s | 5,93 s | 0 | 0 | 0 | 134 Mio |
| 100 | 4,57 s | 8,26 s | 9,06 s | 32 | 0 | 0 | 198 Mio |
| 100, `busy_timeout` 20 ms, sans relance | 1,19 s | 1,48 s | 1,48 s | 95 | 95 | 0 | 198 Mio |

- SQLite n'accepte qu'un écrivain à la fois : les réceptions passent donc l'une après l'autre.
- À 100 postes, 32 attentes BUSY sont résolues par relance : aucun échec, aucune perte, dernier ACK à 9,06 s.
- La dernière ligne teste la contre-pression. 95 envois sont refusés proprement par BUSY et 5 sont stockés. Aucun ACK n'est émis sans écriture, et aucune écriture n'a lieu sans ACK. Un test le vérifie aussi de façon déterministe, avec un verrou d'écriture tenu : tous les envois échouent et rien n'est stocké.
- Ces chiffres viennent d'une seule exécution. Il faut répéter les mesures sur le PC cible.

### 3.3 Lectures enseignant (après 1 an)

5 tirages de chauffe non mesurés, puis 200 tirages par requête, 50 pour la recherche non indexée. Avec 50 tirages, le p99 est le maximum.

| Requête | p95 avec 015 | p99 avec 015 | p95 sans les index de recherche par élève |
|---|---|---|---|
| File de revue (50 lignes) | 0,01 ms | 0,01 ms | 0,01 ms |
| Résultats officiels d'une affectation | 0,11 ms | 0,21 ms | 0,09 ms |
| Tête de sélection par affectation | 0,02 ms | 0,02 ms | 0,02 ms |
| Page de preuves reçues (100 lignes) | 0,28 ms | 0,31 ms | 0,22 ms |
| Effectif de la classe | 0,43 ms | 0,49 ms | 0,33 ms |
| Octets d'un bundle | 0,09 ms | 0,10 ms | 0,12 ms |
| Non indexée : tête de sélection par `received_id` | 0,32 ms | 0,32 ms | 0,22 ms |
| **Résultats d'un élève par `student_id`** | **1,6 ms** | **2,0 ms** | **50 ms** (p99 53 ms) |

### 3.4 Poste élève (profil A)

300 transactions chacune, `synchronous=FULL`.

| Opération | p95 | p99 |
|---|---|---|
| Autosave d'un checkpoint de 64 Kio | 2,2 ms | 12,7 ms |
| Capture d'une preuve | 2,2 ms | 3,4 ms |

### 3.5 Jeu « 5 ans »

Commande :

```
python load_bench.py --clients 55 --years 5 --evidence 20 --body-kib 1 --bursts 40 --db <fichier> --out results/dt05_5y_55postes_20preuves.json
```

Résultats bruts : [results/dt05_5y_55postes_20preuves.json](../../../spikes/sqlite-core/results/dt05_5y_55postes_20preuves.json). Lectures avec et sans les index de recherche par élève dans le même fichier.

- **Jeu réduit pour tenir sur le disque** : 20 preuves par travail au lieu de 95, et un corps de 1 Kio. Avec 95 preuves, il aurait fallu environ 4,5 Gio, plus que les 3,6 Gio libres. Le nombre de lignes de structure est identique au jeu 1 an : élèves, groupes, affectations, grants, soumissions, évaluations et décisions. Seul le volume des preuves est réduit.
- Volume : 23 650 travaux reçus et notés en 5 années scolaires, soit 42 Kio par travail. La base pèse 977 Mio, puis 988 Mio après la rafale.
- Écrire l'historique a pris 375 s, dont 318 s de CPU, avec 36 Mio de RSS. Le processus a lu 62,7 Gio pour 19,4 Gio écrits. Ces lectures ne sont pas encore attribuées. Les contrôles des triggers à chaque réception sont le premier suspect. Le sujet est à surveiller sur un disque lent.
- Rafale de 40 postes, bundles de 267 Kio : ACK p50 0,46 s, p95 1,90 s, dernier ACK **2,12 s**, 0 BUSY, 0 échec, 0 perte. En contre-pression (`busy_timeout` 20 ms, sans relance), 34 envois sont refusés, 6 sont stockés, et rien n'est perdu.
- Intégrité `ok`, 0 violation de FK.
- Poste élève : autosave p95 1,9 ms (p99 12,7 ms) ; capture d'une preuve p95 1,8 ms.

Lectures enseignant après 5 ans (même protocole qu'au § 3.3) :

| Requête | p95 avec 015 | p95 sans les index de recherche par élève |
|---|---|---|
| File de revue (50 lignes) | < 0,01 ms | 0,01 ms |
| Résultats officiels d'une affectation | 0,12 ms | 0,13 ms |
| Tête de sélection par affectation | 0,02 ms | 0,02 ms |
| Page de preuves reçues (100 lignes) | 0,06 ms | 0,08 ms |
| Effectif de la classe | 0,12 ms | 0,19 ms |
| Octets d'un bundle | 0,05 ms | 0,05 ms |
| Non indexée : tête de sélection par `received_id` | 3,5 ms | 3,9 ms |
| **Résultats d'un élève par `student_id`** | **4,2 ms** (p99 4,7 ms) | **1 132 ms** (p99 1 248 ms) |

- Sans index, la recherche par élève passe de 50 ms à 1 an à 1,13 s à 5 ans. Elle dépasse alors la cible de 500 ms. Le plan de requête parcourt toute la table `result_decisions`.
- Avec les deux index, le plan part de l'élève et passe par des index jusqu'aux décisions : 4,2 ms p95 à 5 ans.

## 4. Comparaison aux cibles

| Cible | Mesure | Lecture |
|---|---|---|
| Autosave p95 ≤ 100 ms | 2,2 ms | Respectée sur ce poste |
| Soumission locale p95 ≤ 250 ms | Non mesurée : préparation et outbox côté élève absentes du banc | À FAIRE |
| ACK LAN p95 ≤ 2 s | 3,25 s à 40 postes et 5,23 s à 55 postes avec des bundles de 324 Kio (1 an) ; 1,90 s à 40 postes avec des bundles de 267 Kio (5 ans). Base locale seule, sans réseau | **Non respectée** au pire cas de taille |
| Rafale de 40 postes ≤ 10 s | Dernier ACK à 3,38 s (1 an) et 2,12 s (5 ans) | Respectée sur ce poste |
| Dashboard et catalogue p95 ≤ 500 ms | ≤ 0,5 ms sur les chemins indexés. Recherche par élève : 1,13 s à 5 ans sans index, 4,2 ms avec les index de 015 | Respectée avec 015 ; non respectée sans |
| Mémoire de persistance ≤ 32 Mio | 36 Mio de RSS pendant l'historique, 198 Mio en pic à 100 threads. Ces chiffres couvrent tout le processus Python et ne permettent pas d'isoler la persistance | Non démontrée |
| CPU ≤ 60 % | Historique : 91 % d'un cœur, soit environ 6 % de la machine. Rafale de 40 (1 an) : 7,2 s de CPU en 3,5 s, soit environ 2 cœurs, 13 % de 16 cœurs | Indicatif ; PC cible inconnu |

## 5. Constats et suites

1. **L'ACK LAN p95 dépasse 2 s quand ≥ 40 postes envoient en même temps des bundles proches de 324 Kio.** La rafale de 40 postes reste sous 10 s. Pistes à mesurer, pas à décider ici :
   - ACK de réception séparé de la projection ;
   - lot de projections ;
   - plafond de taille de bundle plus bas ;
   - `synchronous=NORMAL` en WAL. Ce réglage relâche la durabilité d'un crash OS sur le dernier commit et relève d'une décision SR.
2. **Écart P-03 / contrat v2.** P-03 prévoit un compte rendu de 500 Kio, alors que le parseur v2 borne `body` à 262 144 caractères. Il faut soit aligner P-03, soit relever la borne et le versionner.
3. **Recherche par élève** : sans index, 50 ms p95 à 1 an puis 1,13 s à 5 ans. Les deux index ajoutés à 015 la ramènent à 1,6 ms puis 4,2 ms. Il reste à mesurer leur surcoût à la notation et à ajouter 015 au manifeste du runner DB-06.
4. **Amplification de lecture à la réception** : 62,7 Gio lus pour 19,4 Gio écrits sur 5 ans. À profiler sur le PC cible, sur un disque non SSD.
5. **FK vers des tables absentes du profil** : à régler dans la composition DB-06.
6. **015 dépend de 008** (`session_group_members`). Appliqué par `executescript` sans 008, il échoue et laisse la transaction ouverte : le runner DB-06 doit l'ordonner après 008 et annuler en cas d'erreur.
7. Le profil S (échec 008/012) et l'isolation de la mémoire de persistance sont hors de ce banc.

## 6. Reproduction et tests

- `python -m unittest test_index_audit test_load_bench` : 15 tests. Ils couvrent l'audit et ses cas limites (copie non unique d'une clé parente signalée, un seul index signalé par paire identique, index d'expression ignorés), l'idempotence de 015, la recherche par élève indexée seulement après 015, le déterminisme du générateur, la rafale sans perte, la contre-pression avec un verrou tenu, et le percentile.
- Suite complète `python -m pytest -q spikes/sqlite-core` : 194 tests. Seul échec, connu : `test_local_cas.test_symlink` (WinError 1314, droits de lien symbolique sous Windows).
- `load_bench.py` vérifie l'espace disque après la première séance. Il refuse de continuer si l'estimation dépasse l'espace libre moins une réserve de 2 Gio, et n'écrase jamais une base existante.
