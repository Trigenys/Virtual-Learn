# Passation — Virtual Learn

## Objectif en cours
Cadrage du projet (labo virtuel PCT collège, Cameroun), un point à la fois, puis note de cadrage formelle.

## Fait
- Journal des décisions : `docs/DECISIONS.md` (D-001 à D-026).
- Fiche de relevé du parc PC des écoles : `docs/fiche-releve-pc.md`.
- Note de cadrage : `docs/note-de-cadrage.md` (v1.0).
- Dépôt GitHub privé `virtual-learn` (branche `main`).

## Décisions prises (détail dans docs/DECISIONS.md)
- V1 : PCT 6e-3e, 10 expériences, démo juin 2027, lancement septembre 2027 (D-009, D-011).
- Config minimale Windows 10 64 bits, 4 Go, GPU intégré HD 4000, 30 i/s ; Windows 7 non supporté sous réserve du relevé (D-012).
- Mode classe LAN : calcul sur chaque PC élève, pilotage par le poste enseignant, secours clé USB (D-013).
- Mobile/web : calcul local, pas de streaming, après la V1 (D-014).
- Technique : POC comparatif Babylon.js vs Unity, règle de décision, architecture moteur scientifique séparé + expériences en données ; outils MCP for Blender / MCP for Unity (D-015).
- Licences : tout ce qui sert à faire cours est réservé à l'établissement (D-016).
- Tarifs, planning, stratégie commerciale, juridique : D-017 à D-020.
- Anglophone après SVT, logiciel traduisible dès le départ (D-021).
- Budget < 1 M FCFA avant revenus ; dépenses calées sur les premiers paiements (D-022).
- Équipe de 2 devs (porteur = simulateur seul, 2e dev = tout le reste) ; école d'appui dirigée par un proche, qui introduit l'enseignant PCT référent et d'autres directeurs (D-023).
- Planning réaliste ~8 h/semaine (week-end) : POC janv.-fév. 2027, démo juin avec 2-3 expériences, lancement sept. 2027 avec 4-5 expériences, 10 vers mars 2028, mobile S2 2028 ; remplace le calendrier de D-018 (D-024).
- 10 expériences V1 : 6e changements d'état + circuit simple ; 5e masse volumique + combustions ; 4e multimètre (POC) + loi d'Ohm + poids/Archimède ; 3e tests d'ions + pH/acide-base + installation domestique ; démo juin E5 + E3 (+E8). 6e-5e à confirmer (D-025).
- Fiches terrain (confidentielles, Word + PDF dans docs/) : `avis-enseignant-experiences` (validation des 10 expériences par un enseignant), `fiche-entretien-directeur` (test des prix, usage interne).

## Plan
1. [x] Point 1 Méthode
2. [x] Point 2 Périmètre V1
3. [x] Point 3 Matériel cible
4. [x] Point 4 Mode classe LAN
5. [x] Point 5 Mobile/web
6. [x] Point 6 Choix technique (POC)
7. [x] Point 7 Différenciation licences
8. [x] Point 8 Tarifs et paiement (D-017)
9. [x] Point 9 Planning (D-018)
10. [x] Point 10 Stratégie commerciale (D-019)
11. [x] Point 11 Juridique (D-020)
12. [x] Point 12 Questions ouvertes (D-021 à D-023)
13. [x] Note de cadrage formelle (`docs/note-de-cadrage.md`, v1.0, à relire par le porteur)
14. [ ] Fiche détaillée de l'expérience E5 (base du POC) ←

**Hors plan** : relevé terrain dans 3-5 écoles (porteur du projet, avant le POC) ; vérifier dans quelles classes la PCT est enseignée au MINESEC (conception).

## Pièges / contexte
- Le porteur veut un seul point à la fois, terminé avant le suivant ; réponses concises, recommandation claire.
- Enregistrer chaque décision validée dans `docs/DECISIONS.md` (ligne D-xxx + retirer le point de la liste « restants »).
- Dossier versionné (git, dépôt privé) ; fiches terrain confidentielles : ne jamais rendre le dépôt public.
- Sources programmes : progressions harmonisées PCT 2021-2022 (sujetexa.com, PDF) = listes officielles d'activités 4e/3e ; cours PCT 3e APC (sujetexa.com). Programme officiel 6e-5e introuvable en ligne (Scribd illisible) → enseignant référent.
- Extraction PDF : `python -P` + pypdf (installé), écrire la sortie dans un fichier UTF-8 puis le lire.
- Poste de dev (Ryzen 5 5500 + RX 6600 XT) non représentatif des PC des écoles.
