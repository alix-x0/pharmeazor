# agent.md — Pharmeazor remediation tracker

> Working file for AI agents. Human-facing deliverables are the `evaluation/*.md`
> reports. Keep this file in sync when you change code, rerun an evaluation, or
> finish a task. **Do not commit generated indexes or secrets.**

**Repository:** `F:\pharmeazor`
**Branch:** `ali`
**Started:** 2026-12-09 (continuation of the "RRF hybrid underperforms" session)
**Scope:** everything except the frontend (user instruction).

---

## 0. Goal

Fix the issues raised in the professor's review of the RAG evaluation:

1. Hybrid RRF scores below dense and BM25.
2. Only retrieval is measured; generated answers are not scored (exact / partial /
   false / abstention), and LLM-only citations were hardcoded to 0.
3. Rules and graph quality are not quantified.
4. Compliance: repository/proof metadata, exact model IDs, per-person
   attribution, "already in place" wording, missing `collection_date`,
   ANSI Thésaurus version, frontend trace/dose status.
5. The 9 "excluded" ground-truth questions are not explained.

---

## 1. Environment / how to run

```powershell
cd F:\pharmeazor
$env:PYTHONIOENCODING = 'utf-8'

# venv used by every command
.\.venv\Scripts\python.exe -V          # Python 3.14.3
# torch 2.14.1+cu126, CUDA available, BGE-M3 cached

# 50-question retrieval evaluation (GPU, ~10 min; writes 01 + 02)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_all_modes_eval

# Answer-level evaluation (Groq; ~20 min for 12 x 2 answers)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation

# Re-score stored answers only (Groq; ~2-5 min, no regeneration)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation --rejudge

# Ground-truth reconciliation / provenance / fusion tuning
.\.venv\Scripts\python.exe -m evaluation.scripts.reconcile_ground_truth
.\.venv\Scripts\python.exe -m evaluation.scripts.backfill_collection_dates
.\.venv\Scripts\python.exe -m evaluation.scripts.tune_fusion

# Tests
.\.venv\Scripts\python.exe -m unittest discover -v
```

Notes:

- Qdrant runs in **local disk mode** (`ai_api/Retrieval/vector_search/qdrant/storage`).
  The HTTP server on `127.0.0.1:6333` is not running; the client falls back to disk.
- Groq model: `openai/gpt-oss-120b` (reasoning model — keep `max_tokens` generous;
  300 was truncating judge JSON).
- Never hardcode citations or scores. Cite the artefact that contains the number.

---

## 2. Root causes found (diagnosis)

| # | Defect | Evidence | Fix status |
| :-- | :--- | :--- | :--- |
| 1 | RRF `k=60` + 9 candidates makes presence in both lists beat rank-1 in one list. Fusion behaves like an intersection. | `rrf_fusion.py`; `N3-07` hybrid = 3 x DOLIPRANE while semantic top-1 = metronidazole | **Done**: `k=5`, dense:bm25 = 2:1, pool = limit x 4, document-level aggregation |
| 2 | No document dedup: 3 chunks of one file fill the Top-3. | 18/37 hybrid questions had duplicates in Top-3 | **Done**: key `(dossier, file_name)`, best chunk per document |
| 3 | Evaluation stops at retrieval; answers not scored. | old script only called `pipeline.search`, citations hardcoded `0` | **Done**: `06_evaluation_reponses.md` + `answer_evaluation.json` |
| 4 | "GraphRAG + rules R0-R6" not what was measured. | eval called `GraphRetriever.retrieve` only; rules live in `ask_orchestrator` | **Done**: 01/02 now use the stored live Neo4j run (raw Cypher, no rules); the local graph is deleted |
| 5 | Chart/GT granularity: exact file path vs sibling monograph. | 10 references absent; 29 questions have at least one exact; 8 have none; 37 resolvable | **Done**: three scopes (`strict` 27/37, `any_exact` 29/37, `resolved` 37/37) + reconciliation JSON |
| 6 | Rules not aggregated. | counters were per-request strings | **Done**: `rule_metrics.py`, counters in response, aggregated in 06 |
| 7 | `collection_date` absent / Thésaurus version unknown. | source JSON has no field; chunker defaulted to `""` | **Done**: schema in `chunking.py`, manifest + backfill script, `not_recorded` |
| 8 | `04_live_neo4j_vs_llm.md` was accidentally deleted during the session, while 01/02/03 still link to it. | `git status` showed `D` | **Done**: restored from HEAD + historical-note header |
| 9 | LLM judge truncated its own JSON (300 tokens, greedy regex) -> heuristic fallback for long answers. | 9/12 `llm_only` labels were heuristic | **Done**: balanced JSON extraction, 600 tokens, 2 attempts, `--rejudge`; rejudge run completed and `06` regenerated |
| 10 | The "Résolu" table in `01` and the synthesis row in `02` used the expected paths instead of the resolved paths, so both showed 22/37 instead of 26/37. | `resolved_gt["document"]` vs `resolved_gt["resolved"]` | **Done**: `_metric_table(..., resolved_view=True)` and `02` now use the `resolved` arrays; reports re-rendered from the stored JSON |
| 11 | Numeric rule stats recorded `blocked = 0` even when the answer was blocked. | `rule_stats` initialised before the block branch | **Done**: `apply_numeric_verification` sets `blocked = 1`; `aggregate_and_write` normalises old stored runs from `numeric.blocked` |
| 12 | `02` claimed "11 vignettes N3 + 1 question N1" for the multihop subset, but only 10 GT questions carry the tag. | hardcoded sentence | **Done**: the count is now derived from `mh_gt_rows` (10 N3 vignettes) |
| 13 | `02` still said "règles R0–R6". | stale label | **Done**: `R0–R7` |
| 14 | A local NetworkX graph was reported next to Neo4j. | user directive: keep only the Neo4j database | **Done**: artifact, `graph_builder.py`, `graph_retriever.py`, `graph_validator.py` and tests deleted; 01/02 graph column = stored live Neo4j (2026-12-05) |
| 15 | `graphrag_rules` answers came from the local graph, not Neo4j. | cannot be relabelled as Neo4j | **Done**: configuration dropped from `run_answer_evaluation.py` and stored JSON; `06` now 2 configurations, Neo4j + rules marked N/A |

---

## 3. Work completed (files touched)

### Code

- `ai_api/Retrieval/Hybrid_Search/rrf_fusion.py`
  - `document_key()` helper; `aggregate_by="document"` default; per-list dedupe;
    `candidate_limit`; non-negative weight validation.
- `ai_api/Retrieval/Hybrid_Search/Tests/test_rrf_fusion.py`
  - document aggregation + candidate limit tests.
- `ai_api/Retrieval/vector_search/retriever.py`
  - defaults `rrf_k=5`, `dense_weight=2`, `bm25_weight=1`,
    `candidate_multiplier=4`; CLI flags updated.
- `ai_api/Augmentation/rag_pipeline.py`
  - same defaults (`rrf_weights=[1,2]` because its order is keyword, semantic).
- `ai_api/Augmentation/inference_rules.py`, `rules.py`, `ask_orchestrator.py`
  - rule counters/stats exposed in responses.
- `ai_api/Augmentation/rule_metrics.py` (new)
  - `new_counters`, `record`, `merge_counters`, `summarize_rule_runs`.
- `ai_api/Retrieval/vector_search/chunking.py`
  - chunk IDs include the strength subfolder (fixes 216/33,770 collisions in
    future builds); provenance metadata (`source_path`, `collection_date`,
    precision).
- `ai_api/Retrieval/knowledge_graph/graph_builder.py`, `graph_retriever.py`,
  `graph_validator.py`, `test_graph_builder.py`
  - **deleted** on 2026-12-09 (local NetworkX graph removed at the user's
    request). `ingest_neo4j.py` writes directly to Neo4j via `GraphStorage`
    and does not depend on them.
- `ai_api/Retrieval/knowledge_graph/__init__.py`
  - exports trimmed to the Neo4j / extraction API.
- `ai_api/provenance.py` (new)
  - collection-date and Thésaurus provenance (`not_recorded`).
- `ai_api/Augmentation/Tests/test_provenance.py` (new)
- `ai_api/Retrieval/vector_search/test/chunking_test.py`
  - collision/provenance tests.

### Evaluation scripts

- `evaluation/scripts/run_all_modes_eval.py`
  - document + chunk + strict + resolved + MRR; scope tables; graph column
    loaded from `results/live_neo4j_vs_llm_results.json` (Neo4j only);
    LLM citations counted from text.
- `evaluation/scripts/run_answer_evaluation.py` (new)
  - 12 questions x 2 configs (LLM only, RAG hybrid); citation audit; numeric
    audit; LLM judge; `--rejudge` mode. `graphrag_rules` was removed with the
    local graph.
- `evaluation/scripts/reconcile_ground_truth.py` (new)
- `evaluation/scripts/tune_fusion.py` (new) -> `results/fusion_tuning.json`
- `evaluation/scripts/backfill_collection_dates.py` (new)
- `data/docs/questions_50_clinique.json`
  - TR-04 path corrected (`11_paracetamol-codeine/1_1/001_DOLIPRANE.json` did not
    exist; the same RCP is `01_paracetamol/1_1/001_DOLIPRANE.json`) + note.

### Data / artefacts

- `data/outputs_data/_COLLECTION_DATES.json` (manifest; no source JSON rewritten)
- `evaluation/results/corpus_provenance.json`
- `evaluation/results/ground_truth_reconciliation.json`
- `evaluation/results/fusion_tuning.json`
- `evaluation/results/answer_evaluation.json` + summary
- `LLM_responses/raw_responses.jsonl` (12 answers; replaces the missing file)

### Reports

- `evaluation/01_evaluation_4_modes_50_questions.md` (regenerated; graph column = live Neo4j run of 2026-12-05; resolved table uses the `resolved` arrays)
- `evaluation/02_comparaison_rag_vs_graphrag.md` (regenerated; Neo4j-only graph comparison)
- `evaluation/05_validation_graphe.md` (Neo4j stats + 21/30 validation; local-graph section replaced by the deletion note)
- `evaluation/06_evaluation_reponses.md` (regenerated with 2 configurations; graph+rules marked N/A)
- `evaluation/07_conformite_modele_attribution.md` (new; Neo4j-only graph row)
- `evaluation/04_live_neo4j_vs_llm.md` (restored, marked historical)
- `evaluation/03_preuves_et_problemes.md` (rewritten; placeholders filled from the summary JSON)
- `data/sources.md` (dates / licensing notes)

---

## 4. Current blockers / caveats

- **Neo4j AuraDB is unreachable** (`getaddrinfo failed`, free instance expired).
  The local NetworkX graph and its artifact have been **deleted**; `01`/`02`
  now use the stored live Neo4j run of 2026-12-05 and label it with that date.
  Do not claim live Neo4j was re-measured on 2026-12-09.
- **`graphrag_rules` is not evaluated.** The stored answers came from the
  deleted local graph, so they cannot be relabelled as Neo4j. `06` reports 2
  configurations; the graph+rules column is N/A until AuraDB is reachable and
  `ask_orchestrator` can regenerate it.
- **Qdrant has 33,554 points vs 33,770 BM25 chunks** (216 chunk-ID collisions in
  the legacy index). Documented, not rebuilt: re-indexing is risky/expensive.
- `LLM_responses/raw_responses.jsonl` covers only the 12 re-run questions, not
  all 50. Reports must say so.
- The multi-hop tag is a heuristic (`bloc == N3` or type contains
  `interaction/compar/multi`), not an independent clinical annotation.
- Generated evaluations are **not deterministic** (Groq model version/latency).
  Always regenerate reports from the JSON artefacts, never by hand.

---

## 5. Remaining work (in order)

- [x] **Retrieval rerun** after the TR-04 GT correction and the exact-path fix
  (`run_all_modes_eval`). Result: `strict = 27`, `any_exact = 29`,
  `resolved = 37`; hybrid document `22/37`, chunk-level `19/37`, BM25 `17/37`,
  semantic `20/37`, Neo4j `17/37`; hybrid duplicates `0/37`.
- [x] **Remove the local graph**: artifact, `graph_builder.py`,
  `graph_retriever.py`, `graph_validator.py`, `test_graph_builder.py` deleted;
  `run_all_modes_eval.py` and `run_answer_evaluation.py` no longer import them;
  `run_live_neo4j_evaluation.py` has its own stopword set.
- [x] **Rejudge** the stored answers with the fixed judge. The last stored run
  has `11` `llm_judge` labels and `13` `heuristic` fallbacks (Groq free-tier
  limits); further rejudges were stopped. Placeholders in `03` were filled from
  `answer_evaluation_summary.json` with
  `C:\Users\Alix._o\AppData\Local\Temp\opencode\fill_03.py`.
- [x] **Rewrite `evaluation/03_preuves_et_problemes.md`** with the final
  numbers, scopes, rules, Neo4j validation, tests and compliance summary.
- [x] **Re-read 01/02 after the rerun** and fix the resolved-path table bug,
  the multihop count (`10 N3`) and the `R0–R7` label.
- [x] **Run the full test suite**: `104` tests, `OK`
  (`results/unittest.log`, rerun after deleting the local-graph modules).
- [ ] **Decide on committing.** Changes are intentionally uncommitted. If the
  user wants a citable SHA, commit only after all reports are final and update
  `03` metadata.
- [x] Optional: add a `tests`/`scripts` section to `07` with the exact commands
  and the uncommitted-state caveat.

---

## 6. Verification checklist (definition of done)

- [ ] `01` hybrid document Hit@3 >= 22/37 and clearly above the old chunk-level
      number; table explains why it now beats BM25/semantic.
- [ ] `02` does not call the measured graph "GraphRAG with rules"; it says
      Neo4j AuraDB raw Cypher (stored run), no rules; multi-hop heuristic
      disclosed.
- [ ] No NetworkX/local-graph code remains: `grep` over `ai_api`, `evaluation`
      and `data` returns only the historical deletion notes in the reports.
- [ ] `03` contains: diagnosis, fixed numbers, three GT scopes, rule counts,
      test count, graph validation 21/30 valid / 8 invalid / 1 uncertain,
      604 rejected relations, 216 collisions, compliance table, no stale 04
      claim.
- [ ] `06` has exact/partial/false/abstention per configuration, judge source
      counts, rule trigger table, citation audit, numeric-block caveat.
- [ ] `07` model IDs + licences + attribution + collection_date manifest +
      Thésaurus `not_recorded` + frontend "not implemented".
- [ ] `--rejudge` produces no `heuristic` label unless the LLM truly failed
      (and then the report says why). **Partially blocked:** Groq limits left
      `13/24` heuristic labels; they are counted separately in `06`/`03`.
- [ ] Unit tests pass; no report cites a number that is not in a JSON artefact.
