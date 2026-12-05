# Pharmeazor — Rubriques Preuve, Problème & Index des Livrables

- **Branche :** `ali`
- **Commit SHA :** `420518496b213c45b12e175bb64645ee71190108` *(commit de travail avant ajout des derniers rapports dans `evaluation/`)*
- **Échéance :** Vendredi 04/12/2026

---

## 1. Index des Livrables Organisés

| Livrable | Fichier | Contenu |
| :--- | :--- | :--- |
| **Sources, `robots.txt` & « Source absente »** | [`data/sources.md`](../data/sources.md) | Tableau complet des sources (`3,359` JSON / `989` curés), méthode manuelle ANPP, audit `robots.txt` & CGU des 4 sites, politique *« source absente »* |
| **Statistiques du Graphe Neo4j** | [`evaluation/results/neo4j_graph_stats.json`](results/neo4j_graph_stats.json) | `15,287` nœuds, `111,145` relations dans Neo4j AuraDB (`fee6d659`) |
| **Évaluation 50 questions (4 modes + LLM seul)** | [`evaluation/01_evaluation_4_modes_50_questions.md`](01_evaluation_4_modes_50_questions.md) | Hit@3 et latence sur les 50 questions : BM25, Sémantique (`BAAI/bge-m3`), Hybride (`RRF`), Graphe, et LLM seul (`openai/gpt-oss-120b`) |
| **Comparaison RAG vs. GraphRAG (Multi-sauts)** | [`evaluation/02_comparaison_rag_vs_graphrag.md`](02_comparaison_rag_vs_graphrag.md) | Comparaison RAG Hybride vs. GraphRAG sur les 50 questions, avec focus explicite sur **12 questions multi-sauts** (`10` avec GT) |
| **Évaluation Live Neo4j vs. LLM seul** | [`evaluation/04_live_neo4j_vs_llm.md`](04_live_neo4j_vs_llm.md) | Benchmarks directs sur Neo4j AuraDB (FR & AR) |
| **Validation du Graphe** | [`evaluation/05_validation_graphe.md`](05_validation_graphe.md) | Règles de validation et de provenance du Knowledge Graph |

---

## 2. Rubrique Preuve

1. **Conformité Semaine 2 (`data/sources.md`) :**
   - **ANPP :** 29 RCP officiels téléchargés manuellement depuis `https://rcp.anpp.dz/storage/rcp-pdfs/...` (`robots.txt` vérifié : `User-agent: * / Disallow:` vide).
   - **BDPM, DailyMed, Pharm'Net :** Audits `robots.txt` vérifiés en direct (`Allow: /` sur BDPM ; API ouverte NIH/NLM sans `Disallow` sur DailyMed ; routes publiques autorisées sur Pharm'Net, aucune route `/admin*` ou privée accédée).
   - **Politique « Source absente » :** Aucune donnée manquante n'est comblée de mémoire (`Not recorded` dans `data/sources.md` ; abstention stricte `R5_abstain` / `R6_abstain` et vérification numérique dans `ask_orchestrator.py`, `inference_rules.py`, `rules.py`, `rag_pipeline.py`).
2. **Corpus & Indexation :**
   - `data/outputs_data/` : `3,359` documents JSON validés sur `40` DCI (`33,770` chunks).
   - Qdrant (`pharmeazor_monographs`) : `33,770` vecteurs `BAAI/bge-m3` indexés sur GPU (`torch 2.14.1+cu126`).
   - BM25 (`bm25s`) : `33,770` chunks indexés et persistés dans `ai_api/Retrieval/Keyword_Search/index/`.
   - Neo4j AuraDB (`fee6d659`) : `15,287` nœuds et `111,145` relations (`evaluation/neo4j_graph_stats.json`).
3. **Résultats des 50 Questions (`evaluation/01_evaluation_4_modes_50_questions.md`) :**
   - **Toutes questions avec GT (37) :** Sémantique `54.1% (20/37)` > BM25 `45.9% (17/37)` > Hybride RRF `40.5% (15/37)` = Graphe `40.5% (15/37)`.
   - **Questions présentes dans `outputs_data` (28) :** Sémantique `71.4% (20/28)` > BM25 `60.7% (17/28)` > Hybride RRF `53.6% (15/28)` = Graphe `53.6% (15/28)`.
   - **LLM seul (`openai/gpt-oss-120b`) :** `0 / 50` citations de sources officielles (vs. traçabilité systématique sur les 4 modes RAG/Graphe).
4. **RAG vs. GraphRAG (`evaluation/02_comparaison_rag_vs_graphrag.md`) :**
   - Sur les **12 questions multi-sauts** identifiées (`10` avec GT), RAG Hybride et GraphRAG atteignent chacun `30.0% (3/10)` en Hit@3, avec une latence moyenne de `2.3 ms` pour le Graphe contre `266.9 ms` pour l'Hybride, et des chaînes explicables `1..4` sauts + détection de conflits côté GraphRAG.
5. **API FastAPI & Tests :**
   - Endpoints `POST /ask` (Neo4j KG), `POST /kg/ask`, `POST /rag/ask` (avec fallback automatique Neo4j KG), et `POST /ask/baseline` dans `ai_api/main.py`.
   - Tests unitaires validés (`test_ask_orchestrator`: 8/8 OK ; `test_rag_pipeline`: OK ; `test_graph_builder`: 7/7 OK ; `chunking_test`: 15/15 OK).

---

## 3. Rubrique Problème

1. **Résolution d'entités & Faux positifs `R6_abstain` (Résolu) :**
   - `CONTAINS 'doliprane'` renvoyait 10 variantes (`DOLIPRANE`, `CODOLIPRANE`, etc.) et déclenchait `R6_abstain`.
   - **Correctif :** Priorisation des correspondances exactes par mot-clé dans `ask_orchestrator.py` (`_resolve_entities`), permettant une réponse sourcée sur `"Peut-on associer Doliprane et antivitamines K ?"`.
2. **Dépassement TPM Groq (`8,000 TPM`) sur graphes denses (Résolu) :**
   - `_build_prompt()` envoyait `14,251` tokens sans appliquer `MAX_FACTS_LLM`.
   - **Correctif :** Plafonnement à `20` faits, `5` chaînes max, descriptions tronquées à `200` caractères et JSON compact.
3. **Indexation Qdrant lente sur CPU & fichier > 100 MB (Résolu) :**
   - `.venv` (Python 3.14) utilisait `torch+cpu` (`~24h` pour `24k` chunks) et `storage.sqlite` (`419 MB`) bloquait `git push`.
   - **Correctif :** Ajout de `--resume` dans `retriever.py`, passage à `torch-2.14.1+cu126` sur GTX 1060 (`~23x` plus rapide), et exclusion de `qdrant/storage/` via `.gitignore`.
4. **Limites restantes identifiées :**
   - **9 questions avec GT hors corpus filtré :** 9 des 37 fichiers de référence Excel appartiennent au corpus brut exclu lors du filtrage `1,320 -> 989`, ce qui plafonne mécaniquement le Hit@3 global sur 37 questions (`28/37` max).
   - **Métadonnées manquantes dans les sources brutes :** `collection_date` absente dans les `3,359` JSONs et version exacte du *Thésaurus ANSM* non renseignée dans le dépôt (`data/sources.md` §3.2 & §4).
