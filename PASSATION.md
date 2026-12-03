# Passation — Virtual Learn

## Objectif en cours
Cadrage rédigé (note v1.3). En attente : relecture de la note par les deux cofondateurs, puis décision commune sur les 5 points à trancher (`docs/DECISIONS.md`, « Points de cadrage restants »).

## Fait
- Journal des décisions : `docs/DECISIONS.md` (D-001 à D-028, contradictions entre décisions annotées).
- Note de cadrage : `docs/note-de-cadrage.md` (v1.3, contrôlée par deux passes de revue) ; version mise en page à diffuser : `docs/note-de-cadrage.pdf` (8 p., source `note-de-cadrage.html`).
- Charte de communication externe : `docs/charte-communication.md` (D-028), à appliquer à tout document qui sort.
- Registre des écarts de revue : `docs/revues/cadrage.md`.
- Fiche de relevé du parc PC : `docs/fiche-releve-pc.md`.
- Fiches terrain (Word + PDF, A4) : `avis-enseignant-experiences` (confidentiel, remis à l'enseignant), `fiche-entretien-directeur` (confidentiel, usage interne).
- Dépôt GitHub privé `virtual-learn` (branche `main`), `README.md`.

## Décisions prises (détail dans docs/DECISIONS.md)
- V1 : PCT 6e-3e, 10 expériences ; démo juin 2027 (2-3 expériences), lancement septembre 2027 avec 4-5 expériences, les 10 vers mars 2028 (D-011, D-024, D-025).
- Config minimale Windows 10 64 bits, 4 Go, GPU intégré HD 4000 ou supérieur, 30 i/s ; Windows 7 non supporté sous réserve du relevé (D-012).
- Mode classe LAN : calcul sur chaque PC élève, pilotage par le poste enseignant, secours clé USB ; complet en octobre 2027 (D-013, D-024).
- Mobile/web : calcul local, pas de streaming, 2e semestre 2028 (D-014, D-024).
- Technique : POC comparatif Babylon.js vs Unity en version minimale (janv.-fév. 2027), règle de décision, moteur scientifique séparé + expériences en données ; outils MCP for Blender, et MCP for Unity si Unity est retenu (D-015, D-024).
- Licences : tout ce qui sert à faire cours est réservé à l'établissement (D-016).
- Tarifs D-017 (pilote -50 %), stratégie commerciale D-019, juridique D-020.
- Anglophone après SVT, logiciel traduisible dès le départ (D-021).
- Budget < 1 M FCFA avant revenus ; dépenses calées sur les premiers paiements (D-022).
- Équipe : porteur = simulateur seul, cofondatrice = tout le reste (relevé, prix, démos…) ; école d'appui dirigée par un proche (D-023).
- Cofondatrice associée et co-décisionnaire : décisions importantes d'un commun accord, tests, validation avant toute diffusion externe ; entreprise Trigenys (Trigenys Group) porte le projet ; SARLU à revoir (deux associés) : réponse attendue de la cofondatrice, qui détient les décisions de Trigenys sur le positionnement (D-027).
- Positionnement : « laboratoire numérique » d'établissement (TP, simulateur), jamais « appli » ; offre de lancement = écoles pionnières / tarif fondateur ; charte `docs/charte-communication.md` pour tout document externe (D-028).
- Planning réaliste ~8 h/semaine, remplace D-018 (D-024).
- 10 expériences E1-E10 ; démo de juin E5 + E3 (+ E8) ; 6e-5e à confirmer (D-025).
- Étude tarifaire : entretiens de 5-10 directeurs, règle des 60 % (D-026).

## Plan
1. [x] Points de cadrage 1 à 12 (D-001 à D-023)
2. [x] Planning réaliste (D-024), liste des expériences (D-025), méthode d'étude tarifaire (D-026)
3. [x] Note de cadrage formelle + deux passes de revue
4. [ ] Relecture de la note par les deux cofondateurs + décision commune sur les 5 points restants ←
5. [~] Fiche détaillée de l'expérience E5 (base du POC) : brouillon v0.1 `docs/experiences/E5-intensite-tension.md`, à relire par le porteur puis valider par l'enseignant référent (§ 9)

**Hors plan** : faits non vérifiés (liste dans `docs/revues/cadrage.md`), à confirmer par le juriste ou sur le terrain.

**Terrain (cofondatrice, déc. 2026)** : relevé dans 3-5 écoles avant le POC ; entretiens de prix ; agrément MINESEC ; validation des expériences 6e-5e par l'enseignant référent.

## Pièges / contexte
- Ne jamais présenter la cofondatrice comme « 2e développeur » : associée, co-décisionnaire, juge avant diffusion externe (D-027).
- Le porteur veut un seul point à la fois, terminé avant le suivant ; réponses concises, recommandation claire.
- Enregistrer chaque décision validée dans `docs/DECISIONS.md` (ligne D-xxx + retirer le point de la liste « restants ») et répercuter dans la note.
- Dépôt privé ; fiches terrain confidentielles ; fiches remplies (noms, contacts, prix) jamais versionnées ; ne jamais rendre le dépôt public.
- Faits juridiques à faire confirmer par le juriste : intitulé APDP / loi 2024/017, amendes, chiffres de fermetures d'écoles, coût OAPI, circulaires MINESEC 2005/2010, seuil de TVA.
- Sources programmes : progressions harmonisées PCT 2021-2022 (sujetexa.com, PDF) = listes officielles d'activités 4e/3e. Programme officiel 6e-5e introuvable en ligne → enseignant référent.
- Fiches Word : modifier le .docx puis régénérer le PDF avec Word (export PDF), vérifier 1 page A4.
- Note PDF : modifier `note-de-cadrage.md` ET `note-de-cadrage.html`, puis `msedge --headless=new --no-pdf-header-footer --print-to-pdf=...pdf file:///...html` ; vérifier pagination (aucune page quasi vide).
- Poste de dev (Ryzen 5 5500 + RX 6600 XT) non représentatif des PC des écoles.

## 2026-12-03 12:04 — Fiche E5 v0.2
- `docs/experiences/E5-intensite-tension.md` v0.2 : circuit lampe + 10 Ω (avec 100 Ω la lampe restait éteinte), tolérance des lois dérivée de la notice, repli du solveur, tests T13-T17, point 7 au § 9. Toujours brouillon : validation par l'enseignant référent puis la cofondatrice (D-001, D-027).

## 2026-12-03 12:33 — Fiches E3 et E8 v0.1 (VL-S11, #34)
- `docs/experiences/E3-masse-volumique.md` et `E8-identification-ions.md` v0.1, structure d'E5 ; § 10 = sonde de capacité D-029 (inclus/exclu) distincte du TP complet ; capacités communes listées (instrument E5, liquides E3, moteur de réactions E8).
- E8 : les 7 ions sont sourcés (progressions harmonisées PCT 2021-2022, MINESEC, p. 5 et p. 11) ; réactifs, Ks et observations = hypothèses à valider (§ 9). E3 : masse volumique absente de cette source (5e non couverte), place au programme à confirmer par le référent.
- Valeurs des tests recalculées indépendamment (Ks dérivés des solubilités, Q/Ks, intervalles de ρ) : concordantes.
- Reste : retour du référent (§ 9 des deux fiches), puis validation cofondatrice (D-027) avant toute sonde (D-029). Note de cadrage l. 198 (« fiches E3/E8 à préparer ») à actualiser à sa prochaine révision (md + html + PDF).
