"""SQL catalogue for the autonomous spike; parameters are bound, never interpolated.
Authorization is a caller prerequisite. These are not public endpoints.
"""
QUERIES = {
    'attempt_summary': '''SELECT * FROM vw_attempt_summary WHERE attempt_id=:attempt_id''',
    'latest_checkpoint': '''SELECT revision_number, payload_digest, byte_size FROM state_checkpoints
WHERE run_id=:run_id AND epoch_id=:epoch_id ORDER BY revision_number DESC LIMIT 1''',
    'evidence_page': '''SELECT evidence_id, captured_at FROM measurement_evidence
WHERE attempt_id=:attempt_id AND (captured_at,evidence_id)>(:after_time,:after_id)
ORDER BY captured_at,evidence_id LIMIT :page_size''',
    'epoch_lineage': '''WITH RECURSIVE lineage(run_id,epoch_id,origin_epoch_id,depth,path) AS (
 SELECT run_id,epoch_id,origin_epoch_id,0,','||hex(epoch_id)||',' FROM execution_epochs
 WHERE run_id=:run_id AND epoch_id=:epoch_id
 UNION ALL
 SELECT e.run_id,e.epoch_id,e.origin_epoch_id,l.depth+1,l.path||hex(e.epoch_id)||','
 FROM execution_epochs e JOIN lineage l ON e.run_id=l.run_id AND e.epoch_id=l.origin_epoch_id
 WHERE l.depth<64 AND instr(l.path,','||hex(e.epoch_id)||',')=0
) SELECT epoch_id,origin_epoch_id,depth FROM lineage ORDER BY depth''',
    'reading_history': '''WITH scoped AS (
 SELECT evidence_id,run_id,epoch_id,revision_number,reading_sequence,reading_status,
 displayed_value,instrument_entity_id,component_slot,measurement_channel_id,quantity_code,unit_code
 FROM measurement_evidence WHERE attempt_id=:attempt_id AND run_id=:run_id AND epoch_id=:epoch_id
 AND instrument_entity_id=:instrument AND component_slot=:slot AND measurement_channel_id=:channel
 AND quantity_code=:quantity AND unit_code=:unit AND revision_number BETWEEN :first_revision AND :last_revision
 ORDER BY revision_number,reading_sequence,evidence_id LIMIT 1001
), numbered AS (
 SELECT *, ROW_NUMBER() OVER (ORDER BY revision_number,reading_sequence,evidence_id) AS ordinal,
 LAG(reading_status) OVER (ORDER BY revision_number,reading_sequence,evidence_id) AS previous_status
 FROM scoped
) SELECT evidence_id,revision_number,reading_sequence,reading_status,displayed_value,ordinal,previous_status
 FROM numbered ORDER BY ordinal''',
}
# reading_history returns at most 1001 rows; caller must report truncation if >1000.
# LAG is history metadata, not a scientifically valid difference or interpolation.
# epoch_lineage returns at most 65 rows; a non-null origin on the last row indicates incomplete lineage.
