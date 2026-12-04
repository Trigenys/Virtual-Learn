# Virtual Learn

Laboratoire numérique de sciences expérimentales pour le secondaire camerounais (sous-système francophone, programmes MINESEC). V1 : Physique-Chimie-Technologie, collège (6e à 3e), version PC hors ligne avec mode classe en réseau local (complet en octobre 2027) ; 10 TP déployés sur l'année scolaire 2027-2028 (4-5 dès septembre 2027, les 10 en mars 2028).

**Phase actuelle : cadrage rédigé et prototypes Database & Storage (pas de backend métier de production).** Prochaine étape : fiche de l'expérience E5, puis POC comparatif Babylon.js / Unity (janv.-fév. 2027).

## Documents

| Fichier | Rôle |
|---|---|
| [docs/note-de-cadrage.md](docs/note-de-cadrage.md) | Synthèse du projet : périmètre, expériences, technique, offre, planning, risques |
| [docs/charte-communication.md](docs/charte-communication.md) | Charte de communication externe (vocabulaire, termes bannis, ce qui ne sort jamais) : D-028 |
| [docs/note-de-cadrage.pdf](docs/note-de-cadrage.pdf) | Version mise en page de la note, à lire et à diffuser (source : `note-de-cadrage.html`, export PDF via Edge) |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Journal des décisions (fait foi) |
| [docs/fiche-releve-pc.md](docs/fiche-releve-pc.md) | Relevé du parc informatique des écoles |
| `docs/avis-enseignant-experiences` (.docx / .pdf) | Validation des 10 expériences par un enseignant de PCT — **confidentiel**, remis à l'enseignant |
| `docs/fiche-entretien-directeur` (.docx / .pdf) | Entretien de test des prix — **confidentiel, usage interne** (non remis au directeur) |
| [docs/revues/cadrage.md](docs/revues/cadrage.md) | Registre des écarts des revues du cadrage |
| [PASSATION.md](PASSATION.md) | État d'avancement et suite du travail |

## Règles de travail

- Une décision inscrite dans `docs/DECISIONS.md` est définitive, sauf réouverture demandée par le porteur du projet ; toute nouvelle décision y est ajoutée (ID, date, décision, raison).
- Cadrage un point à la fois ; rien n'est développé sans fiche validée ; livraison par tranches testables.
- Cible matérielle : PC modestes des écoles (voir D-012).

## Confidentialité

Dépôt privé : contient des fiches de terrain et des éléments commerciaux confidentiels. Ne pas le rendre public ni diffuser son contenu hors de l'équipe. Les fiches remplies sur le terrain (noms, contacts, prix) ne sont pas versionnées : les conserver hors du dépôt.

## Stockage — suivi interne

[Roadmap canonique Database & Storage](docs/architecture/data/DATABASE_STORAGE_ROADMAP.md) : 34 critères et 12 sous-jalons ST. ZIP32 référence laboratoire, CAS/SQLite et TUF ; TholosVault candidat expérimental découplé, pas de choix final. ST-06/ST-07 restent partiels/bloqués par les gates documentés ; reprise bornée ST-08 quotas et compression. Voir [port de format](docs/architecture/data/CONTENT_FORMAT_PORT.md) et [quota ST-08](docs/architecture/data/ST08_QUOTA_ADMISSION.md).
