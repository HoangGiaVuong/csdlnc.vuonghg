// ============================================================
// Phase 2 — Load GenomeTag nodes
// ============================================================
// Source: genome_tags.csv   (columns: tagId, tag)
// Produces:
//   - (:GenomeTag {tagId, tag})
//
// Idempotency: MERGE on tagId (C3).
// Type coercion:
//   - tagId -> toInteger()
//   - tag   -> trimmed string
// Rows where tagId cannot be coerced are skipped.
// Small file: loaded in a single transaction.
// ============================================================

LOAD CSV WITH HEADERS FROM 'file:///genome_tags_clean.csv' AS row
WITH row
WHERE row.tagId IS NOT NULL AND row.tagId <> ''
WITH row,
     toInteger(row.tagId) AS tid
WHERE tid IS NOT NULL
MERGE (g:GenomeTag {tagId: tid})
  ON CREATE SET g.tag = trim(row.tag)
  ON MATCH  SET g.tag = trim(row.tag);
