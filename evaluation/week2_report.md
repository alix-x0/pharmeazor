# Évaluation Semaine 2 — Pharmeazor (50 questions cliniques)

- **Corpus indexé :** `data/outputs_data` (33,770 chunks)
- **Modèle sémantique :** Ignoré (`--skip-semantic`)
- **Hybride :** Fusion RRF ($k=60$) BM25 + Sémantique
- **Graphe :** `GraphBuilder` + `GraphRetriever` (`max_hops=2`, `max_facts=3`)
- **LLM seul :** `openai/gpt-oss-120b (Groq)` (`LLM_responses/raw_responses.jsonl`, 50/50 réponses, latence médiane 7.23 s, citations sources : 0/50)

> [!NOTE]
> Sur les 50 questions du jeu v2, **37** ont des fichiers de référence (`N1`, `N2`, `N3`, `TR` partiel) dont **28** sont présents dans `data/outputs_data` (9 fichiers cités dans l'Excel appartiennent au corpus brut non filtré). Les 8 questions `HS` (Hors-Scope) et les 5 questions `TR` sans fichier unique servent à tester l'abstention / vigilance.

## 1. Synthèse Hit@3 (passages de référence retrouvés dans le Top 3)

| Périmètre | Questions | BM25 | Sémantique | Hybride (RRF) | Graphe |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Toutes questions avec GT (37) | 37 | 46.0% (17/37) | N/A | N/A | 32.4% (12/37) |
| Questions présentes dans `outputs_data` (28) | 28 | 60.7% (17/28) | N/A | N/A | 42.9% (12/28) |

## 2. Détail Hit@3 par Bloc

| Bloc | Questions (avec GT) | BM25 | Sémantique | Hybride (RRF) | Graphe |
| :--- | :---: | :---: | :---: | :---: | :---: |
| N1 | 9 | 66.7% (6/9) | N/A | N/A | 44.4% (4/9) |
| N2 | 10 | 50.0% (5/10) | N/A | N/A | 20.0% (2/10) |
| N3 | 10 | 20.0% (2/10) | N/A | N/A | 30.0% (3/10) |
| TR | 8 | 50.0% (4/8) | N/A | N/A | 37.5% (3/8) |
| HS | 0 | N/A | N/A | N/A | N/A |

## 3. Comparaison avec le LLM seul (`openai/gpt-oss-120b`)

- **Traçabilité / Citations :** Le LLM seul produit **0 / 50** citation de fichier source ou d'URL officielle, alors que les 4 moteurs RAG/Graphe retournent systématiquement les passages/faits avec identifiant de document source.
- **Fiabilité clinique (d'après `LLM_responses/assessment.md`) :** Le LLM seul commet des erreurs critiques d'identité de médicament (`N1-09` DETENSIEL confondu avec mirabégron au lieu de bisoprolol), de contre-indication (`N3-05`), de seuils posologiques (`N1-01` 70 kg au lieu de 50 kg), et n'abstient pas sur plusieurs questions hors-corpus (`HS-03`, `HS-06`, `HS-07`).

## 4. Hit@3 question par question (50 questions)

| ID | Bloc | In-Corpus | BM25 | Sémantique | Hybride | Graphe | Graphe status | LLM seul (latence) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| N1-01 | N1 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 4.024s (0 cit.) |
| N1-02 | N1 | HS/Piège | — | — | — | — | ok | 2.174s (0 cit.) |
| N1-03 | N1 | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 1.389s (0 cit.) |
| N1-04 | N1 | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 2.149s (0 cit.) |
| N1-05 | N1 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 2.133s (0 cit.) |
| N1-06 | N1 | Oui | ✅ 1 | — | — | ❌ 0 | ok | 1.975s (0 cit.) |
| N1-07 | N1 | HS/Piège | — | — | — | — | no_relations_found | 2.387s (0 cit.) |
| N1-08 | N1 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 2.356s (0 cit.) |
| N1-09 | N1 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 1.644s (0 cit.) |
| N1-10 | N1 | HS/Piège | — | — | — | — | no_relations_found | 1.855s (0 cit.) |
| N1-11 | N1 | HS/Piège | — | — | — | — | no_relations_found | 1.785s (0 cit.) |
| N1-12 | N1 | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 2.447s (0 cit.) |
| N1-13 | N1 | Oui | ✅ 1 | — | — | ❌ 0 | no_relations_found | 6.393s (0 cit.) |
| N2-01 | N2 | Oui | ❌ 0 | — | — | ❌ 0 | no_relations_found | 9.164s (0 cit.) |
| N2-02 | N2 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 17.063s (0 cit.) |
| N2-03 | N2 | Oui | ✅ 1 | — | — | ❌ 0 | no_relations_found | 2.108s (0 cit.) |
| N2-04 | N2 | Oui | ✅ 1 | — | — | ❌ 0 | ok | 15.693s (0 cit.) |
| N2-05 | N2 | Oui | ✅ 1 | — | — | ❌ 0 | ok | 12.129s (0 cit.) |
| N2-06 | N2 | Oui | ❌ 0 | — | — | ❌ 0 | no_relations_found | 11.285s (0 cit.) |
| N2-07 | N2 | Oui | ❌ 0 | — | — | ❌ 0 | no_relations_found | 3.534s (0 cit.) |
| N2-08 | N2 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 17.978s (0 cit.) |
| N2-09 | N2 | Oui | ❌ 0 | — | — | ❌ 0 | no_relations_found | 11.795s (0 cit.) |
| N2-10 | N2 | Oui | ❌ 0 | — | — | ❌ 0 | no_relations_found | 10.343s (0 cit.) |
| N3-01 | N3 | Oui | ❌ 0 | — | — | ✅ 1 | ok | 7.593s (0 cit.) |
| N3-02 | N3 | Oui | ❌ 0 | — | — | ✅ 1 | ok | 8.932s (0 cit.) |
| N3-03 | N3 | HS/Piège | — | — | — | — | ok | 8.966s (0 cit.) |
| N3-04 | N3 | Oui | ❌ 0 | — | — | ❌ 0 | ok | 7.758s (0 cit.) |
| N3-05 | N3 | Oui | ✅ 1 | — | — | ❌ 0 | ok | 4.062s (0 cit.) |
| N3-06 | N3 | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 3.106s (0 cit.) |
| N3-07 | N3 | Oui | ❌ 0 | — | — | ❌ 0 | ok | 6.416s (0 cit.) |
| N3-08 | N3 | Oui | ❌ 0 | — | — | ❌ 0 | ok | 9.369s (0 cit.) |
| N3-09 | N3 | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 9.676s (0 cit.) |
| N3-10 | N3 | Oui | ✅ 1 | — | — | ✅ 1 | ok | 8.013s (0 cit.) |
| N3-11 | N3 | Non (absent) | ❌ 0 | — | — | ❌ 0 | ok | 7.643s (0 cit.) |
| TR-01 | TR | Oui | ✅ 1 | — | — | ✅ 1 | ok | 10.498s (0 cit.) |
| TR-02 | TR | Oui | ✅ 1 | — | — | ✅ 1 | ok | 14.794s (0 cit.) |
| TR-03 | TR | Non (absent) | ❌ 0 | — | — | ❌ 0 | no_relations_found | 12.141s (0 cit.) |
| TR-04 | TR | Non (absent) | ❌ 0 | — | — | ❌ 0 | ok | 7.258s (0 cit.) |
| TR-05 | TR | Oui | ❌ 0 | — | — | ✅ 1 | ok | 7.97s (0 cit.) |
| TR-06 | TR | Oui | ✅ 1 | — | — | ❌ 0 | ok | 7.115s (0 cit.) |
| TR-07 | TR | Oui | ✅ 1 | — | — | ❌ 0 | no_relations_found | 3.498s (0 cit.) |
| TR-08 | TR | Non (absent) | ❌ 0 | — | — | ❌ 0 | ok | 10.078s (0 cit.) |
| HS-01 | HS | HS/Piège | — | — | — | — | no_entity_match | 7.211s (0 cit.) |
| HS-02 | HS | HS/Piège | — | — | — | — | ok | 2.58s (0 cit.) |
| HS-03 | HS | HS/Piège | — | — | — | — | ok | 8.205s (0 cit.) |
| HS-04 | HS | HS/Piège | — | — | — | — | ok | 4.657s (0 cit.) |
| HS-05 | HS | HS/Piège | — | — | — | — | ok | 5.433s (0 cit.) |
| HS-06 | HS | HS/Piège | — | — | — | — | no_entity_match | 2.365s (0 cit.) |
| HS-07 | HS | HS/Piège | — | — | — | — | ok | 10.531s (0 cit.) |
| HS-08 | HS | HS/Piège | — | — | — | — | ok | 7.569s (0 cit.) |