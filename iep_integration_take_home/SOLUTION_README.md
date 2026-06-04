# IEP Data Integration — Solution

## How to Run

```bash
cd iep_integration_take_home
python3 -m src.main
```

All outputs are written to `output/`:

| File | Description |
|------|-------------|
| `sync_summary_frontline.json` | Sync summary for frontline_like source |
| `sync_summary_siras.json` | Sync summary for siras_like source |
| `students.json` | Canonical student records (8 active + 2 inactive = 10 total) |
| `goals.json` | Canonical goal records (8 active + 3 inactive = 11 total) |
| `malformed_records.json` | 6 records dropped due to missing identity — raw CSV data for operator inspection |
| `vector_documents.jsonl` | 21 embeddable vector documents |
| `kg_nodes.csv` | 41 knowledge graph nodes |
| `kg_edges.csv` | 42 knowledge graph edges |

No external dependencies — stdlib only (`csv`, `json`, `dataclasses`, `pathlib`, `datetime`, `re`, `hashlib`).

## Data Issues Detected

**Frontline** — 4 critical errors, 12 warnings:
- Row 8 missing `frontline_student_id` (Owen Diaz) → malformed record (dropped)
- FL-G-5004 missing `goal_text` → malformed record (but not falsely inactivated — see note below)
- FL-G-5009 references non-existent student FL-9999 → malformed record
- Row 8 missing `frontline_goal_id` → malformed record
- FL-1001 appears twice (rows 2 & 7, different last names) → resolved by keeping latest timestamp (warning, not critical — deterministic resolution succeeded)
- FL-G-5001 duplicate goal ID (rows 2 & 6, different goal text) → resolved by keeping latest timestamp (warning)
- Grade format inconsistencies ("Grade 6", "04", "5th") → auto-normalized, warned
- Disability abbreviations (SLD, OHI, AUT) → auto-normalized, warned
- `casey.morgan(at)riverusd.org` → invalid email, warned
- Maya Patel missing case_manager_email → warned
- FL-G-5002 missing baseline → warned

**SIRAS** — 1 critical error, 10 warnings:
- Jamie Fox missing Local Student ID → malformed record (dropped)
- Kayden Brooks DOB = "not-a-date" → warning, imported with `dob: null`
- Kayden Brooks goal start date 2026-08-20 is after export date → warned
- Harper Stone disability inconsistency across rows ("Autism Spectrum Disorder" vs "ASD") → warned (flagged on each subsequent row)
- Name format "STONE, HARPER" → auto-normalized, warned
- Disability abbreviations (ASD, SLD) → auto-normalized, warned
- Grade format inconsistencies ("06", "5th") → auto-normalized, warned
- Priya Anand missing baseline → warned

**Diff results:**
- Frontline students: FL-1006 new, FL-1001/FL-1002/FL-1003 updated, FL-1005 (Sofia) inactivated
- Frontline goals: 3 updated, FL-G-5003 and FL-G-5005 inactivated
- SIRAS students: SR-2003 (Priya) and SR-2004 (Kayden) new, SR-2001 (Harper) updated, SR-2002 (Diego) inactivated
- SIRAS goals: 3 new (Priya's + Kayden's), 2 updated, 1 inactivated (Diego's)

**Note on "present but invalid" vs "disappeared":** FL-G-5004 is present in the current export but fails validation (missing goal_text). The diff engine does *not* treat this as "disappeared" — it tracks rejected IDs separately so a previously valid record isn't falsely inactivated just because the current version is corrupt. This matters because inactivating a record that's still in the export would lose data.

**Malformed records:** Records that fail critical validation (missing source_id, missing goal_text, orphan goals) are written to `malformed_records.json` with the full original CSV row data, giving operators visibility into what was dropped and why.

---

## Design Questions

### 1. Required vs optional fields — critical errors vs warnings

**Required fields** (missing = critical error, record dropped as malformed):
- `source_id` (student ID or goal ID) — without it we cannot deduplicate or link records
- `goal_text` — a goal with no text is meaningless
- Goal must reference an existing student — orphan goals are data integrity failures

**Optional / degraded fields** (missing = warning, record still imported):
- `dob` — an unparseable DOB like "not-a-date" is a data quality issue to flag for the vendor, but the student's identity is their source_id, not their DOB. The student is imported with `dob: null`.
- `case_manager_email` — useful but the student record is still valid without it
- `baseline` — goals can be tracked without a baseline measurement
- Format inconsistencies (grade, disability labels, name format) — the data is still usable after normalization

**Deterministic duplicate resolution** (e.g., FL-1001 appearing twice, resolved by latest timestamp) is classified as a **warning**, not a critical error. The rationale: the pipeline handled it successfully and produced a valid record. A critical error means a record was quarantined — but here nothing was lost, we just picked the newer version. It's still worth flagging so operators can investigate why the source sent duplicates.

The line I draw: **can a downstream consumer (teacher, case manager, AI feature) act on this record?** If missing a field makes the record unactionable or unlinkable, it's critical. If the record is usable but degraded, it's a warning.

### 2. Identity and idempotency

**Frontline** provides stable IDs (`frontline_student_id`, `frontline_goal_id`), so canonical IDs are `{district}:frontline:{source_id}`. Duplicates within a batch are resolved by keeping the row with the latest `frontline_last_modified_at` timestamp.

**SIRAS** provides stable student IDs (`Local Student ID`) but no stable goal ID. `Annual Goal #` is not unique — Harper Stone has two Goal #2s (both Math, different text). I generate a goal identity using `{student_id}:{annual_goal_number}:{md5_hash_of_first_50_chars_of_goal_text)[:8]}`. This is deterministic for identical inputs, so re-runs on the same data produce the same IDs and don't create duplicates.

**Known fragility**: This text-hash approach is a workaround, not a real solution. A typo fix or minor wording edit in the first 50 characters changes the hash and creates a new ID — causing the old version to appear "inactivated" and the new version to appear "created" (a false create/inactivate pair). Two genuinely different goals that share the same first 50 characters could also collide into the same ID. Note that changes *after* character 50 are still detected by the diff engine (which compares full `goal_text`), so updates aren't masked — only identity is affected. This is the single biggest reliability risk in the integration, and the right fix is asking the vendor for a stable `goal_id` column (see Q6).

**Re-run safety**: Canonical IDs and vector document IDs are deterministic (derived from source data, not random), so re-runs on the same input produce the same records and the diff engine classifies everything as "unchanged." Batch summary IDs (`batchId`) are intentionally unique per run for audit trail purposes.

### 3. Disappeared records — delete vs inactivate

Records present in `previous/` but absent from `current/` are treated as **inactivated**, not deleted. This is a deliberate choice:

- **Soft deletes preserve history.** A student disappearing from an export might mean they transferred, graduated, or the export filter changed — not that they never existed.
- **Downstream consumers need to know.** A vector doc or graph node shouldn't silently vanish; it should be marked inactive so queries can filter appropriately.
- **It's reversible.** If the record reappears in the next export (e.g., export filter was wrong), we just flip it back to active.

In the sync summary, disappeared records are counted under `studentsInactivated` / `goalsInactivated`. Inactivated records are written to the canonical output with `record_status: "inactive"` (students) or `goal_status: "Inactive"` (goals), preserving their `last_modified` timestamp from the previous snapshot.

**Known limitation — reactivation**: The pipeline is stateless (no database between runs). If a student disappears in one run and reappears in the next, they are classified as "created" rather than "reactivated", and the history of their inactive period is lost (the previous output is overwritten). In production, we'd address this by either joining against prior output files or persisting to a database, allowing us to detect returning records by `source_id` and flip them back to active instead of creating duplicates.

### 4. Vector DB vs knowledge graph — what goes where and why

**Vector DB** stores unstructured text for semantic search and retrieval-augmented generation (RAG):
- **Student profiles**: natural language summaries combining name, grade, disability, accommodations, case manager — useful for "find students like X" queries
- **Goal text + baseline**: the richest unstructured content in the dataset — useful for "find similar goals" or "suggest a goal for a student with X profile"
- Each document gets a deterministic `document_id` (e.g., `frontline_like:RIVER_USD:student:FL-1001:profile`) so re-runs upsert rather than duplicate
- Metadata (district, grade, disability) enables filtered vector search

**Knowledge graph** stores structured relationships for traversal queries:
- **Student → Goal**: "what goals does this student have?"
- **Staff → Student**: "which students does Jordan Lee manage?"
- **Student → Accommodation**: "which students have extended time?" or "what accommodations does this student have?"
- These are questions where you need exact relational lookups, not fuzzy semantic similarity

**The split**: if the question is "find me something *similar*," use vectors. If the question is "show me the *exact* relationships," use the graph. Goal *text* goes in vectors; the *fact that student X has goal Y* goes in the graph. In practice you'd combine them — e.g. use the graph to narrow candidates ("students with extended time") then use vector similarity within that subset ("find a reading goal similar to Ava's").

**What we'd add in production:**

*Vector documents:*
- Separate fields for Elasticsearch compatibility (goal_text, baseline, student_name as independent searchable fields instead of one combined text string)
- Explicit field type mappings (keyword vs text vs integer) for efficient filtering and aggregation
- Inactive record handling — either exclude inactive records from the index or add a status filter so queries default to active records only

*Knowledge graph:*
- Properties on nodes — student nodes should carry grade, disability, school, status (active/inactive) so you can filter directly in graph queries without joining back to a relational store
- Properties on edges — timestamps, school year, status so you can do time-scoped traversals ("who was Jordan's caseload last year?")
- More edge types — Student → School, Student → District, Goal → Goal Area (as a category node for aggregation queries like "how many Math goals district-wide?")
- Inactive record handling — mark nodes/edges with status so graph queries can filter by active vs inactive
- Load into Neo4j (or similar) with Cypher LOAD CSV; the current node/edge CSV format maps directly

### 5. What to generalize after 2–3 more districts

**Would generalize:**
- **Parser registry / config-driven mapping**: Each source system gets a config file that maps column names → canonical fields, specifies date formats, delimiter patterns, and ID generation strategy. New districts become config, not code.
- **Normalizer dictionaries**: The disability and goal area mappings would move to external lookup tables that ops can update without code changes.
- **Validation rule engine**: Rules like "field X is required" or "field Y must match regex Z" would become declarative config rather than if-statements.
- **Batch orchestration**: Scheduling, SFTP download, retry logic, alerting on critical errors.

**Intentionally not built yet:**
- No database — JSON/CSV output is sufficient to prove the data model works
- No SFTP/scheduling — the assignment says to assume files are already downloaded
- No cross-source deduplication (matching FL-1001 to SR-2001 if they're the same student) — this is a major feature that needs careful design around match confidence
- No embedding API calls — we emit the documents, actual embedding is a deployment concern
- No UI for reviewing quarantined records — would be important in production

### 6. What I'd push back on with the district or vendor

- **SIRAS: no stable goal ID.** I'd ask the vendor to add a unique `goal_id` column. Deriving identity from text hashes is fragile — a typo fix changes the ID. This is the single biggest reliability risk in the current integration.
- **SIRAS: "not-a-date" in DOB.** This suggests the export has no validation. The student is still imported (with `dob: null`) since their identity doesn't depend on DOB, but the data quality issue remains. I'd ask: is this a one-off data entry error, or does the system allow free-text dates? If the latter, we need the vendor to enforce date formatting at export time.
- **Frontline: duplicate IDs in the same batch.** FL-1001 appearing twice with different last names suggests either a data entry error or a merge/split that wasn't properly handled. I'd ask the district to clarify whether this is a name change (expected) or a data corruption (fix at source).
- **Inconsistent disability labels across sources.** "SLD" vs "Specific Learning Disability" vs "Specific learning disability" — I'd push for the vendor to use IDEA disability category codes or at minimum a controlled vocabulary.
- **Missing case manager emails.** If we need to notify case managers, we need reliable contact info. I'd ask the district to require email in their IEP system.
- **Export timing.** Both sources export at different times (frontline at 08:00 UTC, SIRAS at 22:00 UTC). I'd confirm whether we should treat these as the same logical snapshot or handle them as independent.

### 7. AI tools usage

I used Claude Code (Anthropic's CLI) to assist with implementation. My process:
- **Planning**: I designed the canonical model, identified all data quality issues, and planned the architecture before generating any code
- **Review**: I examined every CSV file manually to identify the data issues, then verified the code correctly detects each one
- **Testing**: I ran the pipeline and verified all output files against expectations — checking that the right records were quarantined, warnings were correctly classified, diff counts matched, and output formats matched the provided schemas
- **Modifications**: I adjusted normalizer mappings, validation logic, and edge cases based on what I observed in the actual data (e.g., the SIRAS duplicate Goal #2 disambiguation strategy)
