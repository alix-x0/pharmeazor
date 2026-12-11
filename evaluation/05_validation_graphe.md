# Knowledge Graph Citation & Semantic Validation Report

- **Date :** 2026-12-09
- **Database :** Neo4j AuraDB (`fee6d659`) — benchmark live
- **Corpus :** `data/outputs_data/` (`3,359` documents)

> [!IMPORTANT]
> **Le graphe de référence est Neo4j AuraDB** (ce document, sections 1–3) :
> `15,287` nœuds / `111,145` relations. La base n'était pas joignable lors de la
> régénération du 2026-12-09 (`getaddrinfo failed`), donc ces chiffres sont
> repris du dernier relevé `evaluation/results/neo4j_graph_stats.json`.

---

## 1. Knowledge Graph Statistics (Neo4j AuraDB)

- **Total Nodes:** **15,287**
- **Total Relations (Edges):** **111,145**
- **Relations Rejected by Citation Validation:** **604**
  - `HAS_ADVERSE_EFFECT`: **512** rejected (e.g., short/boilerplate tokens like `"Rare"`, `"Très"`, `"Peu"`, `"fixe"`, `"post"`, `"FDA"`, `"see"`)
  - `CONTRAINDICATED_FOR`: **92** rejected (e.g., `"see"`)

### 1.1 Nodes by Entity Type

| Entity Type | Count | Share |
| :--- | ---: | ---: |
| `ADVERSE_EFFECT` | 7,896 | 51.65% |
| `DRUG` | 1,773 | 11.60% |
| `DOSAGE_FORM` | 1,141 | 7.46% |
| `INDICATION` | 1,104 | 7.22% |
| `CONTRAINDICATION` | 1,072 | 7.01% |
| `POPULATION` | 908 | 5.94% |
| `INTERACTING_DRUG` | 598 | 3.91% |
| `ACTIVE_INGREDIENT` | 327 | 2.14% |
| `DOSAGE_RULE` | 299 | 1.96% |
| `LABORATORY` | 126 | 0.82% |
| `ATC_CLASS` | 40 | 0.26% |
| `THERAPEUTIC_CLASS` | 3 | 0.02% |
| **Total** | **15,287** | **100.00%** |

### 1.2 Relations by Type

| Relation Type | Count | Share |
| :--- | ---: | ---: |
| `HAS_ADVERSE_EFFECT` | 45,584 | 41.01% |
| `IS_EQUIVALENT_TO` | 33,538 | 30.17% |
| `CONTRAINDICATED_FOR` | 7,520 | 6.77% |
| `INTERACTS_WITH` | 6,476 | 5.83% |
| `TREATS` | 5,824 | 5.24% |
| `REQUIRES_PRECAUTION_FOR` | 3,181 | 2.86% |
| `HAS_DOSAGE_FORM` | 2,525 | 2.27% |
| `CONTAINS_ACTIVE_INGREDIENT` | 2,281 | 2.05% |
| `BELONGS_TO_CLASS` | 1,774 | 1.60% |
| `HAS_ATC_CODE` | 1,021 | 0.92% |
| `HAS_POSOLOGY` | 714 | 0.64% |
| `MANUFACTURED_BY` | 548 | 0.49% |
| `HAS_MAX_DOSE` | 159 | 0.14% |
| **Total** | **111,145** | **100.00%** |

---

## 2. Manual Verification of 30 Randomly Sampled Relations

Each relation was checked against its `evidence_text` (or metadata provenance) and surrounding section context in `data/outputs_data/` to verify whether the citation **actually proves the semantic relationship** between the source and target entities.

| # | Triple (`Source` → `Relation` → `Target`) | Source Doc & Section | Citation (`evidence_text` / Provenance) | Semantic Proof Assessment | Verdict |
| :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | `MOBIC 15 MG` → `HAS_ADVERSE_EFFECT` → `Ulcérations ou perforations gastro` | `07_meloxicam/4_4/009_mobic-15-mg-comprime-secable.json` (§4.8) | *"Des hémorragies, ulcérations ou perforations gastro"* | Context states GI bleeding, ulceration, or perforation reported with NSAIDs. Minor hyphenation truncation (`gastro`). | **Valid** |
| 2 | `Ibuprofène / excipients à effet notoire` → `CONTRAINDICATED_FOR` → `insuffisance cardiaque sévère (NYHA Classe IV)` | `02_ibuprofene/4_4/019_spedifen-400-mg...json` (§4.3) | *"· insuffisance cardiaque sévère (NYHA Classe IV),"* | Explicitly listed in §4.3 Contraindications (source entity label has minor trailing noise). | **Valid** |
| 3 | `Azithromycine / sous forme d'azithromycine dihydratée` → `TREATS` → `infections stomatologiques` | `18_azithromycine/4_4/009_azithromycine-krka-250-mg...json` (§4.1) | *"· infections stomatologiques"* | Explicitly listed in §4.1 Therapeutic Indications. | **Valid** |
| 4 | `CEFUROXIME SANDOZ 250 MG` → `HAS_ADVERSE_EFFECT` → `Éruptions cutanées` | `16_cefuroxime/4_4/027_cefuroxime-sandoz-250-mg...json` (§4.8) | *"Eruptions cutanées"* | Listed under skin disorders in §4.8 Undesirable Effects. | **Valid** |
| 5 | `AMOXICILLINE/ACIDE CLAVULANIQUE ZENTIVA LAB...` → `HAS_ADVERSE_EFFECT` → `Anémie hémolytique` | `14_amoxicilline-acide-clavulanique/4_4/023_...json` (§4.8) | *"Anémie hémolytique"* | Listed with *Fréquence indéterminée* in §4.8. | **Valid** |
| 6 | `PIROXICAM VIATRIS 20 MG` → `HAS_ADVERSE_EFFECT` → `Douleurs abdominales.` | `08_piroxicam/4_4/017_piroxicam-viatris-20-mg...json` (§4.8) | *"Douleurs abdominales"* | Listed under GI disorders in §4.8. | **Valid** |
| 7 | `ASPEGIC ADULTES 1000 MG` → `HAS_ADVERSE_EFFECT` → `hémorragies pouvant être fatales.` | `06_acide-acetylsalicylique/4_4/029_aspegic-adultes-1000-mg...json` (§4.8) | *"· Hémorragies pouvant être fatales."* | Explicitly listed in §4.8. | **Valid** |
| 8 | `NEBIVOLOL ARROW LAB 5 MG` → `HAS_ADVERSE_EFFECT` → `Insuffisance cardiaque` | `36_nebivolol/4_4/019_nebivolol-arrow-lab-5-mg...json` (§4.8) | *"Bradycardie, insuffisance cardiaque, ralentissement de la conduction..."* | Listed under *Affections cardiaques* in §4.8. | **Valid** |
| 9 | `NAPROSYNE 500 MG` → `HAS_ADVERSE_EFFECT` → `méningites aseptiques` | `05_naproxene/4_4/013_naprosyne-500-mg-comprime.json` (§4.8) | *"· Méningites aseptiques"* | Explicitly listed in §4.8. | **Valid** |
| 10 | `FLAGYL` → `HAS_ADVERSE_EFFECT` → `Syndrome de lyell` | `24_metronidazole/1_1/002_FLAGYL.json` (§4.8) | *"Syndrome de Lyell,"* | Explicitly listed under skin reactions in §4.8. | **Valid** |
| 11 | `Ibuprofène / 1 graduation de 1 kg correspond à` → `CONTRAINDICATED_FOR` → `grossesse, à partir du début du 6ème mois...` | `02_ibuprofene/4_4/031_ibuprofene-viatris-20-mg-ml...json` (§4.3) | *"· grossesse, à partir du début du 6ème mois (24 semaines d’aménorrhée) (voir rubrique 4.6)."* | Contraindication text is valid, **but** the source `ACTIVE_INGREDIENT` entity is corrupted with dosing-syringe text (`"1 graduation de 1 kg correspond à"`). Requires human review on entity quality. | **Uncertain** |
| 12 | `IBUPROFENE BIOGARAN CONSEIL 400 MG` → `CONTRAINDICATED_FOR` → `Insuffisance rénale sévère` | `02_ibuprofene/4_4/029_ibuprofene-biogaran-conseil-400-mg...json` (§4.3) | *"· Insuffisance rénale sévère (voir rubrique 4.4)."* | Explicitly listed in §4.3. | **Valid** |
| 13 | `Acide acétylsalicylique` → `CONTRAINDICATED_FOR` → `Inflammatoires (≥ 1 g par prise...)` | `06_acide-acetylsalicylique/4_4/031_aspro-320-mg-comprime.json` (§4.3) | *"inflammatoires ≥ 1 g par prise et/ou ≥ 3 g par jour)..."* | **False extraction:** Splitting on `-` in *"doses anti-inflammatoires"* turned a methotrexate dose-threshold qualifier into a fake contraindication `"Inflammatoires"`. | **Invalid** |
| 14 | `AMOXICILLINE/ACIDE CLAVULANIQUE ALMUS...` → `HAS_ADVERSE_EFFECT` → `Mais leur fréquence exacte est inconnue :` | `14_amoxicilline-acide-clavulanique/4_4/002_...json` (§4.8) | *"D’autres effets indésirables ont été observés chez un très petit nombre de personnes, mais leur fréquence exacte est inconnue :"* | **False extraction:** Introductory header sentence, not an adverse effect. | **Invalid** |
| 15 | `CEFIXIME ALMUS 200 MG` → `HAS_ADVERSE_EFFECT` → `Flatulence` | `15_cefixime/4_4/009_cefixime-almus-200-mg...json` (§4.8) | *"· Douleurs abdominales, diarrhées (voir rubrique 4.4), nausées, vomissements, dyspepsie, flatulence."* | Explicitly listed in §4.8. | **Valid** |
| 16 | `LOSARTAN CRISTERS PHARMA 100 MG` → `HAS_ADVERSE_EFFECT` → `Angiotensine` | `32_losartan/4_4/027_losartan-cristers-pharma-100-mg...json` (§4.8) | *"angiotensine"* | **False extraction:** Extracted from *"Classe pharmacothérapeutique antagonistes de l’angiotensine II"* boilerplate, not an adverse effect. | **Invalid** |
| 17 | `NUROFENTABS 200 MG` → `HAS_ADVERSE_EFFECT` → `Syndrome néphrotique` | `02_ibuprofene/4_4/021_nurofentabs-200-mg...json` (§4.8) | *"Formation d'œdèmes... syndrome néphrotique, néphrite interstitielle..."* | Explicitly listed in §4.8. | **Valid** |
| 18 | `SPIRONOLACTONE PFIZER 50 MG` → `TREATS` → `hyperaldostéronisme réactionnel à un traitement diurétique efficace` | `39_spironolactone/4_4/013_spironolactone-pfizer-50-mg...json` (§4.1) | *"Hyperaldostéronisme réactionnel à un traitement diurétique efficace"* | Explicitly listed in §4.1 Indications. | **Valid** |
| 19 | `CODOLIPRANE 500 MG/30 MG` → `INTERACTS_WITH` → `Autres dépresseurs du SNC...` (`DECONSEILLEE`) | `11_paracetamol-codeine/4_4/015_codoliprane-500-mg-30-mg...json` (§4.5) | *"+ Autres dépresseurs du SNC (y compris l’alcool)..."* | Explicitly listed in §4.5 with mechanism (*"Majoration de la dépression centrale"*). | **Valid** |
| 20 | `Chaque comprimé contient` → `CONTRAINDICATED_FOR` → `bradycardie (fréquence cardiaque < 60 bpm)` | `36_nebivolol/4_4/015_nebivolol-sandoz-5-mg...json` (§4.3) | *"· bradycardie (fréquence cardiaque < 60 battements par minute avant le début du traitement),"* | **Broken source entity:** `Chaque comprimé contient` is boilerplate, not an active ingredient. | **Invalid** |
| 21 | `BACTRIM, SOLUTION INJECTABLE` → `HAS_ADVERSE_EFFECT` → `En particulier les cas d'anémie mégaloblastique et de cytopénies` | `23_cotrimoxazole.../4_4/007_bactrim-solution-injectable...json` (§4.8) | *"Chez les sujets âgés... ces accidents hématologiques, en particulier les cas d'anémie mégaloblastique et de cytopénies..."* | Context directly describes hematological adverse effects of Bactrim. | **Valid** |
| 22 | `AMOXICILLINE/ACIDE CLAVULANIQUE VIATRIS...` → `HAS_ADVERSE_EFFECT` → `inflammation des reins` | `14_amoxicilline-acide-clavulanique/4_4/008_...json` (§4.8) | *"· inflammation des reins ;"* | Explicitly listed in §4.8. | **Valid** |
| 23 | `NIDILAT` → `CONTAINS_ACTIVE_INGREDIENT` → `Nifedipine` | `28_nifedipine/2_2/003_NIDILAT.json` (metadata) | `grounded_in: metadata.dci` | Structural metadata relation; `dci` field confirms Nifedipine. | **Valid** |
| 24 | `AZITHROMYCINE KRKA 250 MG` → `INTERACTS_WITH` → `Hydroxychloroquine` (`PRECAUTION_D_EMPLOI`) | `18_azithromycine/4_4/009_azithromycine-krka-250-mg...json` (§4.5) | *"+ Hydroxychloroquine"* | Explicitly listed in §4.5 with QT prolongation precaution. | **Valid** |
| 25 | `RHUMOFEBRAL` → `HAS_DOSAGE_FORM` → `1,25mg/25mg/125mg/5ml solution buvable f/125ml` | `01_paracetamol/2_2/293_RHUMOFEBRAL.json` (metadata) | `grounded_in: metadata.dosage_form` | Structural metadata relation; form/dosage matches product record. | **Valid** |
| 26 | `Chaque gélule contient / lactose (chaque gélule contient` → `CONTRAINDICATED_FOR` → `Allaitement` | `09_celecoxib/4_4/001_celecoxib-viatris-generiques-200-mg-gelule.json` (§4.3) | *"· Allaitement (voir rubriques 4.6 et 5.3)."* | **Broken source entity:** `Chaque gélule contient / lactose` is excipient boilerplate, not the active ingredient (celecoxib). | **Invalid** |
| 27 | `BIODAZOLE` → `REQUIRES_PRECAUTION_FOR` → `Johnson, syndrome de` (`POPULATION`) | `24_metronidazole/1_1/004_BIODAZOLE.json` (§4.4) | *"Johnson, syndrome de"* | **Double error:** Splitting on `-` broke *"syndrome de Stevens-Johnson"*, and it is an adverse reaction, not a `POPULATION`. | **Invalid** |
| 28 | `CIPROFLOXACINE BEKER` → `HAS_ADVERSE_EFFECT` → `Doit être envisagé. le ou les membres atteints doivent être traités de façon appropriée` | `20_ciprofloxacine/1_1/001_CIPROFLOXACINE BEKER.json` (§4.8) | *"doit être envisagé. Le ou les membres atteints doivent être traités de façon appropriée"* | **False extraction:** Clinical management instruction for tendinopathy, not an adverse effect. | **Invalid** |
| 29 | `Azithromycine / sous forme d'azithromycine dihydraté` → `INTERACTS_WITH` → `Cisapride` (`A_PRENDRE_EN_COMPTE`) | `18_azithromycine/4_4/007_azithromycine-viatris-250-mg...json` (§4.5) | *"+ Cisapride"* | Explicitly listed in §4.5 (*"Risque majoré de troubles du rythme ventriculaire, notamment de torsades de pointes"*). | **Valid** |
| 30 | `CELECOXIB CAPSULE` → `HAS_ADVERSE_EFFECT` → `Ibu = ibuprofen 800 mg three times daily.` | `09_celecoxib/3_3/001_celecoxib-capsule.json` (`34084-4`) | *"IBU = Ibuprofen 800 mg three times daily."* | **False extraction:** Clinical trial comparator-arm legend, not an adverse effect. | **Invalid** |

---

## 3. Final Validity Rate & Key Findings

- **Valid:** **21 / 30** (**70.0%**)
- **Invalid:** **8 / 30** (**26.7%**)
- **Uncertain:** **1 / 30** (**3.3%**)

### Root Causes of Invalid Relations
1. **Hyphen/bullet splitting (`re.split(r"[\n•\-\*]+", text)`):** Splits compound terms such as `anti-inflammatoires` (#13) and `Stevens-Johnson` (#27).
2. **Corrupted `ACTIVE_INGREDIENT` extraction:** Extracts boilerplate phrases like `"Chaque comprimé contient"` (#20) and `"Chaque gélule contient / lactose"` (#26) as `ACTIVE_INGREDIENT` nodes.
3. **Unfiltered headers & instructions in §4.8:** Extracts introductory lines (#14), pharmacotherapeutic class boilerplate (#16), management instructions (#28), and DailyMed table legends (#30) as `ADVERSE_EFFECT` entities.

---

## 4. Portée et date de la validation

Les métriques « graphe » de `01` et `02` proviennent du relevé
**Neo4j AuraDB du 2026-12-05** (`results/live_neo4j_vs_llm_results.json`,
`nœuds = 15,287`, `relations = 111,145`). L'ingestion
(`ai_api/Retrieval/knowledge_graph/ingest_neo4j.py`) écrit directement dans
Neo4j via `GraphStorage` ; aucune mesure de graphe n'est reconstruite hors ligne.

Les politiques de **version de document** (clé à cinq composants calculée à la
lecture, sans réécriture du corpus) et de **résolution des conflits P1–P5**
(gagnant, sources, dates, règle, désaccord ouvert en P5) sont documentées dans
[`03_preuves_et_problemes.md`](03_preuves_et_problemes.md#67-politique-de-version-des-documents)
§6.7 et
[§6.8](03_preuves_et_problemes.md#68-politique-de-résolution-des-conflits-p1p5).

> [!NOTE]
> Les `30` relations validées manuellement (section 2) proviennent de **Neo4j
> AuraDB**. La base n'était pas joignable lors de la régénération
> (`getaddrinfo failed`) : le relevé affiché est celui du 2026-12-05, pas une
> nouvelle mesure. AuraDB a été rebranchée le **2026-12-11** ; cette reconnexion
> a servi à mesurer la configuration **GraphRAG + règles** de `06`, mais les
> chiffres de `05` (relations, rejets, `21/30`) restent ceux du relevé du
> 2026-12-05.
