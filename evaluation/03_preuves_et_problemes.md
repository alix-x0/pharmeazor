# Pharmeazor — Preuves, problèmes et corrections

**Révision :** 2026-12-09 (corrections) · **mesure GraphRAG + règles :** 2026-12-11

- **Branche :** `ali`.
- **Commit de clôture des corrections :** [`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
  — *fixed the issues in (a corriger)*, Ali Kheir Eddine Djeridi (`alix-x0`), 2026-12-09 19:34.
  **Toutes les corrections 1 à 13 décrites dans ce document sont dans ce commit** ;
  `git show --stat 6ec1f79` en donne la liste de fichiers. La mesure
  GraphRAG + règles du 2026-12-11 s'appuie sur ce code et n'ajoute que des
  artefacts de résultats.
- **Périmètre :** backend RAG / Knowledge Graph, évaluation et données.
  **Aucun changement frontend.**
- **Semaine 5 — citations :** code et tests dans `ab95dda` (audit
  `[SOURCE: …]`, suppression des chemins invalides, bloc `Sources`
  déterministe, marqueur d'abstention) ; mesure, rapports et PR dans
  [#25](https://github.com/alix-x0/pharmeazor/pull/25) (`530178f`).
- **Échéance initiale :** vendredi 04/12/2026.

> [!IMPORTANT]
> Ce document remplace la version antérieure du 03. Tous les chiffres cités
> proviennent des artefacts JSON de `evaluation/results/` ; aucun résultat n'est
> recopié de mémoire. Les rapports `01`, `02`, `04`, `05`, `06` et `07` sont les
> livrables détaillés.
>
> **Un seul graphe est utilisé : Neo4j AuraDB.** La colonne graphe de `01`/`02`
> vient du relevé live Neo4j du **2026-12-05** ; la base n'était pas joignable
> lors de la régénération du 2026-12-09 (`getaddrinfo failed`) et l'est redevenue
> le 2026-12-11 (même instance), ce qui a permis de mesurer la configuration
> **GraphRAG + règles** de `06`.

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
| **Évaluation des réponses (12 × 3)** | [`06_evaluation_reponses.md`](06_evaluation_reponses.md) | Exactitude, citations et vérification numérique pour LLM seul, RAG hybride et GraphRAG + règles |
| **Conformité, modèles & attribution** | [`07_conformite_modele_attribution.md`](07_conformite_modele_attribution.md) | Modèles, licences, dates de collecte, Thésaurus, traçabilité |
| **Artefacts bruts** | [`results/`](results/) | JSON de retrieval, réconciliation GT, tuning, réponses, compteurs de règles, log des tests |

---

## 2. Réponse point par point à la revue

| # | Problème soulevé | Diagnostic | Correctif | Preuve |
| :-: | :--- | :--- | :--- | :--- |
| 1 | L'hybride RRF est **sous** le dense et BM25 | `k=60`, 9 candidats, pas de déduplication document : être présent dans les deux listes dominait le rang 1 d'une seule liste ; 18/37 questions avaient des doublons dans le Top-3 | Fusion **document-level** `(dossier, file_name)`, dédoublonnage par liste, `k=5`, poids dense:BM25 `2:1`, `candidate_multiplier=4` | `rrf_fusion.py`, `retriever.py`, `fusion_tuning.json`, `01` §2 |
| 2 | Seul le retrieval est mesuré ; les réponses générées ne sont pas notées | L'ancien script s'arrêtait à `pipeline.search` | Script `run_answer_evaluation.py` : 12 questions × 3 configurations (LLM seul, RAG hybride, GraphRAG + règles), juge `exacte / partielle / fausse / abstention`, audit des citations et du numérique | `06`, `answer_evaluation.json` |
| 3 | Les citations du LLM seul sont **codées à 0** | `"citations": 0` était une constante, pas une mesure | Les `[Source N]` sont comptés dans le texte réel ; les réponses brutes sont persistées | `LLM_responses/raw_responses.jsonl`, `01` §4 |
| 4 | « GraphRAG + règles R0–R6 » ne correspond pas à ce qui est mesuré | L'évaluation ne mesurait pas la base Neo4j et les règles vivent dans `ask_orchestrator` | `01`/`02` gardent la colonne **Neo4j brut** (retrieval Cypher, sans règles) ; la configuration **GraphRAG + règles** est mesurée séparément dans `06` (12 questions, `2026-12-11`) | `01` §0, `02` §0, `06` §0 et §2 |
| 5 | Les 9 questions « exclues » ne sont pas expliquées | Le GT mélange chemin exact et monographe frère ; une référence (TR-04) pointait vers un fichier inexistant | Trois périmètres (`strict`, `any_exact`, `résolu`), JSON de réconciliation par question, correction documentée de TR-04 | `ground_truth_reconciliation.json`, §4 ci-dessous |
| 6 | Les règles et le graphe ne sont pas quantifiés | Les règles ne renvoyaient qu'une liste de texte, non agrégeable | Compteurs `R0`–`R7`, `RAG_R1`–`RAG_R3`, `NUMERIC_VERIFY` + statistiques par requête | `rule_metrics.py`, `06` §2 |
| 7 | Métadonnées de conformité incomplètes | `collection_date` absente des JSON, version du Thésaurus inconnue, IDs de modèles non explicites | Manifeste `_COLLECTION_DATES.json`, script de provenance, `not_recorded` explicite, IDs et licences dans `07` | `corpus_provenance.json`, `07` |
| 8 | Le juge LLM tronquait son propre JSON | `max_tokens=300` + regex gloutonne `\{.*\}` → repli heuristique sur 9/12 réponses longues | Extraction du premier objet JSON équilibré, `max_tokens=600`, 2 tentatives, mode `--rejudge` | `run_answer_evaluation.py`, `06` §1 |
| 9 | Le graphe de l'évaluation n'était pas Neo4j | Un graphe hors-ligne distinct était utilisé pour contourner l'indisponibilité d'AuraDB | **Supprimé** ; `01`/`02` utilisent uniquement le relevé Neo4j du 2026-12-05 ; l'ingestion écrit directement dans Neo4j via `GraphStorage` | `git show 6ec1f79`, `05` §4 |
| 10 | La table « Résolu » de `01` et la ligne de synthèse de `02` utilisaient les chemins attendus au lieu des chemins résolus | `resolved_gt["document"]` vs `resolved_gt["resolved"]` | `_metric_table(..., resolved_view=True)` et `02` utilisent les tableaux `resolved` | rapports régénérés |
| 11 | `NUMERIC_VERIFY.blocked` valait `0` même quand la réponse était bloquée | `rule_stats` initialisé avant la branche de blocage | `apply_numeric_verification` positionne `blocked = 1` ; `aggregate_and_write` normalise les anciens runs | `06` §1 |
| 12 | `02` annonçait « 11 vignettes N3 + 1 question N1 » pour le sous-ensemble multi-sauts | Phrase codée en dur alors que 10 questions seulement portent le tag | Comptage dérivé de `mh_gt_rows` (10 vignettes N3) | `02` §2 |
| 13 | `02` disait encore « règles R0–R6 » | Libellé obsolète | `R0–R7` | `02` §0 |

> [!NOTE]
> **Attribution et preuve de commit.** Les corrections 1 à 13 ont été réalisées
> par **Ali Kheir Eddine Djeridi (`alix-x0`)** et sont regroupées dans le commit
> [`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
> (*fixed the issues in (a corriger)*, 2026-12-09). Cette référence est la preuve
> unique à citer pour l'état corrigé ; les artefacts JSON listés dans la colonne
> « Preuve » restent la source des chiffres.
>
> **Mesure GraphRAG + règles (2026-12-11).** La base AuraDB étant redevenue
> joignable, la 3ᵉ configuration de `06` a été exécutée *après* ce commit. Ses
> chiffres sont produits par le code de `6ec1f79` et stockés dans
> `results/answer_evaluation.json` ; ils ne figurent donc pas dans le diff de
> `6ec1f79`.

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
  Relevé du `2026-12-05` ; AuraDB était injoignable le `2026-12-09`, puis de
  nouveau joignable le `2026-12-11` (vérifié : `15,287` nœuds / `111,145`
  relations), ce qui a permis la mesure **GraphRAG + règles** de `06`.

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

#### 3.3.1 Cas « sémantique juste, hybride faux »

Une **seule** question est dans ce cas, aux deux granularités (chunk et
document) : **N2-09** (posologies de la spironolactone dans l'HTA et
l'hyperaldostéronisme primaire).

| Question | Sémantique, Top-3 | Hybride, Top-3 | Cause |
| :--- | :--- | :--- | :--- |
| **N2-09** | `003_zentiva-75` ; `003_tablet-film-coated` ; **`001_tablet-film-coated` (GT, rang 3)** | `003_zentiva-75` ; `009_biogaran-25` ; `003_tablet-film-coated` | BM25 place trois génériques 25 mg aux rangs 1–3 (même texte d'indication) ; `009_biogaran-25`, présent dans les deux listes, reçoit un score RRF supérieur à la bonne référence, qui n'était que 3ᵉ côté sémantique. `k=5` et `dense:bm25=2:1` réduisent cet effet d'intersection sans l'annuler. Aucun doublon ; pool de 12 candidats par liste. |

Dans l'autre sens, l'hybride document-level trouve **3** questions que la
sémantique rate (`N1-13`, `N2-10`, `TR-05`) ; c'est ce qui explique son gain
final (`22/37` contre `20/37`). Au niveau chunk, l'hybride n'a **aucune**
question gagnée sur la sémantique : il perd N2-09 et reste à `19/37`.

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

### 4.4 Que deviennent les « 9 questions exclues » ?

La version précédente évaluait un sous-ensemble de **28** questions
« présentes dans `outputs_data` », soit **9 de moins** que les 37 questions
dotées d'un GT. Ces 9 questions ne sont plus écartées :

- **TR-04** est réintégrée par la correction de son chemin erroné (§4.3) ;
- les **8 autres** restent sans référence exacte, mais sont résolues via un
  monographe frère du même médicament ;
- le périmètre **`résolu`** les réintègre toutes (`37/37`) ;
- le périmètre **`any_exact`** en conserve `29/37` ;
- le périmètre **`strict`** en garde `27/37` ;
- les références absentes restent listées une par une (§4.2), elles ne sont pas
  supprimées du dénominateur.

Les **13 autres questions** n'ont pas de GT (`8` `HS`, `4` `N1`, `1` `N3`) :
elles restent `N/A` et ne sont **pas** comptées dans les Hit@3. Aucune question
n'est donc silencieusement exclue : le score principal est calculé sur `37`,
pas sur `28` ; les deux autres périmètres sont donnés à côté.

---

## 5. Graphe : Neo4j AuraDB uniquement

> [!IMPORTANT]
> **Le graphe de référence est Neo4j AuraDB** (`15,287` nœuds / `111,145`
> relations). L'ingestion (`ingest_neo4j.py`) écrit directement dans Neo4j via
> `GraphStorage` : aucune mesure n'est reconstruite hors ligne.
>
> La base n'était pas joignable le 2026-12-09 (`getaddrinfo failed`). Les
> chiffres de `01`, `02`, `04` et `05` sont le **relevé du 2026-12-05**, pas une
> mesure du jour. AuraDB a été rebranchée le **2026-12-11** : seule la
> configuration **GraphRAG + règles** de `06` a été remesurée en live ; les
> colonnes graphe de `01`/`02` restent le relevé stocké.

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
- **3 configurations :** LLM seul, RAG hybride (RRF document-level), et
  **GraphRAG + règles** (Neo4j AuraDB live via `ask_orchestrator`).
- **GraphRAG + règles :** résolution d'entités, sous-graphe, règles `R0`–`R7`,
  chaînes multi-sauts et conflits, puis génération contrainte aux faits gardés.
  Mesure du `2026-12-11`, base joignable.
- **Juge :** `openai/gpt-oss-120b`, grille `exacte / partielle / fausse /
  abstention`.
- **Citations :** chaque `[Source N]` du RAG hybride est confronté au contexte
  réellement envoyé au modèle ; chaque `[SOURCE: dossier/fichier]` du GraphRAG
  est confronté aux `source_doc` des faits réellement utilisés.
- **Numérique :** chaque valeur de la réponse doit apparaître dans les preuves.
  Le juge et l'audit portent sur la **réponse brute** ; le blocage numérique est
  compté séparément pour qu'une règle trop stricte ne masque pas la qualité
  réelle.

### 6.2 Synthèse

| Configuration | Exacte | Partielle | Fausse | Abstention | Exacte+Partielle | Réponses avec citation | Bloquées (numérique) | Latence médiane |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `llm_only` | 5 | 7 | 0 | 0 | 12 | 0/12 | N/A | 8.2 s |
| `rag_hybrid` | 5 | 2 | 2 | 3 | 7 | 12/12 | 7/12 | 27.8 s |
| `graphrag_rules` | 1 | 4 | 5 | 2 | 5 | 10/12 | 6/12 | 35.7 s |

Le GraphRAG + règles est donc **en retrait** sur ces 12 vignettes : il retrouve
`N3-07` (warfarine + métronidazole) exactement et `N3-01`, `N3-04`, `N3-08`,
`N3-10` partiellement, mais échoue sur `N3-02`, `N3-03`, `N3-05`, `N3-09` et
`N3-11`. Deux abstentions (`N3-06`, `N1-07`) sont des abstentions **explicites**
dues au manque de faits autorisés, pas des réponses fausses.

### 6.3 Fiabilité du juge

| Configuration | Juge LLM (`llm_judge`) | Repli heuristique (`heuristic`) |
| :--- | :---: | :---: |
| `llm_only` | 5/12 | 7/12 |
| `rag_hybrid` | 6/12 | 6/12 |
| `graphrag_rules` | 12/12 | 0/12 |

Un repli heuristique signifie que le juge n'a pas renvoyé de JSON exploitable (limite de débit Groq ou sortie non parsable). Il est compté séparément : ce n'est ni un accord inter-juges ni une validation clinique.

### 6.4 Déclenchement des règles

| Règle | LLM seul | RAG hybride | GraphRAG + règles |
| :--- | :---: | :---: | :---: |
| `R0_flatten` | 0 | 0 | 12 |
| `R1_dedupe` | 0 | 0 | 10 |
| `R2_conflicts` | 0 | 0 | 10 |
| `R3_chains` | 0 | 0 | 10 |
| `R4_chain_conflicts` | 0 | 0 | 1 |
| `R5_abstain_no_entity` | 0 | 0 | 0 |
| `R6_abstain_ambiguous_entity` | 0 | 0 | 2 |
| `R7_abstain_no_facts` | 0 | 0 | 0 |
| `RAG_R1_authority` | 0 | 12 | 0 |
| `RAG_R2_conflicts` | 0 | 12 | 0 |
| `RAG_R3_abstain_no_authoritative_hit` | 0 | 0 | 0 |
| `NUMERIC_VERIFY` | 0 | 12 | 10 |

Détail GraphRAG + règles (`06` §2) : `R0` a aplati `721` lignes en `1 046`
faits ; `R1` a gardé `607` faits et en a dédupliqué `211` ; `R2` a détecté `5`
conflits ; `R3` a gardé `253` chaînes et en a écarté `73` ; `R4` a détecté `1`
conflit de chaînes ; `R6` a écarté `228` faits sur `17` entités ambiguës ;
`NUMERIC_VERIFY` a contrôlé `23` valeurs, en a jugé `11` absentes des preuves et
bloqué `6` réponses.

### 6.5 Citations et vérification numérique

| Configuration | Valeurs contrôlées | Valeurs absentes des preuves | Réponses bloquées |
| :--- | :---: | :---: | :---: |
| `llm_only` | — | — | N/A |
| `rag_hybrid` | 61 | 14 | 7/12 |
| `graphrag_rules` | 23 | 11 | 6/12 |

Le blocage est compté **par réponse** ; une même réponse peut contenir plusieurs
valeurs non vérifiées. Pour le RAG hybride, `12/12` réponses citent au moins une
source, mais `7/12` sont bloquées par la règle numérique. Pour le GraphRAG,
`10/12` réponses citent au moins un `[SOURCE: …]` et **`10/10` des réponses
non-abstentionnaires citent une source valide** ; les `2/12` sans citation sont
exactement les deux abstentions explicites (`N3-06`, `N1-07`), qui portent un
marqueur `[ABSTENTION: insufficient evidence]`. Aucune citation invalide n'a été
retenue (`invalid = 0`) ; `6` réponses ont été **réparées** par l'ajout
déterministe d'un bloc `Sources` construit uniquement à partir des `source_doc`
des faits retenus (`N3-01`, `N3-02`, `N3-03`, `N3-04`, `N3-05`, `N3-09`). Le
blocage reste un signal de prudence, pas une preuve d'hallucination.

> **Portée de la précision `1.0` :** elle vérifie que le chemin cité existe
> parmi les faits utilisés, **pas** que le fait cité est cliniquement le plus
> pertinent pour la phrase. Exemple : la réponse `N3-01` cite un fait de
> DOLIPRANE/Efferalgan réel, mais l'audit ne juge pas la qualité du choix de
> source. Une revue clinique des citations reste nécessaire.

### 6.6 Lecture qualitative

- Le **LLM seul** produit des réponses fluides et plausibles, mais **aucune
  citation** : rien ne permet de vérifier la source. Il ne doit pas être présenté
  comme cliniquement sûr.
- Le **RAG hybride** cite systématiquement (`12/12`) mais bloque beaucoup de
  réponses sur le numérique (`7/12`) : une valeur absente des preuves (par
  exemple l'âge ou le poids du patient cité dans la question) suffit à bloquer
  toute la réponse. C'est un faux négatif de la règle, pas nécessairement une
  erreur du modèle ; le rapport sépare les deux.
- Le **GraphRAG + règles** est le plus traçable (chaque phrase factuelle peut
  porter sa source, et les citations sont vérifiées contre les faits), mais il
  est aussi le plus fragile sur ces vignettes : sous-graphe bruité, entités
  ambiguës (`R6`), conflits de posologie (`R2`) et abstentions explicites. Il ne
  faut donc pas le présenter comme supérieur au RAG hybride sur l'exactitude.
- Aucun de ces chiffres ne prouve une supériorité clinique : ils mesurent la
  **traçabilité** et l'**exactitude sur 12 vignettes**, pas l'innocuité.

### 6.7 Politique de version des documents

Chaque passage retourné par `/rag/search`, chaque fait utilisé par `/ask` et
chaque preuve de fait du graphe portent une **clé de version** calculée à la
lecture, sans réécriture du corpus :

```text
version_id = v1:<source>:<dossier>/<file_name>@<collection_date>#<sha256(content)[:12]>
```

Les cinq composants sont `(source, dossier, file_name, collection_date,
sha256(content)[:12])`. `content` est le contenu du fichier source lorsqu'il
est disponible (`data/outputs_data/...`) ; à défaut — index ancien ou fichier
absent — c'est le texte du passage RAG ou la preuve (`description` /
`evidence_text`) du fait KG. Tous les faits et passages d'un même document
partagent donc la même version. Deux documents qui partagent le même dossier et
le même nom de fichier mais qui ont une **date de collecte différente** — ou un
contenu différent — sont **deux versions distinctes**. À l'inverse, deux
passages identiques de la même version sont dédupliqués par `version_id`.

Les réponses `/ask` et `/rag/ask` exposent :

```json
"versions": [
  {
    "source_doc": "01_paracetamol/2_2/001_DOLIPRANE.json",
    "collection_date": "2026-11-10",
    "precision": "declared_date",
    "version_id": "v1:anpp:01_paracetamol/001_DOLIPRANE.json@2026-11-10#a1b2c3d4e5f6"
  }
]
```

`precision` reprend la politique de collecte existante : `observed` (date
réellement observée), `record_updated_at` (date de mise à jour du registre),
`declared_date` (date déclarée du corpus) ou `unknown`. Les relations KG
antérieures à la politique de date héritent de la date déclarée `2026-11-10`,
marquée `declared_date` : aucune date observée n'est inventée. La clé est
déterministe, lisible et stable pour une version donnée ; elle ne dépend ni de
l'ordre de retrieval ni du LLM.

### 6.8 Politique de résolution des conflits (P1–P5)

Les conflits R2 (faits KG mono-valués) et RAG_R2 (valeurs numériques
inter-sources) ne sont **jamais** résolus en silence. Chaque conflit expose les
deux valeurs, leurs sources, leurs dates, le gagnant éventuel et la règle
appliquée :

```json
"conflicts": [
  {
    "value_a": "3000 mg",
    "value_b": "4000 mg",
    "sources": [
      "01_paracetamol/2_2/001_DOLIPRANE.json",
      "01_paracetamol/1_1/009_DOLIPRANE.json"
    ],
    "dates": ["2026-11-10", "2025-06-01"],
    "winner": "3000 mg",
    "rule": "P1_SOURCE_AUTHORITY"
  }
]
```

Les règles sont appliquées dans cet ordre :

| Règle | Nom | Critère |
| :---: | :--- | :--- |
| **P1** | `SOURCE_AUTHORITY` | Rang d'autorité le plus faible : `ANPP_RCP` (1) > `NOMENCLATURE_OFFICIELLE` (2) > `INSTITUTIONNEL_ETRANGER` (3) > `PROFESSIONNEL_ALGERIEN` (4) > `NON_OFFICIEL` (5). |
| **P2** | `COLLECTION_DATE` | À autorité égale, la date de collecte la plus récente gagne. |
| **P3** | `INDEPENDENT_AGREEMENT` | À autorité et date égales, la valeur appuyée par le plus de versions indépendantes gagne. |
| **P4** | `CONFIDENCE` | À égalité des critères précédents, la confiance (ou le score de retrieval) le plus élevé gagne. |
| **P5** | `UNRESOLVED` | Si tout est à égalité, **aucun gagnant** n'est déclaré : `winner` vaut `null` et les deux valeurs restent rapportées comme désaccord ouvert. |

La réponse textuelle reprend explicitement les deux valeurs, leurs sources et
leurs dates, puis la règle P1–P5 qui tranche. Un bloc déterministe
« Divergences entre sources » est ajouté après la réponse du LLM lorsqu'un
conflit subsiste : même si le modèle oublie de le mentionner, le désaccord et sa
justification restent visibles. En cas de P5, le texte indique que le désaccord
reste ouvert au lieu de choisir arbitrairement une valeur.

Les tests couvrent les trois cas demandés : deux dates de collecte produisent
deux versions ; deux doses contradictoires produisent un conflit résolu avec
sources, dates, gagnant et règle ; l'absence de désaccord produit une liste
`conflicts` vide.

---

## 7. Tests et reproductibilité

```powershell
cd F:\pharmeazor
$env:PYTHONIOENCODING = 'utf-8'

# Retrieval 50 questions (GPU, ~10 min ; écrit 01 + 02)
# La colonne graphe vient du relevé Neo4j stocké.
.\.venv\Scripts\python.exe -m evaluation.scripts.run_all_modes_eval

# Réponses 12 × 3 (Groq + Neo4j live, ~25 min ; écrit 06)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation

# Ajouter / rafraîchir uniquement GraphRAG + règles (Neo4j joignable)
.\.venv\Scripts\python.exe -m evaluation.scripts.run_answer_evaluation --configs graphrag_rules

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

**Dernier passage :** `127` tests, `OK`
([`results/unittest.log`](results/unittest.log)). Le log couvre les suites
`ai_api/**/test_*.py` et `data/scrapers/test_parse.py`.

**Environnement :** Python `3.14.3`, `torch 2.14.1+cu126`, CUDA disponible,
`BAAI/bge-m3` en cache local, Qdrant en mode disque
(`ai_api/Retrieval/vector_search/qdrant/storage`), Groq via API
OpenAI-compatible.

**État git :** les corrections de code, de données et d'évaluation de cette
révision sont **incluses dans le commit**
[`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
(Ali Kheir Eddine Djeridi, branche `ali`) ; `17b944f` est le commit de base. Les
précisions rédactionnelles de cette version (attribution §8.1, cas N2-09 §3.3.1,
questions exclues §4.4) s'appuient sur les artefacts JSON de ce commit. Les
résultats peuvent varier avec la version du modèle servi par Groq ; les prompts
et réponses sont conservés pour audit.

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

### 8.1 Attribution par personne (rapport `01`)

| Personne | Ce qu'elle a fait | Preuve (commit) |
| :--- | :--- | :--- |
| **Ali Kheir Eddine Djeridi** (`alix-x0`) | Rapport `01_evaluation_4_modes_50_questions.md` : exécution des 4 modes sur les 50 questions, analyse des résultats, corrections 1–13 de ce document, puis mesure **GraphRAG + règles** du `06` (2026-12-11) | [`17b944f`](https://github.com/alix-x0/pharmeazor/commit/17b944f) (version initiale), [`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361) (corrections) |
| **Amir Abada** (`am4iir`) | Banque de 50 questions (`data/docs/questions_50_clinique.json`), évaluation semaine 2, relevé live Neo4j vs LLM, règles et orchestrateur | `1f0230b`, `c2b09b6`, `a286e59`, `c1a2f59`, `355aee1` |

Ali est l'auteur des deux versions de `01` dans l'historique git ; Amir n'a pas
modifié ce fichier. La banque de questions initiale est d'Amir (`1f0230b`) ;
Ali l'a corrigée pour TR-04 dans `6ec1f79`.

### 8.2 Champs « Dépôt » et « Lien vers une preuve »

- **Dépôt :** `https://github.com/alix-x0/pharmeazor` — branche `ali`.
- **Lien vers une preuve :** `evaluation/03_preuves_et_problemes.md` @
  [`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
  (le dépôt ne doit pas être mis dans ce champ).
- Champs prêts à recopier dans le formulaire :
  [`00_soumission_conformite.md`](00_soumission_conformite.md).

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
4. **Neo4j AuraDB** : injoignable le 2026-12-09, redevenue joignable le
   2026-12-11 (même base : `15,287` nœuds / `111,145` relations). La colonne
   graphe de `01`/`02` et les chiffres de `04`/`05` restent le relevé du
   `2026-12-05` ; seule la configuration **GraphRAG + règles** de `06` a été
   réexécutée en live le 2026-12-11.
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
  `17/37`), avec zéro doublon document dans le Top-3 ; sur le sous-ensemble de
  28 questions du retour, il passe de `15/28` (53,6 %) à **`22/28` (78,6 %)** ;
- les réponses générées sont **notées** (`exacte / partielle / fausse /
  abstention`) sur **3 configurations** (LLM seul, RAG hybride, GraphRAG +
  règles), les citations sont **comptées** et le blocage numérique est séparé ;
- le graphe et les règles sont **quantifiés** et correctement étiquetés :
  **Neo4j AuraDB uniquement** ; le retrieval Cypher brut est évalué dans
  `01`/`02`, et les règles `R0`–`R7` sont exercées dans la configuration
  GraphRAG de `06`.
- les chiffres sont présentés par périmètre (`strict` / `any_exact` / `résolu`)
  et le graphe Neo4j n'est pas appelé « GraphRAG complet ».

---

## 11. Décision de conformité

```text
Partiellement rempli.
- Mesures 1 à 3 : OUI (chiffres, artefacts JSON, commit 6ec1f79).
- Conformité : PARTIEL (Dépôt/preuve à recopier ; outils d'aide au code à lister).
- Réserves : tuning in-sample ; GraphRAG + règles 5/12 vs RAG hybride 7/12 ;
  R5 non déclenchée ; graphe 01/02 = relevé du 2026-12-05.
```

Champs prêts à recopier : [`00_soumission_conformite.md`](00_soumission_conformite.md).

---

## 12. Outils appelables (`ai_api/Tools/`) — Questions de démonstration

Deux outils déterministes/API sont enregistrés dans `ai_api/Tools/registry.py` (`TOOL_SCHEMAS` + routeur `detect_and_run_tools()`) et tracés dans `trace.tools = [{name, arguments, result, latency_ms, error}]` de `/kg/ask` et `/ask` :

1. **Calculateur de clairance rénale (`renal_clearance` — Cockcroft-Gault) :**
   - *Question de démonstration :* « Quelle est la clairance rénale (Cockcroft-Gault) d'un homme de 70 ans pesant 70 kg avec une créatinine à 1,2 mg/dL ? »
   - *Comportement attendu :* Exécution déterministe de `renal_clearance(age=70, weight_kg=70, sex="male", creatinine_mg_dl=1.2)` → `56.71 mL/min` (`moderately decreased (30-59 mL/min)`), résultat injecté dans le prompt et vérifié par `apply_numeric_verification`.
2. **Recherche RxNorm (`drug_name_lookup` — timeout strict 5 s + repli hors-ligne) :**
   - *Question de démonstration :* « Quel est l'identifiant RxNorm (RxCUI) pour la marque "TYLENOL" ? »
   - *Comportement attendu :* Interrogation de `https://rxnav.nlm.nih.gov/REST/drugs.json?name=TYLENOL` (timeout 5 s). En cas de panne réseau ou timeout, `drug_name_lookup` renvoie un repli propre `source="offline_fallback"`, `found=False`, `error=...` et `/ask` continue sans crasher.
