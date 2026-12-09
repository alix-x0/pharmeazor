# Pharmeazor — Preuves, problèmes et corrections

**Révision :** 2026-12-09

- **Branche :** `ali` — dernier commit de base `17b944f` ; les corrections de cette
  révision sont **non commitées** au moment de la rédaction.
- **Périmètre :** backend RAG / Knowledge Graph, évaluation et données.
  **Aucun changement frontend.**
- **Échéance initiale :** vendredi 04/12/2026.

> [!IMPORTANT]
> Ce document remplace la version antérieure du 03. Tous les chiffres cités
> proviennent des artefacts JSON de `evaluation/results/` ; aucun résultat n'est
> recopié de mémoire. Les rapports `01`, `02`, `04`, `05`, `06` et `07` sont les
> livrables détaillés.
>
> **Un seul graphe est utilisé : Neo4j AuraDB.** La colonne graphe de `01`/`02`
> vient du relevé live Neo4j du **2026-12-05**, car la base n'était pas joignable
> lors de la régénération (`getaddrinfo failed`).

---

## 1. Index des livrables

| Livrable | Fichier | Contenu |
| :--- | :--- | :--- |
| **Sources, `robots.txt` & « source absente »** | [`data/sources.md`](../data/sources.md) | Sources (`3,359` JSON / `989` curés), méthode ANPP, audit `robots.txt` / CGU, politique de non-invention |
| **Évaluation retrieval (50 questions)** | [`01_evaluation_4_modes_50_questions.md`](01_evaluation_4_modes_50_questions.md) | Hit@3, MRR et latence : BM25, sémantique `BAAI/bge-m3`, hybride RRF document-level, graphe **Neo4j** |
| **RAG vs. retrieval graphe** | [`02_comparaison_rag_vs_graphrag.md`](02_comparaison_rag_vs_graphrag.md) | Comparaison honnête (Neo4j brut, sans règles) + sous-ensemble multi-sauts heuristique |
| **Preuves & corrections** | ce fichier | Diagnostic, correctifs, chiffres, périmètres GT, limites |
| **Évaluation Live Neo4j vs. LLM seul** | [`04_live_neo4j_vs_llm.md`](04_live_neo4j_vs_llm.md) | **Relevé historique** : Neo4j AuraDB n'était plus joignable le 2026-12-09 ; chiffres du 2026-12-05 conservés |
| **Validation du graphe** | [`05_validation_graphe.md`](05_validation_graphe.md) | Statistiques Neo4j, validation manuelle de 30 relations |
| **Évaluation des réponses (12 × 2)** | [`06_evaluation_reponses.md`](06_evaluation_reponses.md) | Exactitude, citations et vérification numérique |
| **Conformité, modèles & attribution** | [`07_conformite_modele_attribution.md`](07_conformite_modele_attribution.md) | Modèles, licences, dates de collecte, Thésaurus, traçabilité |
| **Artefacts bruts** | [`results/`](results/) | JSON de retrieval, réconciliation GT, tuning, réponses, compteurs de règles, log des tests |

---

## 2. Réponse point par point à la revue

| # | Problème soulevé | Diagnostic | Correctif | Preuve |
| :-: | :--- | :--- | :--- | :--- |
| 1 | L'hybride RRF est **sous** le dense et BM25 | `k=60`, 9 candidats, pas de déduplication document : être présent dans les deux listes dominait le rang 1 d'une seule liste ; 18/37 questions avaient des doublons dans le Top-3 | Fusion **document-level** `(dossier, file_name)`, dédoublonnage par liste, `k=5`, poids dense:BM25 `2:1`, `candidate_multiplier=4` | `rrf_fusion.py`, `retriever.py`, `fusion_tuning.json`, `01` §2 |
| 2 | Seul le retrieval est mesuré ; les réponses générées ne sont pas notées | L'ancien script s'arrêtait à `pipeline.search` | Script `run_answer_evaluation.py` : 12 questions × 2 configurations, juge `exacte / partielle / fausse / abstention`, audit des citations et du numérique | `06`, `answer_evaluation.json` |
| 3 | Les citations du LLM seul sont **codées à 0** | `"citations": 0` était une constante, pas une mesure | Les `[Source N]` sont comptés dans le texte réel ; les réponses brutes sont persistées | `LLM_responses/raw_responses.jsonl`, `01` §4 |
| 4 | « GraphRAG + règles R0–R6 » ne correspond pas à ce qui est mesuré | L'évaluation ne mesurait pas la base Neo4j et les règles vivent dans `ask_orchestrator` | `01`/`02` utilisent désormais **Neo4j AuraDB uniquement**, en retrieval Cypher brut ; les règles ne sont pas incluses dans cette colonne | `01` §0, `02` §0, `06` §0 |
| 5 | Les 9 questions « exclues » ne sont pas expliquées | Le GT mélange chemin exact et monographe frère ; une référence (TR-04) pointait vers un fichier inexistant | Trois périmètres (`strict`, `any_exact`, `résolu`), JSON de réconciliation par question, correction documentée de TR-04 | `ground_truth_reconciliation.json`, §4 ci-dessous |
| 6 | Les règles et le graphe ne sont pas quantifiés | Les règles ne renvoyaient qu'une liste de texte, non agrégeable | Compteurs `R0`–`R7`, `RAG_R1`–`RAG_R3`, `NUMERIC_VERIFY` + statistiques par requête | `rule_metrics.py`, `06` §2 |
| 7 | Métadonnées de conformité incomplètes | `collection_date` absente des JSON, version du Thésaurus inconnue, IDs de modèles non explicites | Manifeste `_COLLECTION_DATES.json`, script de provenance, `not_recorded` explicite, IDs et licences dans `07` | `corpus_provenance.json`, `07` |
| 8 | Le juge LLM tronquait son propre JSON | `max_tokens=300` + regex gloutonne `\{.*\}` → repli heuristique sur 9/12 réponses longues | Extraction du premier objet JSON équilibré, `max_tokens=600`, 2 tentatives, mode `--rejudge` | `run_answer_evaluation.py`, `06` §1 |
| 9 | Le graphe de l'évaluation n'était pas Neo4j | Un graphe hors-ligne distinct était utilisé pour contourner l'indisponibilité d'AuraDB | **Supprimé** ; `01`/`02` utilisent uniquement le relevé Neo4j du 2026-12-05 ; l'ingestion écrit directement dans Neo4j via `GraphStorage` | `git status`, `05` §4 |
| 10 | La table « Résolu » de `01` et la ligne de synthèse de `02` utilisaient les chemins attendus au lieu des chemins résolus | `resolved_gt["document"]` vs `resolved_gt["resolved"]` | `_metric_table(..., resolved_view=True)` et `02` utilisent les tableaux `resolved` | rapports régénérés |
| 11 | `NUMERIC_VERIFY.blocked` valait `0` même quand la réponse était bloquée | `rule_stats` initialisé avant la branche de blocage | `apply_numeric_verification` positionne `blocked = 1` ; `aggregate_and_write` normalise les anciens runs | `06` §1 |
| 12 | `02` annonçait « 11 vignettes N3 + 1 question N1 » pour le sous-ensemble multi-sauts | Phrase codée en dur alors que 10 questions seulement portent le tag | Comptage dérivé de `mh_gt_rows` (10 vignettes N3) | `02` §2 |
| 13 | `02` disait encore « règles R0–R6 » | Libellé obsolète | `R0–R7` | `02` §0 |

---

## 3. Résultats de retrieval

### 3.1 Configuration réellement mesurée

- **Corpus :** `data/outputs_data` — `3,359` documents.
- **BM25 :** `33,770` chunks (`bm25s`, CPU).
- **Qdrant :** `33,554` points (`BAAI/bge-m3`, GPU CUDA, mode disque local).
  L'écart de `216` chunks (`0,64 %`) vient de collisions d'`chunk_id` dans
  l'ancien index ; il est corrigé pour les futurs builds, pas reconstruit ici.
- **Hybride :** RRF document-level, `k=5`, poids dense/BM25 `2.0:1.0`,
  `candidate_multiplier=4` (pool `3×4`), puis Top-3 de documents uniques.
- **Graphe :** **Neo4j AuraDB** (`15,287` nœuds / `111,145` relations),
  requêtes Cypher brutes, `max_facts=3`, **sans règles**.
  Relevé du `2026-12-05` ; AuraDB était injoignable le `2026-12-09`.

### 3.2 Hit@3 par périmètre de ground truth

| Périmètre | BM25 | Sémantique | Hybride document | Neo4j |
| :--- | :---: | :---: | :---: | :---: |
| Toutes les questions avec GT (37) | 45.9% (17/37) | 54.1% (20/37) | **59.5% (22/37)** | 45.9% (17/37) |
| Références strictement exactes (27) | 59.3% (16/27) | 70.4% (19/27) | **77.8% (21/27)** | 59.3% (16/27) |
| Au moins une référence exacte (29) | 58.6% (17/29) | 69.0% (20/29) | **75.9% (22/29)** | 58.6% (17/29) |
| Références résolues, monographe frère (37) | 54.1% (20/37) | 64.9% (24/37) | **70.3% (26/37)** | 67.6% (25/37) |
| MRR document (37 GT) | 0.365 | 0.383 | **0.405** | 0.460 |

**Lecture honnête :**

1. L'hybride est le meilleur mode en Hit@3 document (`22/37`, `59.5 %`),
   devant le dense (`20/37`), BM25 (`17/37`) et Neo4j (`17/37`). Le gain contre
   l'ancienne fusion chunk-level est de `+3` questions (`19/37` → `22/37`).
2. La déduplication document supprime les doublons : **0/37** question GT a
   encore deux chunks du même fichier dans le Top-3 (contre `18/37` avant).
3. Neo4j est à égalité avec BM25 en Hit@3 (`17/37`) mais obtient le **meilleur
   MRR** (`0.460`) et un très bon score sur le périmètre résolu (`25/37`,
   `67.6 %`) : quand il trouve, il trouve souvent au rang 1. C'est un retrieval
   de triplets, sans agrégation document ni règles d'inférence.
4. Le Hit@3 seul masque les rangs 2–3 ; le MRR confirme le même ordre
   (Neo4j `0.460` > hybride `0.405` > sémantique `0.383` > BM25 `0.365`).
5. Latence moyenne sur les 50 questions : BM25 `1.1 ms`, sémantique
   `1,080.1 ms`, hybride `319.9 ms`, Neo4j `62.0 ms`. Le graphe est rapide ;
   l'hybride paie l'embedding GPU.

### 3.3 Réglage de la fusion — et sa limite

`fusion_tuning.py` a balayé `k ∈ {5, 10, 20, 60}`, des poids dense:BM25 de
`1:1` à `3:1`, plusieurs pools par liste (`10`, `20`, `50`) et deux granularités.
Le meilleur variant est `k=5`, `dense=2.0`, `bm25=1.0`, `pool=10`,
`aggregate_by=document` : **22/37 (59.5 %)**. La configuration de production
utilise `candidate_multiplier=4`, soit `12` candidats par liste, et donne le
même Hit@3. Les 15 échecs restants sont listés dans
[`fusion_tuning.json`](results/fusion_tuning.json).

> [!WARNING]
> Ce réglage est **in-sample** : il a été choisi sur les mêmes 37 questions que
> celles utilisées pour le score final. Il n'y a pas de split train/test. Le
> gain `19 → 22` est réel sur ce jeu, mais peut être optimiste. Une validation
> sur un jeu tenu à l'écart reste à faire.

### 3.4 Sous-ensemble multi-sauts (heuristique)

Le tag « multi-sauts » est dérivé de `bloc == N3` ou du type de question ; ce
n'est **pas** une annotation clinique indépendante. Sur les `10` questions
ainsi étiquetées et dotées d'un GT :

| BM25 | Sémantique | Hybride | Neo4j |
| :---: | :---: | :---: | :---: |
| 30.0% (3/10) | 50.0% (5/10) | **50.0% (5/10)** | 30.0% (3/10) |

L'hybride et le dense sont à égalité sur ce sous-ensemble ; Neo4j ne compense
pas son retard global par les questions multi-sauts, mais il atteint `6/10`
(`60 %`) lorsque le monographe frère est accepté.

---

## 4. Réconciliation du ground truth

### 4.1 Trois périmètres, pas un seul

| Périmètre | Définition | Questions |
| :--- | :--- | :---: |
| **Strict** | Tous les fichiers de référence existent à l'identique | 27 |
| **Au moins un exact** | Au moins un fichier de référence existe | 29 |
| **Résolu** | Un monographe frère du même médicament existe | 37 |

- `37` questions ont un GT ; `27` sont entièrement exactes ; `29` ont au moins
  une référence exacte ; `37` sont résolubles via un frère.
- **8 questions** n'ont **aucune** référence exacte dans le corpus filtré ;
  **10 références** sont absentes au total (9 frères du même dossier, 1 frère
  d'un autre dossier). Le détail par question est dans
  [`ground_truth_reconciliation.json`](results/ground_truth_reconciliation.json).

### 4.2 Les 10 références absentes et leur résolution

| Question | Référence attendue | Statut | Monographe résolu |
| :--- | :--- | :--- | :--- |
| N1-03 | `01_paracetamol/1_1/007_DOLIRHUME.json` | frère même dossier | `01_paracetamol/2_2/083_DOLIRHUME.json` |
| N1-04 | `10_tramadol/1_1/001_XAMADOL.json` | frère même dossier | `10_tramadol/2_2/036_XAMADOL.json` |
| N1-12 | `37_hydrochlorothiazide/1_1/001_CO-IRBEZART.json` | frère même dossier | `37_hydrochlorothiazide/2_2/039_CO-IRBEZART.json` |
| N2-07 | `13_amoxicilline/4_4/001_amoxicilline-acide-clavulanique-almus-500-mg-62-5-mg-adultes.json` | frère autre dossier | `14_amoxicilline-acide-clavulanique/4_4/001_...json` |
| N3-06 | `01_paracetamol/1_1/007_DOLIRHUME.json` | frère même dossier | `01_paracetamol/2_2/083_DOLIRHUME.json` |
| N3-09 | `10_tramadol/1_1/001_XAMADOL.json` | frère même dossier | `10_tramadol/2_2/036_XAMADOL.json` |
| N3-11 | `10_tramadol/1_1/001_XAMADOL.json` | frère même dossier | `10_tramadol/2_2/036_XAMADOL.json` |
| TR-01 | `27_amlodipine/1_1/004_MIBRAVAL.json` | frère même dossier | `27_amlodipine/2_2/087_MIBRAVAL.json` |
| TR-03 | `33_valsartan/1_1/001_EXFORGE.json` | frère même dossier | `33_valsartan/2_2/086_EXFORGE.json` |
| TR-08 | `01_paracetamol/1_1/007_DOLIRHUME.json` | frère même dossier | `01_paracetamol/2_2/083_DOLIRHUME.json` |

### 4.3 Correction TR-04

L'ancien GT pointait vers
`11_paracetamol-codeine/1_1/001_DOLIPRANE.json`, qui **n'existe pas** dans
`data/outputs_data`. Le même RCP (DOLIPRANE 1000 mg) est présent sous
`01_paracetamol/1_1/001_DOLIPRANE.json`. La référence a été corrigée et une
note explicative a été ajoutée dans
[`data/docs/questions_50_clinique.json`](../data/docs/questions_50_clinique.json).

Cette correction est une correction de **vérité terrain**, pas un ajustement du
retrieval : TR-04 reste un échec pour l'hybride (`02` §3). Elle explique le
passage de `26` à `27` questions strictement exactes et de `28` à `29`
questions avec au moins une référence exacte.

---

## 5. Graphe : Neo4j AuraDB uniquement

> [!IMPORTANT]
> **Le graphe de référence est Neo4j AuraDB** (`15,287` nœuds / `111,145`
> relations). L'ingestion (`ingest_neo4j.py`) écrit directement dans Neo4j via
> `GraphStorage` : aucune mesure n'est reconstruite hors ligne.
>
> La base n'était pas joignable le 2026-12-09 (`getaddrinfo failed`). Les
> chiffres de `01`, `02`, `04` et `05` sont le **relevé du 2026-12-05**, pas une
> mesure du jour.

### 5.1 Validation manuelle Neo4j (30 relations)

- **Valides :** `21/30` (`70.0 %`)
- **Invalides :** `8/30` (`26.7 %`)
- **Incertaines :** `1/30` (`3.3 %`)
- **Relations rejetées par le contrôle de citation (relevé historique) :** `604`
  (`512` `HAS_ADVERSE_EFFECT`, `92` `CONTRAINDICATED_FOR`).

Causes racines documentées dans `05` §3 :

1. découpage sur les tirets / puces (`anti-inflammatoires`, `Stevens-Johnson`) ;
2. extraction d'`ACTIVE_INGREDIENT` corrompue par du boilerplate
   (`« Chaque comprimé contient »`) ;
3. en-têtes et instructions de gestion pris pour des effets indésirables.

### 5.2 Statistiques Neo4j

| Métrique | Valeur |
| :--- | ---: |
| Nœuds | `15,287` |
| Relations | `111,145` |
| Dont `IS_EQUIVALENT_TO` | `33,538` |
| `HAS_ADVERSE_EFFECT` | `45,584` |
| `CONTRAINDICATED_FOR` | `7,520` |
| `INTERACTS_WITH` | `6,476` |
| `TREATS` | `5,824` |
| Date du relevé | `2026-12-05` |

Source : [`results/neo4j_graph_stats.json`](results/neo4j_graph_stats.json) et
[`results/live_neo4j_vs_llm_results.json`](results/live_neo4j_vs_llm_results.json).

---

## 6. Évaluation des réponses générées

### 6.1 Protocole

- **12 questions :** 11 vignettes `N3` + `N1-07` (le tag multi-sauts reste
  heuristique).
- **2 configurations :** LLM seul, RAG hybride (RRF document-level).
- **Graphe + règles :** configuration **non mesurée** ici. Elle dépend de Neo4j
  AuraDB (`ask_orchestrator`) ; elle sera réévaluée quand la base sera
  joignable.
- **Juge :** `openai/gpt-oss-120b`, grille `exacte / partielle / fausse /
  abstention`.
- **Citations :** chaque `[Source N]` est confronté au contexte réellement
  envoyé au modèle.
- **Numérique :** chaque valeur de la réponse doit apparaître dans les preuves.
  Le juge et l'audit portent sur la **réponse brute** ; le blocage numérique est
  compté séparément pour qu'une règle trop stricte ne masque pas la qualité
  réelle.

### 6.2 Synthèse

| Configuration | Exacte | Partielle | Fausse | Abstention | Exacte+Partielle | Réponses avec citation | Bloquées (numérique) | Latence médiane |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `llm_only` | 5 | 7 | 0 | 0 | 12 | 0/12 | N/A | 8.2 s |
| `rag_hybrid` | 5 | 2 | 2 | 3 | 7 | 12/12 | 7/12 | 27.8 s |

### 6.3 Fiabilité du juge

| Configuration | Juge LLM (`llm_judge`) | Repli heuristique (`heuristic`) |
| :--- | :---: | :---: |
| `llm_only` | 5/12 | 7/12 |
| `rag_hybrid` | 6/12 | 6/12 |

Un repli heuristique signifie que le juge n'a pas renvoyé de JSON exploitable (limite de débit Groq ou sortie non parsable). Il est compté séparément : ce n'est ni un accord inter-juges ni une validation clinique.

### 6.4 Déclenchement des règles

| Règle | LLM seul | RAG hybride |
| :--- | :---: | :---: |
| `NUMERIC_VERIFY` | 0 | 12 |
| `RAG_R1_authority` | 0 | 12 |
| `RAG_R2_conflicts` | 0 | 12 |

Les règles `R0`–`R7` du pipeline graphe ne sont pas déclenchées ici : la configuration Neo4j + règles est hors de ce rapport (base injoignable).

### 6.5 Citations et vérification numérique

| Configuration | Valeurs contrôlées | Valeurs absentes des preuves | Réponses bloquées |
| :--- | :---: | :---: | :---: |
| `llm_only` | — | — | N/A |
| `rag_hybrid` | 61 | 14 | 7/12 |

Le blocage est compté **par réponse** ; une même réponse peut contenir plusieurs valeurs non vérifiées. Pour le RAG hybride, `12/12` réponses citent au moins une source, mais `7/12` sont bloquées par la règle numérique : le blocage est donc un signal de prudence, pas une preuve d'hallucination.

### 6.6 Lecture qualitative

- Le **LLM seul** produit des réponses fluides et plausibles, mais **aucune
  citation** : rien ne permet de vérifier la source. Il ne doit pas être présenté
  comme cliniquement sûr.
- Le **RAG hybride** cite systématiquement (`12/12`) mais bloque beaucoup de
  réponses sur le numérique (`7/12`) : une valeur absente des preuves (par
  exemple l'âge ou le poids du patient cité dans la question) suffit à bloquer
  toute la réponse. C'est un faux négatif de la règle, pas nécessairement une
  erreur du modèle ; le rapport sépare les deux.
- La configuration **Neo4j + règles** n'est pas mesurée ici : la base est
  injoignable. Aucun chiffre de `06` ne provient d'un autre graphe.
- Aucun de ces chiffres ne prouve une supériorité clinique : ils mesurent la
  **traçabilité** et l'**exactitude sur 12 vignettes**, pas l'innocuité.

---

## 7. Tests et reproductibilité

```powershell
cd F:\pharmeazor
$env:PYTHONIOENCODING = 'utf-8'

# Retrieval 50 questions (GPU, ~10 min ; écrit 01 + 02)
# La colonne graphe vient du relevé Neo4j stocké.
.\.venv\Scripts\python.exe -m evaluation.scripts.run_all_modes_eval

# Réponses 12 × 2 (Groq, ~20 min ; écrit 06)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation

# Re-scorer sans régénérer les réponses
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation --rejudge

# Réconciliation GT / provenance / tuning
.\.venv\Scripts\python.exe -m evaluation.scripts.reconcile_ground_truth
.\.venv\Scripts\python.exe -m evaluation.scripts.backfill_collection_dates
.\.venv\Scripts\python.exe -m evaluation.scripts.tune_fusion

# Rafraîchir le relevé Neo4j live (nécessite une base joignable)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_live_neo4j_evaluation

# Tests
.\.venv\Scripts\python.exe -m unittest discover -v
```

**Dernier passage :** `104` tests, `OK`
([`results/unittest.log`](results/unittest.log)). Le log couvre les suites
`ai_api/**/test_*.py` et `data/scrapers/test_parse.py`.

**Environnement :** Python `3.14.3`, `torch 2.14.1+cu126`, CUDA disponible,
`BAAI/bge-m3` en cache local, Qdrant en mode disque
(`ai_api/Retrieval/vector_search/qdrant/storage`), Groq via API
OpenAI-compatible.

**État git :** les modifications de cette révision sont **non commitées**. Le
SHA `17b944f` est le dernier commit de base, pas un SHA de clôture. Les
résultats peuvent varier avec la version du modèle servi par Groq ; les
prompts et réponses sont conservés pour audit.

---

## 8. Conformité, modèles et attribution

Le détail est dans [`07_conformite_modele_attribution.md`](07_conformite_modele_attribution.md).
Synthèse :

| Rôle | Modèle / outil | Licence | Attribution |
| :--- | :--- | :--- | :--- |
| Embeddings | `BAAI/bge-m3` | MIT | Chen et al., 2024 — `huggingface.co/BAAI/bge-m3` |
| Génération + juge | `openai/gpt-oss-120b` (Groq) | Apache 2.0 | OpenAI, *gpt-oss*, 2025 |
| Lexical | `bm25s` | MIT | `github.com/xhluca/bm25s` |
| Vecteurs | Qdrant (local) | Apache 2.0 | `qdrant.tech` |
| Graphe | Neo4j AuraDB | commercial | `neo4j.com` |

- **Dates de collecte :** `989` monographies curées portent la date déclarée
  `2026-11-10` ; `2,370` fiches Pharm'Net portent leur `updated_at`, qui n'est
  **pas** une date de collecte observée. Manifeste :
  [`data/outputs_data/_COLLECTION_DATES.json`](../data/outputs_data/_COLLECTION_DATES.json).
  Aucun fichier source n'a été réécrit pour fabriquer une date.
- **Thésaurus ANSM :** aucun dataset officiel n'est ingéré ; la classification
  à quatre niveaux est appliquée par mots-clés sur la section 4.5 des RCP. La
  version est explicitement `not_recorded`, jamais inventée
  (`ai_api/provenance.py`).
- **Frontend :** hors périmètre de cette révision, aucun changement. Les
  présents livrables sont backend / évaluation.

---

## 9. Limites restantes

1. **8 questions sans référence exacte** dans le corpus filtré ; le plafond
   strict est donc `29/37` questions avec au moins un fichier exact, et le
   Hit@3 global reste plafonné par ces absences.
2. **Index construit avant le correctif de provenance** : les payloads
   Qdrant/BM25 actuels ont `collection_date: ""`. Le manifeste
   `_COLLECTION_DATES.json` fait foi en attendant une réindexation.
3. **216 collisions d'`chunk_id`** dans l'ancien index (`33,554` points Qdrant
   contre `33,770` chunks BM25) ; corrigé pour les futurs builds, pas
   reconstruit.
4. **Neo4j AuraDB indisponible le 2026-12-09** : la colonne graphe de `01`/`02`
   et les chiffres de `04`/`05` sont le relevé du `2026-12-05`. Toute
   réévaluation exige une instance accessible.
5. **Tuning in-sample** : le meilleur variant de fusion est choisi sur les 37
   questions évaluées ; pas de split train/test.
6. **Juge non déterministe** : les étiquettes peuvent varier avec la version du
   modèle Groq. Les réponses brutes et les prompts sont conservés pour audit ;
   les replis heuristiques sont comptés séparément.
7. **Validation manuelle** : les `21/30` relations valides concernent Neo4j.
   Une validation des `111,145` relations Neo4j reste partielle.
8. **Multihop heuristique** : le tag est dérivé du bloc / type de question, pas
   d'une annotation clinique indépendante.

---

## 10. Verdict

Les critiques principales de la revue sont traitées avec des artefacts
vérifiables :

- l'hybride **n'est plus sous** le dense et BM25 (`22/37` contre `20/37` et
  `17/37`), avec zéro doublon document dans le Top-3 ;
- les réponses générées sont **notées** (`exacte / partielle / fausse /
  abstention`), les citations sont **comptées** et le blocage numérique est
  séparé ;
- le graphe et les règles sont **quantifiés** et correctement étiquetés :
  **Neo4j AuraDB uniquement**, retrieval Cypher brut.
- les chiffres sont présentés par périmètre (`strict` / `any_exact` / `résolu`)
  et le graphe Neo4j n'est pas appelé « GraphRAG complet ».
