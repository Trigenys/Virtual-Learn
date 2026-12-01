# Fonctionnalités V1 — Virtual Learn

Statut : proposition de backlog à valider. Les décisions produit existantes priment ; les détails ajoutés sont des propositions, pas des engagements. Ce document public ne contient ni informations commerciales internes ni données d'établissement.

## Périmètre
Laboratoire numérique de PCT pour le collège, PC Windows hors ligne, mode classe sur réseau local, comptes rendus et suivi enseignant. Livraison progressive : démonstration, lancement partiel, mode classe complet, puis dix TP. Le moteur de rendu reste à choisir après POC comparatif. Pas de mobile/web, paiement en ligne, SVT, lycée, portail parents ni service cloud de données élèves en V1.

## VL-E01 — Application et navigation

- Fonctionnalités : Interface française; accès aux modes élève et enseignant; navigation catalogue, TP et résultats; paramètres d'affichage; textes externalisés.
- Critères d'acceptation : L’utilisateur peut lancer un TP depuis le catalogue hors ligne; les textes sont externalisés; interface utilisable en 1366×768.
- Dépendances : aucune pour le shell minimal; intégration progressive des modules
- Priorité / phase indicative : P0 / MVP

## VL-E02 — Identification et accès locaux

- Fonctionnalités : Identification des groupes de 2–3 élèves; accès enseignant local; séparation des actions enseignant/élève; pas de compte distant obligatoire. Gestion de comptes persistants à arbitrer.
- Critères d'acceptation : Un groupe peut travailler hors ligne; les commandes enseignant ne sont pas accessibles au poste élève; aucune identité élève n'est transmise hors école.
- Dépendances : VL-E01
- Priorité / phase indicative : P1 / V1.0

## VL-E03 — Configuration pédagogique et groupes

- Fonctionnalités : Configuration locale établissement et groupes; rattachement aux niveaux; listes de classes persistantes et import CSV à arbitrer.
- Critères d'acceptation : Une séance peut être associée à un niveau et à un groupe; seuls les champs nécessaires sont conservés localement.
- Dépendances : VL-E02
- Priorité / phase indicative : P1 / V1.0

## VL-E04 — Catalogue pédagogique

- Fonctionnalités : Catalogue par niveau; fiche TP, objectifs, prérequis, protocole; disponibilité des packs installés; version des contenus.
- Critères d'acceptation : Seules les expériences disponibles sont lançables; leur niveau, consignes et version sont visibles sans internet.
- Dépendances : VL-E06 pour le contrat de données; intégration progressive des packs VL-E08
- Priorité / phase indicative : P0 / MVP

## VL-E05 — Laboratoire interactif

- Fonctionnalités : Manipulations, connexions, mesures et remise à zéro; interactions souris/clavier; erreurs guidées; rendu réaliste; qualité automatique.
- Critères d'acceptation : Le circuit E5 est manipulable; chaque action pertinente recalcule les mesures; réinitialisation et erreurs ne bloquent pas le TP.
- Dépendances : VL-E06, VL-E07
- Priorité / phase indicative : P0 / POC

## VL-E06 — Moteur scientifique

- Fonctionnalités : Calcul indépendant du rendu; unités et incertitudes; circuit continu; tests reproductibles; modèles complémentaires selon fiches validées; packs décrits en données.
- Critères d'acceptation : Les tests scientifiques approuvés passent; résultats identiques à qualité graphique différente; aucun résultat invalide n'est présenté comme correct.
- Dépendances : Aucune dépendance fonctionnelle; validation scientifique préalable.
- Priorité / phase indicative : P0 / POC

## VL-E07 — Bibliothèque d'instruments

- Fonctionnalités : Pile, interrupteur, lampe, résistors, fils, multimètre; instruments de mesure, verrerie et chauffage pour les autres TP selon leurs fiches.
- Critères d'acceptation : Les instruments E5 réagissent selon la fiche validée; composants réutilisables et paramètres séparés du rendu.
- Dépendances : VL-E06
- Priorité / phase indicative : P0 / POC

## VL-E08 — Catalogue des dix expériences PCT

- Fonctionnalités : E1 changements d'état; E2 conducteurs/isolants; E3 masse volumique; E4 combustions; E5 intensité/tension; E6 loi d'Ohm; E7 poids/Archimède; E8 ions; E9 pH/acide-base; E10 installation domestique. E1–E4 à confirmer pédagogiquement.
- Critères d'acceptation : Chaque TP possède une fiche approuvée, un protocole, des tests scientifiques et une vérification sur machine cible. Livraison progressive; E5 premier POC.
- Dépendances : VL-E05, VL-E06, VL-E07
- Priorité / phase indicative : P0 / V1 complète

## VL-E09 — Séances de travaux pratiques

- Fonctionnalités : Sélection du TP; lancement et clôture; consignes; association groupe/niveau; sauvegarde de la séance; mode projection pour démonstration.
- Critères d'acceptation : Un enseignant peut sélectionner et présenter un TP; un groupe peut terminer une séance et conserver son compte rendu.
- Dépendances : VL-E01, VL-E04, VL-E11
- Priorité / phase indicative : P1 / MVP

## VL-E10 — Mode classe LAN

- Fonctionnalités : Découverte poste enseignant; connexion groupes; lancement collectif; avancement; verrouillage; projection enseignant/élève; collecte; secours autonome et USB.
- Critères d'acceptation : Sur deux PC puis parc cible, les commandes et rapports transitent sans internet; une déconnexion n'efface pas les résultats; mode autonome et USB utilisables.
- Dépendances : VL-E02, VL-E09, VL-E11
- Priorité / phase indicative : P1 / V1 complète

## VL-E11 — Comptes rendus et évaluation

- Fonctionnalités : Saisie mesures/unités, observations et conclusions; sauvegarde locale; correction selon fiche TP; export et remise; notes et retour enseignant.
- Critères d'acceptation : Le compte rendu E5 peut être produit et relu; les réponses vérifiables respectent le barème validé; export récupérable sans internet.
- Dépendances : VL-E04, VL-E06
- Priorité / phase indicative : P0 / MVP

## VL-E12 — Tableau de bord enseignant

- Fonctionnalités : Suivi des groupes, séances, résultats, rapports reçus et export des notes; statistiques avancées à arbitrer.
- Critères d'acceptation : L'enseignant identifie les groupes et résultats, ouvre les rapports et exporte les notes sans service cloud.
- Dépendances : VL-E09, VL-E10, VL-E11
- Priorité / phase indicative : P1 / V1 complète

## VL-E13 — Licences établissement

- Fonctionnalités : Activation multi-PC, identifiant établissement, contrôle local/périodique, expiration/renouvellement; modalités hors ligne à concevoir; aucun paiement intégré.
- Critères d'acceptation : Une licence valide active le produit hors ligne; une licence altérée est rejetée; absence temporaire de réseau ne détruit pas les travaux; aucune donnée élève dans la vérification.
- Dépendances : VL-E01, VL-E14
- Priorité / phase indicative : P1 / V1.0

## VL-E14 — Installation et mises à jour

- Fonctionnalités : Installateur Windows 64 bits; distribution de packs et mises à jour hors ligne; préservation des données; désinstallation; cible matérielle vérifiée.
- Critères d'acceptation : Installation sur PC cible sans internet; taille installée conforme; mise à jour testée sans perte de rapports; désinstallation documentée.
- Dépendances : VL-E01, VL-E04, VL-E05
- Priorité / phase indicative : P1 / V1.0

## VL-E15 — Sécurité, performance et qualité

- Fonctionnalités : Tests scientifiques, intégration et stabilité; benchmark machine cible; données locales; accès LAN restreints; intégrité des packs/licences; documentation et registre des licences d'actifs.
- Critères d'acceptation : Benchmark POC conforme aux critères approuvés; tests automatisés reproductibles; aucun transfert de données élève; composants et actifs distribués avec droits vérifiés.
- Dépendances : VL-E05, VL-E06
- Priorité / phase indicative : P0 / POC

## Règles de périmètre
Les fonctions de gestion de comptes persistants, import CSV, historique pluriannuel, barèmes configurables, statistiques avancées, recherche, annulation et restauration de version ne sont pas acquises ; les arbitrer avant développement. Le POC ne comprend pas le mode classe complet ni le compte rendu. La 6e et la 5e nécessitent une validation pédagogique. Toute expérience requiert une fiche validée avant implémentation.

## Exigences transversales additionnelles

### VL-E16 — UX/UI & Design System
Concevoir les parcours et un design system commun, maquettes des interactions immersives, interfaces contextuelles, lisibilité et intégration au simulateur. L'esthétique et les maquettes restent à la direction UX/UI.

Acceptation : Parcours E5 prototypé de bout en bout; composants et règles d'interaction documentés; test de lisibilité sur 1366×768 et revue de cohérence UI/3D.

### VL-E17 — Architecture & Design Patterns
Définir frontières, contrats, conventions, ADR, modularité et patterns justifiés; monorepo candidat avec prototypes isolés.

Acceptation : Dépendances sans cycle; domaine indépendant du rendu; tests contractuels partagés; factories/registries et adapters documentés et éprouvés; choix de structure ratifié après POC.

### VL-E18 — Reusable Scientific Component Library
Industrialiser la réutilisation des instruments, matériaux et comportements par factories/registries et packs versionnés; l'Epic 07 garde la réalisation des instruments concrets.

Acceptation : Même composant utilisé dans deux scénarios compatibles sans duplication; paramètres validés, tests scientifiques et erreurs explicites; réutilisation vérifiée par une capacité E3/E8.

### VL-E19 — Engineering Platform
Structurer collaboration IA, worktrees, conventions, CI impact-aware, tests contractuels, cache et builds incrémentaux. Ne pas provisionner de service externe sans besoin.

Acceptation : Deux branches de travail isolées; CI ciblée avec propagation et fallback complet; instructions de contribution, tests et limites de ressources documentés.

### VL-E20 — Resource Management & Performance Engineering
Définir budgets CPU/GPU/RAM/disque, pipeline d'assets, profils qualité, cycle de vie mémoire et mesure des coûts développement/production. L'Epic 15 conserve les gates de qualité et sécurité.

Acceptation : Benchmark reproductible sur machine cible; mesure frame time, mémoire, CPU/GPU, chargement, taille et séances répétées; science identique entre profils; aucun objectif non mesuré déclaré atteint.
