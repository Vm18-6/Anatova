# ANATOVA — Clinical Pharmacology Batch 01

## Contents
- `markdown/`: 10 detailed English topic summaries with section-level source IDs where mapped.
- `json/`: matching structured topic records using `anatova.medical_topic.v1`.
- `SOURCE_INDEX.md` and `SOURCE_INDEX.json`: source index and topic mapping.
- `medical_review_packet/`: numbered, line-by-line review copies for CPH-007, CPH-008 and CPH-009.
- `manifest.json`: batch metadata and file list.

## Citation practice
Section-level source IDs identify intended source support, not proof that every sentence is supported. For production RAG, store source IDs and section metadata per chunk and cite the actual retrieved passage. Do not display a citation unless the retrieved source passage supports the claim.

## Suggested ingestion
1. Validate JSON against your backend schema.
2. Store `topic_id`, `title`, `language`, `specialty`, `references`, `review_status`, `last_reviewed` and `section_sources`.
3. Chunk by heading; keep topic ID, section heading and source IDs in metadata.
4. Embed chunks and return citations from retrieved source passages.
5. Keep review status as `medical_review_required` until clinician/editor review and source-date verification are complete.

## Important
This is an educational draft, not a clinically approved knowledge base. Review the source text, local guidelines, drug labels and current evidence before production use. The summaries intentionally avoid patient-specific dosing tables.
