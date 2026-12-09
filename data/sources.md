# Pharmeazor Data Sources & Corpus Provenance

This document records all data sources, document counts, URLs, collection dates, collection methods, the origin and distribution of the **989 curated monographs**, and the **ANSM interaction severity classification** used in Pharmeazor.

> [!IMPORTANT]
> **Corpus Count Reconciliation (`989` vs. `3,359`):**
> `data/README.md` and `data/outputs_data/_MANIFESTE.csv` document **989 curated monographs** (`ANPP` + `BDPM` + `DailyMed`). However, `data/outputs_data/` also contains **2,370 Pharm'Net DZ product sheets** (`2_2/` subfolders, `doc_type: fiche_produit`) that are not listed in `_MANIFESTE.csv` or `_RESUME.csv`. As a result, `DrugCorpusLoader` (`data/loader.py`) currently loads **3,359 JSON documents** (6,718 `.json`/`.md` monograph files total) across the 40 target DCI folders.

---

## 1. Data Sources Overview

| Source | Official Status | Authority Rank (`SourceAuthority`) | Kept Docs in `data/outputs_data/` | Raw / Manifest Count | Source URL | Collection Date | Collection Method |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **ANPP** (Agence Nationale des Produits Pharmaceutiques, Algeria) | **Official** (Algerian national authority) | `1` (`ANPP_RCP`) | **29** (`29` RCP) | `62` in `_MANIFESTE.csv` (from `234` in `anpp_inventory.json` per `anpp.log`) | `https://rcp.anpp.dz/` (PDFs at `https://rcp.anpp.dz/storage/rcp-pdfs/...`) | **10 November 2026** (`2026-11-10`, per project team; not yet stored inside JSON metadata) | **Manual** — official RCP PDFs were downloaded manually from `rcp.anpp.dz` and converted/indexed into JSON/MD (`data/scrapers/anpp.py`, `s_anpp.py`, `run_anpp.py` are auxiliary inventory/parsing helpers, not automated bypassing). |
| **BDPM / ANSM** (Base de Données Publique des Médicaments, France) | **Official** (French national authority) | `3` (`INSTITUTIONNEL_ETRANGER`) | **865** (`433` RCP + `432` Notice) | `1,147` in `_MANIFESTE.csv` (`15,799` specialties in raw index per `rest.log`) | `https://base-donnees-publique.medicaments.gouv.fr/` (`/medicament/{CIS}/extrait`) | **10 November 2026** (`2026-11-10`, per project team; `rest.log` mtime `2026-11-15`; not yet stored inside JSON metadata) | **Script** (`data/scrapers/s_bdpm.py`, `run_rest.py`) using `CIS_bdpm.txt` / `CIS_COMPO_bdpm.txt` + HTML scraping. |
| **DailyMed** (FDA / NLM Structured Product Labels, USA) | **Official** (US national authority) | `3` (`INSTITUTIONNEL_ETRANGER`) | **95** (`95` SPL Labels) | `111` in `_MANIFESTE.csv` | `https://dailymed.nlm.nih.gov/` (`services/v2/spls.json`, `spls/{setid}.xml`) | **10 November 2026** (`2026-11-10`, per project team; `rest.log` mtime `2026-11-15`; not yet stored inside JSON metadata) | **Script** (`data/scrapers/s_dailymed.py`, `run_rest.py`) via DailyMed v2 REST API + HL7 SPL XML parsing. |
| **Pharm'Net DZ** (Algerian pharmaceutical register) | **Secondary** (Commercial / professional register) | `4` (`PROFESSIONNEL_ALGERIEN`) | **2,370** (`2,370` `fiche_produit`) | Not in `_MANIFESTE.csv` (`_summary.json` mtime `2026-11-27`) | `https://www.pharmnet-dz.com/` *(data fetched from Supabase PostgREST `https://yqhaaitrqqpvtcnomljm.supabase.co`)* | **10 November 2026** (`2026-11-10`, per project team; not yet stored inside JSON metadata) | **Script** (`data/scrapers/s_pharmnet.py`, `run_pharmnet.py`) via Supabase PostgREST API. |
| **Ministère de l'Industrie Pharmaceutique — 2025 Registered List** (`backend/`) | **Official** (Algerian Ministry) | `2` (`NOMENCLATURE_OFFICIELLE`, in ontology) | `0` in RAG corpus (`599` CSV lines in `backend/`) | `599` lines in `backend/liste-des-medicaments-enrgistres-2025.csv` | **Not recorded** in repository | **Not recorded** (title states *"Année 2025 (en cours)"*) | **Not recorded** (used by Django backend, not part of `data/outputs_data/`). |

### 1.1 `robots.txt` & Terms of Use Audit

| Site / Source | `robots.txt` URL | Observed `robots.txt` Policy | Terms / Access Notes | Compliance Status |
| :--- | :--- | :--- | :--- | :--- |
| **ANPP** | `https://rcp.anpp.dz/robots.txt` | `User-agent: *` / `Disallow:` (empty — no disallow rules) | Public Algerian regulatory RCP repository; RCP PDFs were collected **manually** (`data/scrapers/probe_anpp6.py` also checks `/robots.txt`). | **Compliant** |
| **BDPM / ANSM** | `https://base-donnees-publique.medicaments.gouv.fr/robots.txt` | `User-agent: *` / `Allow: /` | French public open-data pharmaceutical database (`Licence Ouverte` / public government data); official `CIS_bdpm.txt` & `CIS_COMPO_bdpm.txt` + public monograph pages. | **Compliant** |
| **DailyMed (NIH/NLM)** | `https://dailymed.nlm.nih.gov/robots.txt` | Returns HTML page (no `Disallow` directives) | US NLM/NIH public open REST API (`services/v2/spls.json` & `spls/{setid}.xml`) explicitly provided for programmatic access (public domain US government data). | **Compliant** |
| **Pharm'Net DZ** | `https://www.pharmnet-dz.com/robots.txt` | `User-agent: *` / `Allow: /`; `Disallow:` `/administration`, `/admin-*`, `/mon-profil`, `/notifications`, `/tableau-de-bord`, `/connexion` | Public drug register pages are allowed; only private/admin routes are disallowed. No disallowed admin or authenticated routes were accessed. | **Compliant** |

---

## 2. Origin and Distribution of the 989 Monographs

The **989** curated monographs (`data/outputs_data/` excluding `2_2/` Pharm'Net folders) originate from a raw collection of **1,320 documents** audited in `data/outputs_data/_MANIFESTE.csv`, `data/outputs_data/_RESUME.csv`, and `data/outputs_data/LIRE_MOI.txt`.

### 2.1 Filtering Pipeline (`1,320` → `989`)

Per `data/outputs_data/LIRE_MOI.txt` and `data/outputs_data/_MANIFESTE.csv`, only products whose active ingredients **exactly match** one of the 40 target DCI folders (including the 3 allowed combinations: *paracétamol + codéine*, *amoxicilline + acide clavulanique*, *cotrimoxazole*) were retained:

| Manifest Status | Count | Description |
| :--- | ---: | :--- |
| `exact` | **966** | Active ingredients match the target DCI folder (`anpp`: 29, `bdpm`: 843, `dailymed`: 94) |
| `reassigned` | **23** | Reassigned to the correct target combination folder (`bdpm`: 22, `dailymed`: 1) |
| **Total Kept** | **989** | Copied into `data/outputs_data/` (`1_1/`, `3_3/`, `4_4/`) |
| `exclude` | **316** | Off-list combinations or chemical derivatives (e.g., dexketoprofen), logged in `_EXCLUS.csv` / `_COMBINAISONS_HORS_LISTE.csv` (`anpp`: 24, `bdpm`: 280, `dailymed`: 12) |
| `doublon` | **11** | Exact text duplicates (`anpp`: 9, `bdpm`: 2) |
| `exclude_vet` | **4** | Veterinary products (`dailymed`: 4) |
| **Total Raw** | **1,320** | Total entries in `_MANIFESTE.csv` |

### 2.2 Distribution by Source and Document Type (989 Curated + Pharm'Net `2_2/`)

| Source | Subfolder | Document Type | Count | Share of 989 | Share of 3,359 |
| :--- | :--- | :--- | ---: | ---: | ---: |
| **BDPM** | `4_4/` | `rcp` (433) + `notice` (432) | **865** | **87.46%** | 25.75% |
| **DailyMed** | `3_3/` | `label` (95) | **95** | **9.61%** | 2.83% |
| **ANPP** | `1_1/` | `rcp` (29) | **29** | **2.93%** | 0.86% |
| **Subtotal (Curated 989)** | `1_1/`, `3_3/`, `4_4/` | `462` RCP + `432` Notice + `95` Label | **989** | **100.00%** | **29.44%** |
| **Pharm'Net DZ** | `2_2/` | `fiche_produit` (2,370) | **2,370** | *(outside 989)* | **70.56%** |
| **Grand Total (`outputs_data/`)** | `1_1/` – `4_4/` | `3,359` JSON (`6,718` `.json`+`.md`) | **3,359** | — | **100.00%** |

### 2.3 ANPP Coverage Across the 40 Target DCIs

Although ANPP is designated as the primary Algerian source, it is present in only **12 of the 40 DCI folders** (`29` documents total):
- `01_paracetamol` (8), `02_ibuprofene` (1), `03_diclofenac` (5), `04_ketoprofene` (1), `06_acide-acetylsalicylique` (1), `08_piroxicam` (2), `09_celecoxib` (2), `20_ciprofloxacine` (1), `24_metronidazole` (2), `27_amlodipine` (2), `32_losartan` (2), `34_bisoprolol` (2).
- The remaining **28 DCI folders** have **0 ANPP documents** and rely on BDPM, DailyMed, and Pharm'Net.

---

## 3. ANSM Interaction Severity Levels & Thésaurus Version

### 3.1 Four ANSM Severity Levels Implemented

Defined in `ai_api/Augmentation/knowledge_graph/ontology.py` (`InteractionSeverity`, lines 38–46) and extracted in `ai_api/Augmentation/knowledge_graph/relationship_extractor.py` (`_extract_interactions`, lines 711–760):

| Enum Member | Value | Meaning (from `ontology.py`) |
| :--- | :--- | :--- |
| `CONTRE_INDICATION` | `CONTRE_INDICATION` | Association must not be used (*Association ne doit pas être faite*) |
| `DECONSEILLEE` | `DECONSEILLEE` | Association to be avoided unless necessary (*À éviter, sauf nécessité*) |
| `PRECAUTION_D_EMPLOI` | `PRECAUTION_D_EMPLOI` | Possible with monitoring or dose adjustment (*Possible, avec surveillance ou ajustement*) |
| `A_PRENDRE_EN_COMPTE` | `A_PRENDRE_EN_COMPTE` | Risk to keep in mind (*Risque à garder en tête*; also the default fallback in `_extract_interactions`) |

### 3.2 ANSM Thésaurus Version — Missing / Unverified

> [!WARNING]
> **Exact ANSM Thésaurus Version Not Recorded (explicitly, not invented):**
> - **No version number, publication date, URL, or source file** for the official *ANSM Thésaurus des interactions médicamenteuses* exists anywhere in the repository.
> - `ontology.py` (line 11) only references *"ANSM Thésaurus 4-level classification (CDC §2)"* without specifying a version.
> - `ai_api/Augmentation/knowledge_graph/entity_normalizer.py` uses the term `"Thesaurus"` exclusively for its internal synonym/ATC lookup dictionaries (`CANONICAL_DCIS`, `CANONICAL_ATC`, etc.), not the ANSM Thésaurus.
> - Currently, the Knowledge Graph does **not** ingest the official ANSM Thésaurus dataset; `_extract_interactions` assigns `InteractionSeverity` by keyword matching on Section 4.5 (*Interactions*) of individual RCPs.
> - This is now exported programmatically as `ai_api/provenance.py::THESAURUS_PROVENANCE`
>   (`version: null`, `version_status: "not_recorded"`, `ingested: false`) so no report
>   can silently claim a version that does not exist.

---

## 4. Known Metadata & Reproducibility Gaps & « Source absente » Policy

1. **Zero-Fabrication / « Source absente » Confirmation:** **Aucune donnée manquante n'est comblée de mémoire.**
   - In corpus documentation (`data/sources.md`), unrecorded metadata (e.g., Ministère CSV collection date/URL, missing `collection_date`, missing ANSM Thésaurus version) is explicitly marked as *Not recorded* / *Missing* rather than inferred or invented.
   - At runtime, both the Knowledge Graph pipeline (`ai_api/Augmentation/ask_orchestrator.py`, `ai_api/Augmentation/inference_rules.py` rules `R5_abstain` / `R6_abstain`, and `ai_api/Augmentation/rules.py` numeric verification) and the RAG pipeline (`ai_api/Augmentation/rag_pipeline.py`) strictly refuse to answer from LLM memory when no authoritative source fact or chunk is retrieved (*« source absente »*).
2. **`collection_date` — declared, not observed:** `0 / 3,359` JSON documents contain a real `collection_date` or `date_collecte` field.
   - The **989 curated monographs** (ANPP, BDPM, DailyMed) receive the project-team **declared** date `2026-11-10` (`collection_date_precision: "declared_date"`).
   - The **2,370 Pharm'Net product sheets** only carry an `updated_at` record timestamp; it is used as `collection_date` with `collection_date_precision: "record_updated_at"` (not labelled as a collection date).
   - The resolution is applied at ingestion (`ai_api/provenance.py`) and documented in `data/outputs_data/_COLLECTION_DATES.json` and `evaluation/results/corpus_provenance.json`. Source JSON files are **not** rewritten.
3. **Pharm'Net Generic URLs:** All `2,370` Pharm'Net JSONs store `https://www.pharmnet-dz.com/` in the `url` field rather than product-specific URLs.
4. **External Scraper Paths:** `data/scrapers/store.py`, `s_bdpm.py`, `run_anpp.py`, `run_pharmnet.py`, and `run_rest.py` hardcode `C:\data\...` paths outside the repository.
5. **ANPP Naming Typo:** `data/scrapers/store.py` (line 22) refers to ANPP as *"Agence Nationale des Matieres Pharmaceutiques"* instead of *"Agence Nationale des Produits Pharmaceutiques"*.
