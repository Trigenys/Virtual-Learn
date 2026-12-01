# Dictionnaire des données opérationnelles V3.2.1

**PROPOSÉ — non ratifié, 2026-12-01.** Baseline issue du [MLD](LOGICAL_DATA_MODEL.md), des [politiques](OPERATIONAL_DATA_POLICIES.md), des [invariants](DOMAIN_INVARIANTS.md) et du [référentiel sécurité](../security/SECURITY_VERIFICATION_BASELINE.md). Le dictionnaire complète les [contrats scientifiques et d'échange](SCIENTIFIC_AND_EXCHANGE_CONTRACTS.md). Aucun DDL de production ni conformité OWASP revendiquée.

## 1. Types, sécurité et notation
Chaque ligne décrit une relation, ses attributs et ses contraintes. Notation : nom:type ; ? = NULL permis, sinon NOT NULL ; ~ = modifiable seulement par use case autorisé, sinon immuable après création ; =0 = défaut explicite. En l'absence de défaut, valeur fournie par le use case (pas de valeur sentinelle). Identifiants et temps fournis par l'autorité. Les champs de brouillon deviennent immuables à finalisation, y compris enfants. Une suppression autorisée par politique n'est pas une mutation métier ordinaire. Pas de cascade destructrice implicite ; purge explicite, avec tests de références et de reprise.
Types communs :
- id : UUIDv4 BLOB16 ordre réseau, non nul/non-nil, texte UUID canonique en échange ; validation à frontière.
- hash : SHA256 BLOB32, hex en échange ; intégrité des octets, pas authentification.
- time : INTEGER int64 UTC ms ; dates d'abonnement signées v1 en secondes, conversion contrôlée. UTC non causal.
- seq : INTEGER int64 >=0, chaîne décimale dans JSON pour séquences/révisions ; size : idem en octets ; scale : entier positif, dénominateur de note.
- num : REAL binary64 fini, domaine et unité explicites, pas NaN/Infinity ou zéro sentinelle.
- code : TEXT code stable contrôlé (128 octets UTF-8 proposés) ; ver : TEXT version exacte (128) ; label : texte simple (512) ; ext : identifiant externe opaque (512) ; ref : référence opaque gérée (1024), pas chemin arbitraire ni secret ; text : texte libre (32 Kio candidat).
- json : TEXT UTF8 schéma typé/versionné et borné ; blob : BLOB octets exacts et bornés. Les limites candidates P-06 et schémas par TP prévalent ; vérifier octets en application, pas confondre caractères SQLite. Aucune désérialisation de types exécutables. Types STRICT à traduire au DDL.

Implantation T=enseignant, S=élève, A=autonome. Autorité indiquée par relation. S reçoit seulement projection de scope autorisée (pas roster complet). Les relations de projection locales ne créent pas d'entités distantes fictives. Classification P=personnel/potentiellement personnel (y compris travaux, notes, mineurs), R=restreint (IDs, provenance, droits, preuves), U=public vérifié. Héritage par attribut, surclasser si contenu sensible ; P et R soumis à autorisation par objet et scope, ACL OS, protection des exports/backups et chiffrement selon threat model. U lecture locale, écriture éditeur/installer. Pas de secret/clé privée/token d'accès en clair ; références au coffre OS. Ne jamais logger payload, preuve, nom, licence signée ou identifiant externe personnel ; logs codes et compteurs minimisés. Pas de données réelles dans fixtures ou dépôt public. Les preuves et licences restent restreintes même sans nom. Autorisation deny-by-default, enseignant dans sa séance/école, élève sur son affectation, admin selon rôle ; infrastructure sans droit pédagogique par défaut. SEC-01/03/04/05/09/11/18 et TSES-02/03/05/06 transversaux ; SEC-02/10 échange ; SEC-06/07 contenus/licences ; SEC-14 connecteurs. IDs internes, contrôles officiels à mapper et preuves NOT RUN.

Rétention M=dossier scolaire (année+12 mois proposée, pas de purge automatique avant validation) ; W=travail source (pending jamais purgé, confirmé clôture+30j et réconciliation) ; K=checkpoint/journal (last+previous, 30j si utile, pins, couverture) ; C=contenu/asset référencé (pins, dernière version valide, archive) ; O=opérations (P-03, fenêtre de réconciliation et besoin, pas de durée arbitraire) ; E=éphémère RAM. Les champs héritent de cette politique, pas d'effacement par TTL d'un travail pending. P-03 et politique autorisée priment sur les paramètres proposés. Fréquence d'accès : M historique/administration, W capture explicite, K autosave selon échéance, C catalogue/installation, O échange/maintenance, E latest-only. SQL jamais dans le chemin de calcul/frame. Les index enfants et plans de requêtes seront testés ; pas de N+1 ni chargement complet d'agrégat.

## 2. Organisation, identité et politiques
### organizations — T/A, admin, P/M
org_id:id; name:label~; source_scope:ext?. PK org_id. Provenance externe n'est pas autorisation.
### schools — T/A, admin, P/M
school_id:id; org_id:id; name:label~. PK school_id, FK org_id, UQ(org_id,school_id).
### campuses — T/A, admin, P/M
campus_id:id; school_id:id; label:label~. PK campus_id, FK school_id, UQ(school_id,campus_id).
### academic_years — T/A, admin, P/M
year_id:id; school_id:id; label:label~; starts_at:time~; ends_at:time~; status:code~. PK year_id, FK school_id, UQ(school_id,year_id), ends_at>starts_at ; dates figées après usage ou correction administrative tracée.
### classrooms — T/A, admin, P/M
classroom_id:id; year_id:id; school_id:id; campus_id:id?; grade_code:code; name:label~. PK classroom_id, FK(school_id,year_id) academic_years, FK(school_id,campus_id) facultative, UQ(school_id,year_id,classroom_id).
### users — T/A, admin, P/M
user_id:id; status:code~; credential_ref:ref?~. PK user_id ; credential_ref OS/auth store, jamais secret ; implémentation auth locale séparée, pas de rôle issu de l'UI.
### teacher_memberships — T/A, admin, P/M
teacher_membership_id:id; user_id:id; school_id:id; starts_at:time; ends_at:time?~; role:code; status:code~. PK membership, FK user/school, UQ(school_id,teacher_membership_id), période valide.
### students — T/A, admin, P/M
student_id:id; org_id:id; display_name:label~; status:code~. PK student_id, FK org, UQ(org_id,student_id) ; pas de date naissance/adresse/contact par défaut.
### enrollments — T/A, admin, P/M
enrollment_id:id; student_id:id; org_id:id; classroom_id:id; school_id:id; year_id:id; starts_at:time; ends_at:time?~; status:code~. PK enrollment_id ; FK(org_id,student_id), FK(org_id,school_id), FK(school_id,year_id,classroom_id) ; UQ(classroom_id,enrollment_id). Transfert = nouvelle inscription ; chevauchement selon politique, pas d'écrasement historique.
### classroom_teachers — T/A, admin, P/M
classroom_teacher_id:id; classroom_id:id; school_id:id; year_id:id; teacher_membership_id:id; starts_at:time; ends_at:time?~. PK classroom_teacher_id ; FK scopes class/teacher ; UQ(classroom_id,teacher_membership_id,starts_at) ; intervalle contenu dans membership.
### workstations — T/S/A, coordinateur/local, R/O
workstation_id:id; installation_id:id; public_key_ref:ref?~; status:code~. PK workstation_id, UQ installation_id ; jamais IP comme identité ni clé privée en DB.
### external_systems — T/A, admin, R/O
system_id:id; kind:code; trust_ref:ref?~; config_ref:ref?~; status:code~. PK system_id ; coffre OS pour credentials ; URL/clé non arbitraire.
### identity_mappings — T/A, admin, P/M
mapping_id:id; system_id:id; source_tenant_id:ext; namespace_scope:ext; entity_type:code; external_id:ext; local_id:id; mapping_version:seq; status:code~. PK mapping_id, FK system ; UQ(source système/tenant/namespace/type/external_id,version) ; partial UQ mapping actif par source. Vérifier type et scope cible en transaction, pas FK polymorphe fictive ; nouvelle version en cas de remap.
### roster_imports — T/A, admin, P/O
import_id:id; system_id:id; source_tenant_id:ext; namespace_scope:ext; snapshot_id:ext; source_revision:seq; digest:hash; status:code~; created_at:time; applied_at:time?~. PK import_id ; FK system ; UQ(source qualifiée,snapshot_id) ; delta/version et intégrité contrôlés ; aucun roster dans logs.
### policy_versions — T/S/A, autorité, R/O
policy_id:id; version:seq; kind:code; scope_id:id; settings:json; digest:hash; created_at:time. PK(policy_id,version). Contrat politique versionné exact, type/scope autorisés et settings non exécutables.
### recipient_scopes — T/S/A, coordinateur/local, R/O
recipient_scope_id:id; session_id:id; kind:code; status:code~. PK recipient_scope_id ; FK session ; UQ(session_id,recipient_scope_id) ; ledger logique indépendant du poste/IP.

## 3. Séances, affectations et autorités
### lab_sessions — T/S/A, coordinateur/local, P/M
session_id:id; school_id:id?; classroom_id:id?; year_id:id?; teacher_membership_id:id?; mode:code; status:code~; policy_id:id; policy_version:seq; started_at:time?~; closed_at:time?~; lock_version:seq=0~. PK session_id ; FK policy pair ; scope class all-or-none, FK class et teacher composites lorsqu'ils existent localement. Classe exige enseignant autorisé ; S reçoit projection minimale vérifiée du scope, pas faux roster. Mode autonome explicite.
### session_groups — T/S/A, coordinateur/local, P/M
group_id:id; session_id:id; label:label~; membership_version:seq=0~; frozen_at:time?~. PK group_id, FK session, UQ(session_id,group_id). Freeze interdit modification des membres.
### session_group_members — T/S/A, coordinateur/local, P/M
member_id:id; group_id:id; enrollment_id:id?; student_id:id?; participant_snapshot:json; role:code; ordinal:seq. PK member_id, FK group, UQ(group_id,member_id), UQ(group_id,ordinal). Si roster présent, cohérence enrollment/student/class ; snapshot minimal, figé après freeze.
### session_assignments — T/S/A, coordinateur/local, R/M
assignment_id:id; group_id:id; content_reference_id:id; policy_id:id; policy_version:seq; status:code~; lock_version:seq=0~. PK assignment_id ; FK group/content/policy pair ; UQ(group_id,assignment_id). Rubric dans référence de contenu exacte, pas deuxième valeur modifiable. Groupe figé avant grant.
### session_authorities — T/S/A, coordinateur/local, R/O
authority_id:id; session_id:id; owner_workstation_id:id; generation:seq; status:code~; issued_at:time; retired_at:time?~; predecessor_id:id?. PK authority_id ; FK session/owner ; UQ(session_id,authority_id), UQ(session_id,generation) ; prédécesseur même scope ; partial UQ active ou transferring/session ; transfert contrôlé, pas failover timeout.
### attempt_authorities — S/A, propriétaire tentative, R/O
authority_id:id; attempt_id:id; owner_workstation_id:id; generation:seq; status:code~; issued_at:time; retired_at:time?~; predecessor_id:id?. PK authority_id ; FK attempt/owner ; UQ(attempt_id,authority_id), UQ(attempt_id,generation), prédécesseur même scope ; partial UQ active ou transferring/attempt ; ne garantit pas autorité distribuée.
### attempt_grants — T/S/A, coordinateur/local, R/M
grant_id:id; assignment_id:id; attempt_id:id; authorized_owner:id; policy_id:id; policy_version:seq; status:code~; issued_at:time. PK grant_id ; FK assignment/owner/policy ; UQ attempt_id et UQ(assignment_id,attempt_id,grant_id), ID réservé sans FK vers tentative distante/inexistante.
### submission_grants — T/S/A, coordinateur/local, R/M
grant_id:id; assignment_id:id; authorized_attempt_id:id; recipient_scope_id:id; policy_id:id; policy_version:seq; supersedes_submission_id:id?; status:code~; issued_at:time. PK grant_id ; FK assignment/scope/policy ; UQ(recipient_scope_id,grant_id), UQ(grant_id,assignment_id,authorized_attempt_id,recipient_scope_id). Vérifier attempt grant et session, supersedes référence historique par valeur (pas FK distante). Autorisation d'un slot, pas remise elle-même.
### session_commands — T/S/A, coordinateur/local, R/O
command_id:id; session_id:id; authority_id:id; target_workstation_id:id; sequence:seq; command_type:code; payload:json; issued_at:time; expires_at:time. PK command_id ; FK(session_id,authority_id), FK target workstation, UQ(authority_id,sequence). Commande immuable ; autorisation cible dans séance, authentification, expiration et limite de taille, type fermé. Résultat séparé.
### command_executions — T/S/A, destinataire, R/O
command_id:id; workstation_id:id; outcome:code; executed_at:time; result_ref:ref?. PK(command_id,workstation_id) ; FK command/workstation, destinataire exact ; résultat terminal immuable, ACK transport distinct.

## 4. Exécution et preuve
### experiment_attempts — S/A, propriétaire tentative, R/W
attempt_id:id; assignment_id:id; grant_id:id; display_number:seq?; status:code~; lock_version:seq=0~; created_at:time; started_at:time?~; completed_at:time?~. PK attempt_id ; FK assignment et composite(assignment_id,attempt_id,grant_id) ; UQ grant_id et UQ(assignment_id,attempt_id). Numéro affiché != identité.
### run_execution_manifests — S/A, propriétaire, R/W
manifest_id:id; content_reference_id:id; resolved_dependency_digest:hash; runtime_version:ver; schema_version:seq; payload_digest:hash; immutable_payload:blob. PK manifest_id ; FK content reference. Contrat exact solver/model/options/RNG/initial state dans payload, non dupliqué en colonnes inutiles.
### simulation_runs — S/A, propriétaire, R/W
run_id:id; attempt_id:id; execution_manifest_id:id; status:code~; created_at:time; ended_at:time?~; recovery_origin_ref:json?. PK run_id, FK attempt/manifest, UQ(attempt_id,run_id), UQ execution_manifest_id ; partial UQ active ou transferring/attempt. Créer manifest puis run dans même tx.
### execution_epochs — S/A, propriétaire, R/W
epoch_id:id; run_id:id; origin_epoch_id:id?; origin_revision:seq?; origin_checkpoint_digest:hash?; status:code~; created_at:time; retired_at:time?~. PK epoch_id, FK run, UQ(run_id,epoch_id) ; trio origine tout-ou-rien, FK(run_id,origin_epoch_id) si présent ; pas FK checkpoint ; partial UQ active/run.
### state_checkpoints — S/A, propriétaire, R/K
run_id:id; epoch_id:id; revision_number:seq; schema_version:seq; codec:code; simulation_time:num; payload:blob; payload_digest:hash; byte_size:size; created_at:time. PK(run_id,epoch_id,revision_number) ; FK(run_id,epoch_id), longueur/hash exacts, temps scientifique fini non négatif ; pins et rétention. Aucune ligne par frame.
### measurement_evidence — S/A, moteur via propriétaire, R/W
evidence_id:id; attempt_id:id; run_id:id; epoch_id:id; revision_number:seq; instrument_entity_id:code; component_slot:code; measurement_channel_id:code; reading_sequence:seq; capture_command_id:id; quantity_code:code; unit_code:code; model_value:num?; displayed_value:num?; displayed_text:label; reading_status:code; context_schema_version:seq; instrument_context:json; simulation_time:num; captured_at:time. PK evidence_id, UQ(attempt_id,evidence_id), UQ(run_id,epoch_id,capture_command_id), FK(attempt_id,run_id), FK(run_id,epoch_id). Aucune FK checkpoint ; preuve immuable, valeurs finies, statut et contexte selon métrologie, token présenté validé.
### student_observations — S/A, propriétaire, P/W
observation_id:id; attempt_id:id; evidence_id:id?; prompt_ref:code?; value_type:code; typed_value:json?~; unit_code:code?~; text:text?~; recorded_at:time; lock_version:seq=0~. PK observation_id ; FK attempt obligatoire même si mesure absente, FK(attempt_id,evidence_id) ; union typée, dimension et texte simple. Observation libre possible ; aucune mutation des versions figées.
### scientific_journal — S/A, propriétaire, R/K
run_id:id; epoch_id:id; event_sequence:seq; event_type:code; command_id:id?; revision:seq; simulation_time:num; schema_version:seq; payload:json. PK(run_id,epoch_id,event_sequence), FK(run_id,epoch_id). Append-only, sélection selon couverture, ni PII, ni événements graphiques par frame.

## 5. Rapports et émission
### reports — S/A, propriétaire, P/W
report_id:id; attempt_id:id. PK report_id ; FK attempt ; UQ attempt_id, UQ(attempt_id,report_id).
### report_revisions — S/A, propriétaire, P/W
report_revision_id:id; report_id:id; attempt_id:id; revision_number:seq; status:code~; lock_version:seq=0~; schema_version:seq; body:json~; body_digest:hash?~; frozen_at:time?~. PK revision, FK(attempt_id,report_id), UQ(report_id,revision_number), UQ(attempt_id,report_revision_id). Un draft actif candidat ; freeze impose digest et date, body contient snapshot des observations ; protéger parent et enfants.
### report_evidence — S/A, propriétaire, R/W
report_revision_id:id; attempt_id:id; evidence_id:id; purpose:code; ordinal:seq. PK(revision,evidence,purpose), FK(attempt_id,report_revision_id), FK(attempt_id,evidence_id), UQ(report_revision_id,ordinal) ; aucune modification/ajout/retrait enfant figé hors purge autorisée.
### submissions — S/A, propriétaire, P/W
submission_id:id; grant_id:id; recipient_scope_id:id; assignment_id:id; attempt_id:id; report_revision_id:id; bundle_digest:hash; created_at:time; delivery_status:code~. PK submission_id ; UQ(recipient_scope_id,grant_id), FK grant composite scope, FK(attempt_id,report_revision_id), FK(assignment_id,attempt_id) ; vérifier frozen et propriétaire. Transaction bundle/outbox.
### submission_bundles — S/A, propriétaire, P/W
submission_id:id; schema_version:seq; byte_size:size; exact_payload:blob. PK/FK submission_id ; digest autoritaire parent submissions.bundle_digest, pas doublon ; longueur et hash vérifiés, octets figés.
### outbox_messages — T/S/A, émetteur, R/O
message_id:id; sender_scope:id; recipient_scope:id; stream_id:id; seq:seq; message_type:code; submission_id:id?; payload:blob?; state:code~; next_attempt_at:time?~; attempt_count:seq=0~; created_at:time. PK message_id, UQ(sender_scope,stream_id,seq) ; FK submission facultative ; exactement une source durable de payload selon type, ne pas recopier bundle ; pending jamais purgé par TTL.
### delivery_attempts — T/S/A, émetteur, R/O
delivery_id:id; message_id:id?; submission_id:id?; channel:code; attempted_at:time; outcome:code. PK delivery_id ; au moins une source, FK locales si présentes et cohérentes ; USB peut référencer submission seule ; journal borné sans payload.
### delivery_receipts — S/A, émetteur, R/W
receipt_id:id; submission_id:id; recipient_scope:id; digest:hash; accepted_at:time; authenticated_receipt:blob. PK receipt_id ; FK submission ; scope/digest et authenticité vérifiés ; immuable, réception != admission.

## 6. Réception et évaluation
### inbox_messages — T/S/A, destinataire, R/O
receiver_scope:id; sender_scope:id; message_id:id; stream_id:id; seq:seq; digest:hash; received_at:time; outcome:code; outcome_ref:id?. PK(receiver_scope,sender_scope,message_id) ; UQ(receiver_scope,sender_scope,stream_id,seq), message_id non réutilisable entre streams ; référence résultat typée validée au domaine ; même identité/stream/seq/digest retourne résultat, divergence conflit.
### received_submissions — T/A, coordinateur/local, P/M
received_id:id; recipient_scope_id:id; submission_id:id; grant_id:id; assignment_id:id; remote_attempt_id:id; digest:hash; schema_version:seq; received_at:time; admission_status:code~; conflict_status:code?~. PK received_id ; FK assignment/grant scope ; UQ(recipient_scope_id,submission_id), UQ(recipient_scope_id,grant_id), UQ(assignment_id,received_id). Pas FK remote attempt ; conflit n'écrase pas original.
### received_bundles — T/A, coordinateur/local, P/M
received_id:id; exact_payload:blob; byte_size:size. PK/FK received_id ; digest parent, exact bytes ; indépendant de world distant.
### received_evidence — T/A, projection, R/M
received_id:id; evidence_id:id; quantity_code:code; unit_code:code; displayed_text:label; reading_status:code; ordinal:seq. PK(received_id,evidence_id), FK received_id ; projection reconstruisible de bundle, provenance complète dans bundle.
### received_participants — T/A, projection, P/M
received_id:id; member_id:id; participant_snapshot:json. PK(received_id,member_id), FK received_id ; vérifier groupe historique ; jamais créer étudiant fictif.
### acceptance_receipts — T/A, coordinateur/local, R/M
receipt_id:id; received_id:id; recipient_scope:id; digest:hash; committed_at:time; signed_receipt:blob. PK receipt_id ; FK received_id, UQ received_id ; scope/digest match, octets prêts avant commit, émis seulement après commit ; protocole authentifié à spécifier.
### official_submission_selections — T/A, enseignant, P/M
assignment_id:id; received_id:id~; lock_version:seq=0~; selected_by:id~; selected_at:time~. PK assignment_id ; FK(assignment_id,received_id), FK user ; seulement reçu admis, autorisé, remplacement/retrait avec historique transactionnel.
### selection_history — T/A, enseignant, P/M
selection_id:id; assignment_id:id; received_id:id?; supersedes_id:id?; decision:code; at:time; actor_id:id. PK selection_id ; FK assignment et received composite si présent ; UQ(assignment_id,selection_id), prédécesseur même affectation ; retrait peut avoir reçu null ; audit immuable.
### evaluations — T/A, enseignant, P/M
evaluation_id:id; received_id:id; rubric_ref:code; status:code~. PK evaluation_id ; FK received ; UQ received_id (une évaluation logique baseline), UQ(evaluation_id,received_id). Rubric exact de provenance.
### evaluation_revisions — T/A, enseignant, P/M
evaluation_revision_id:id; evaluation_id:id; revision_no:seq; status:code~; author_id:id; score_scaled:seq?~; scale:scale?~; max_score_scaled:seq?~; finalized_at:time?~; supersedes_revision_id:id?; lock_version:seq=0~. PK revision ; FK evaluation/author ; UQ(evaluation_id,revision_no), UQ(evaluation_id,evaluation_revision_id), prédécesseur même évaluation ; triple score tout-ou-rien, score<=max, max>0 si noté ; un draft ; freeze enfants.
### evaluation_items — T/A, enseignant, P/M
evaluation_revision_id:id; criterion_code:code; score_scaled:seq?~; max_score_scaled:seq?~; scale:scale?~; feedback:text?~; evidence_id:id?. PK(revision,criterion), FK revision ; preuve même received_id vérifiée dans transaction (FK composite physique à évaluer), triple score cohérent, critère exact rubric. Figé avec parent.
### individual_results — T/A, enseignant, P/M
result_id:id; evaluation_revision_id:id; group_member_id:id; score_scaled:seq?; scale:scale?; max_score_scaled:seq?; attribution_policy_id:id; attribution_policy_version:seq; officialization_status:code~. PK result_id, FK revision/member/policy pair ; UQ(revision,group_member_id) ; vérifier participant accepté du groupe historique ; attribution explicite, triple score, valeurs immuables à finalisation ; officialisation séparée.
### grade_publications — T/A, connecteur, P/M
publication_id:id; result_id:id; system_id:id; destination_scope:ext; external_assessment_ref:ext; result_version:seq; idempotency_key:hash; payload:blob; state:code~; next_attempt_at:time?~; supersedes_publication_id:id?. PK publication_id ; FK result/system ; UQ(system_id,destination_scope,idempotency_key), supersedes même destination/assessment/élève ; payload figé, note individuelle autorisée, pas réseau dans tx.

## 7. Contenu, licences et opérations
### content_releases — T/S/A, éditeur/installer, R/C
release_id:id; pack_code:code; version:ver; manifest_digest:hash; resolved_dependency_digest:hash; schema_version:seq; status:code~. PK release_id, UQ(pack_code,version) ; provenance immuable, état local seulement.
### content_references — T/S/A, éditeur/importer, R/C
reference_id:id; release_id:id?; pack_code:code; pack_version:ver; pack_digest:hash; experiment_code:code; experiment_version:ver; variant_code:code; rubric_ref:code; manifest_ref:hash. PK reference_id, FK release facultative ; UQ tuple exact pack/version/digest/experience/version/variant/rubric/manifest. Vérifier correspondance release si liée ; utilisable sans pack installé.
### installed_packs — T/S/A, installer, R/C
installation_pack_id:id; release_id:id; platform_artifact_digest:hash; state:code~; activated_at:time?~. PK installation_pack_id ; FK release ; UQ(release_id,platform_artifact_digest). Activation unique par profil/pack à matérialiser au DDL, ancien pack épinglé si nécessaire.
### content_catalog_index — T/S/A, projection, U/C
reference_id:id; localized_metadata:json~; grade_code:code~; subject_code:code~; availability:code~. PK/FK reference_id ; léger et reconstruisible depuis contenu vérifié.
### asset_objects — T/S/A, installer, R/C
sha256:hash; byte_size:size; storage_ref:ref; verified_at:time?~. PK sha256 ; chemin dérivé hash, pas entrée arbitraire, octets immuables, pins/backup/GC.
### pack_asset_references — T/S/A, installer, R/C
release_id:id; asset_digest:hash; purpose:code. PK(release_id,asset_digest,purpose), FK release/asset ; relation immuable, pas cascade destructrice.
### installation_operations — T/S/A, installer, R/O
operation_id:id; release_id:id; state:code~; staging_ref:ref; created_at:time; failure_code:code?~. PK operation_id ; FK release, staging géré ; durabilité avant référence, récupération crash.
### license_grants — T/S/A, émetteur/local verifier, R/O
grant_id:id; issuer:code; subject_ref:ext; product_key:code; plan_key:code; device_id:ext; format_version:seq; signed_entitlement:blob; issued_at:time; expires_at:time; verification_key_ref:ref?~; status:code~. PK grant_id=jti ; octets Ed25519 v1 autoritaires, claims indexés dérivés et revérifiés ; iat/exp convertis sec→ms ; aucun kid ou second certificat fictif, aucune clé serveur.
### activations — T/S/A, local verifier, R/O
activation_id:id; grant_id:id; installation_id:id; installed_at:time; status:code~. PK activation_id, FK grant, UQ(grant_id,installation_id) ; vérifier device/droits ; pas preuve cryptographique possession ni issuer distinct.
### schema_migrations — T/S/A, migration runner, R/O
version:seq; checksum:hash; applied_at:time; app_version:ver. PK version ; append-only ; checksum mismatch = fail.
### backup_records — T/S/A, opérateur backup, R/O
backup_id:id; created_at:time; manifest_digest:hash; state:code~; location_ref:ref. PK backup_id ; référence gérée, manifest/restore vérifiés ; backup hérite classification maximale.
### retention_policy_versions — T/S/A, admin, R/O
policy_id:id; version:seq; scope_id:id; settings:json; approval_ref:ref?. PK(policy_id,version) ; politique immuable autorisée ; pas purge non approuvée.
### group_progress_view — T/A, projection, R/E
group_id:id; run_id:id?~; epoch_id:id?~; revision:seq?~; observed_at:time~; progress:json~; freshness:code~. Clé group_id, projection RAM par défaut ; state identity tout-ou-rien, pas FK remote run ; remplacer selon flux causal autorisé, pas horloge seule ; aucun historique heartbeat.

## 8. Arbitrages et normalisation
- policy_versions et recipient_scopes matérialisent les références de politiques et destinataire logique déjà prévues par P-01/P-02. Les scopes nécessaires ne sont jamais NULL ; profils S utilisent des projections de contexte autorisées à concevoir précisément en DDL.
- FK composite exige UQ parent exact. Scope redondant seulement s'il permet contrainte utile ; FK facultative ne court-circuite pas la FK scope obligatoire. Les noms de clés dans le texte sont abrégés ; le DDL doit utiliser les noms exacts et tests négatifs.
- Rubric d'affectation portée par content_references, digest bundle par parent, paramètres non indexés dans manifest ; pas de duplication d'autorité. Evaluation rubric explicite vérifiée contre provenance.
- Les champs de scopes, droits et identités de messages ne sont pas fiables parce qu'ils sont dans un JSON signé par un poste élève. Vérifier origine, autorisation et appartenance ; intégrité ne prouve pas vérité scientifique.
- DDL doit ajouter contraintes de statut par relation, partial UNIQUE, vérification NULL, transitions et immutabilité des enfants figés, contrôle optimiste, clés composites. Types et longueurs de payload sont à valider par schémas et mesure. Pas de promesse de couverture complète des champs internes de payload pour TP dont fiche non validée.
- Avant migration : tests des profils T/S/A, restauration, isolation tenant/session, lecture de rapport sans pack installé, réception sans run local, suppression contrôlée et sécurité des sauvegardes. Aucun déploiement.

## 9. Vérification documentaire
Lecture de retour depuis GitHub le 2026-12-01 : 68 relations/projections et 470 attributs analysés, couverture 66/66 des relations MLD recensées, deux explicitations (policy_versions et recipient_scopes), aucun nom d'attribut dupliqué par relation, types et syntaxe de nullabilité/défaut reconnus. Validation de structure documentaire uniquement ; pas de DDL, preuve FK, test SQL, performance ou audit OWASP exécuté dans cette étape. Le premier contrôle a signalé sha256 car le parseur omettait les chiffres dans les noms ; le parseur a été corrigé, pas le nom métier.


## Delta physique proposé — incrément 3B (2026-12-01)
Voir [MPD §9](PHYSICAL_DATA_MODEL.md) et [PR #37](https://github.com/Trigenys/Virtual-Learn/pull/37). Le prototype T introduit admission_decisions (received_id PK, actor_id, decision, at, reason) et result_decisions (decision_id PK, result_id, actor_id, decision, at, selection_id, supersedes_id), historiques immuables. Les décisions officielles sont dérivées du head de selection_history (vue official_submission_selections : assignment_id, received_id, selection_id, selected_by, selected_at) plutôt que d'une deuxième table mutable ; selection_id sert de jeton de concurrence. evaluations.status et individual_results.officialization_status sont dérivés, evaluation_revisions.created_at est explicite. received_participants référence le groupe historique et sa projection vérifiée ; evaluation_items.evidence_id, received_evidence et grade_publications restent à implémenter lorsque les contrats portables sont complets. Ces écarts sont candidats à ratifier, non un changement implicite du contrat MLD ou du périmètre produit. Les notes individuelles ne sont ni automatiques ni publiées à un service externe. La vue vw_current_student_enrollments filtre les états actifs ; le repository ajoute les bornes de date et scope d'accès. Aucun transfert inter-tenant automatique. Tests locaux et limites détaillés dans le MPD.

## Delta physique proposé — interopérabilité 3D (2026-12-01)
Voir [MPD §11](PHYSICAL_DATA_MODEL.md). external_scopes (scope_id PK, system_id FK, source_tenant_id, namespace_scope, org_id, school_id ; FK composite org/school ; UQ system/tenant/namespace) normalise le périmètre externe. identity_mappings et roster_imports référencent scope_id au lieu de répéter la clé source. Mapping actif unique dans les deux sens par type/scope, version croissante, types candidats school/classroom/student/enrollment. Roster_imports ajoute mode complete/delta et reste staged/validated/rejected ; aucun import applied avant use case réel. grade_publications conserve scope_id, student_mapping_id, enrollment_mapping_id, external_assessment_ref, publication_version (indépendante de révision de note), idempotency_key, payload, created_at, supersedes_publication_id, état exclusivement blocked ; aucune transmission ni contrat externe validé. Les contrats canoniques et received_evidence restent à compléter. Voir limites, autorisation et tests dans le MPD. Delta candidat, sans ratification métier.


## Delta portable bundle — incrément 3E (2026-12-01)
Le [MPD §12](PHYSICAL_DATA_MODEL.md) et la PR #37 matérialisent un contrat structurel expérimental v2 : body/révision, références exactes du contenu, identités/ordinaux des membres, liens avec usage/ordinal, observations, preuves complètes et manifests/run/epoch/origines sélectionnés, lineage du grant. Le v1 IDs-seuls est une fixture, non un contrat final. Format numérique int64 décimal et binary64 hex, borne 8 Mio reçue, validation des références, digest et schéma fermé. Projection des preuves et des participants dans la transaction de réception avant ACK. received_evidence ajoute proof_json (projection dérivée du bundle, non autorité), evaluation_items.evidence_id nullable est contrôlé dans le même reçu. A/S/T composés explicitement, 58 tables physiques distinctes. Authenticité de production, métrologie, schémas internes TP, contrôle ressources en charge, et réconciliation restent ouverts ; 149/149 tests locaux structurels seulement. Voir limites et blobs dans MPD.

## Delta stockage local — 4A (2026-12-01)
asset_objects.sha256 est PK BLOB32, byte_size et verified_at initiaux ; storage_ref dérivé de l'empreinte (non persisté). pack_asset_references PK(release_id,asset_digest,purpose), index inverse (asset_digest,release_id), références immuables. CAS privé local et writer unique ; aucune suppression automatique, registre avant activation de pack, fichiers vérifiés avant commit des références. Voir MPD §13 pour preuves, limites et futurs pins/GC. Ce delta physique est proposé, pas une qualification de production.

## Delta cycle de vie packs — 4B (2026-12-01)
Voir MPD §14. pack_manifests (release_id PK, pack_code, platform, sequence, exact_manifest) et pack_dependencies (release_id, dependency_release_id) matérialisent le manifeste immuable et ses dépendances exactes ; installed_packs : identité/release/pack/platform, state verified/active/superseded, activated_at ; installation_operations : operation_id, release_id, action verified/activated, created_at. Une version active par pack/platform, séquence croissante, manifeste immuable et vue vw_active_packs. Le spike ne couvre qu'un artefact par pack/version, delta multi-plateforme, erreurs et staging durable à compléter. Trust adapter simulé ; TUF et loaders existants candidats, pas de conformité revendiquée. Pas de GC, archive importer ni catalogue complet.
