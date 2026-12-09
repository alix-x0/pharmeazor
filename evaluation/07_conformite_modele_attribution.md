# Conformité, Modèles & Attribution — Pharmeazor

**Date :** 2026-12-09  
**Périmètre :** backend RAG / Knowledge Graph, évaluation et données. Aucun changement frontend.

---

## 1. Modèles utilisés et attribution

| Rôle | Modèle | Fournisseur / exécution | Licence | Référence |
| :--- | :--- | :--- | :--- | :--- |
| Embeddings denses | `BAAI/bge-m3` | Auto-hébergé (GPU CUDA local) | MIT | Chen et al., *BGE M3-Embedding*, 2024 — `https://huggingface.co/BAAI/bge-m3` |
| Génération (RAG, LLM seul, juge) | `openai/gpt-oss-120b` | Groq API (OpenAI-compatible) | Apache 2.0 | OpenAI, *gpt-oss*, 2025 — `https://openai.com/index/introducing-gpt-oss/` |
| Retrieval lexical | `bm25s` | Auto-hébergé (CPU) | MIT | `https://github.com/xhluca/bm25s` |
| Base vectorielle | Qdrant (mode local) | Auto-hébergé (disque) | Apache 2.0 | `https://qdrant.tech/` |
| Graphe | Neo4j AuraDB | Cloud | Commercial | `https://neo4j.com/` |

### 1.1 Ce que le système n'utilise pas

- **Pas de Thésaurus ANSM officiel ingéré.** La classification à quatre niveaux
  (`CONTRE_INDICATION`, `DECONSEILLEE`, `PRECAUTION_D_EMPLOI`, `A_PRENDRE_EN_COMPTE`)
  est appliquée par des règles de mots-clés sur la section 4.5 des RCP.
  La version exacte du Thésaurus est explicitement `not_recorded`
  (`ai_api/provenance.py::THESAURUS_PROVENANCE`).
- **Pas de modèle de langage auto-hébergé** pour la génération : les réponses passent
  par l'API Groq. Les prompts et réponses sont stockés pour audit.
- **Pas de données patient réelles** : les questions `N3` sont des vignettes
  cliniques rédigées pour l'évaluation (âge, grossesse, traitement concomitant).

---

## 2. Provenance et licences des données

| Source | Statut | Licence / base légale | Attribution |
| :--- | :--- | :--- | :--- |
| **ANPP** (Algérie) | Officiel | Documents publics de l'agence | Citer « ANPP — RCP » et l'URL du PDF |
| **BDPM / ANSM** (France) | Officiel | Licence Ouverte / Open Licence | Citer « BDPM / ANSM » et la fiche |
| **DailyMed** (NLM/NIH, USA) | Officiel | Domaine public (gouvernement US) | Citer « DailyMed / NLM » |
| **Pharm'Net DZ** | Secondaire | Registre public ; routes admin exclues | Citer « Pharm'Net DZ » |

L'audit `robots.txt` et CGU des quatre sites est consigné dans
[`data/sources.md`](../data/sources.md) §1.1. Aucune route privée ou authentifiée
n'a été collectée.

### 2.1 Dates de collecte

- Les `989` monographies curées (ANPP, BDPM, DailyMed) portent la date
  **déclarée** `2026-11-10` (`collection_date_precision: "declared_date"`).
- Les `2,370` fiches Pharm'Net portent leur `updated_at` de source
  (`collection_date_precision: "record_updated_at"`), qui n'est **pas** une date
  de collecte observée.
- Manifeste : [`data/outputs_data/_COLLECTION_DATES.json`](../data/outputs_data/_COLLECTION_DATES.json)
  et [`evaluation/results/corpus_provenance.json`](results/corpus_provenance.json).
- Aucun fichier source n'a été réécrit pour fabriquer une date.

---

## 3. Traçabilité des réponses

1. **RAG** : chaque chunk porte `dossier`, `file_name`, `source_path`, `url`,
   `source`, `source_priority`, `collection_date` et sa précision.
   *Caveat :* l'index Qdrant/BM25 actuel a été construit **avant** le correctif de
   provenance ; ses payloads ont donc `collection_date: ""`. Les nouveaux builds
   (`chunking.py`) écrivent la date et sa précision. En attendant une
   réindexation, le manifeste `_COLLECTION_DATES.json` fait foi.
2. **Graphe** : chaque relation porte `source_doc`, `source_chunk_id`,
   `source_authority`, `collection_date` et, à la construction, une citation
   verbatim vérifiée.
3. **Réponses** : les prompts, réponses brutes, réponses post-règles, citations
   `[Source N]`, audits numériques et étiquettes du juge sont stockés dans
   [`evaluation/results/answer_evaluation.json`](results/answer_evaluation.json).
4. **Refus** : quand aucune source autoritaire n'est trouvée, le système
   s'abstient (`R5`/`R6`/`R7`, `RAG_R3`, vérification numérique) au lieu
   d'utiliser la mémoire du modèle.

---

## 4. Limites et précautions d'usage

| Limite | Impact | Statut |
| :--- | :--- | :--- |
| Vérification numérique globale | Une valeur absente des preuves (ex. l'âge du patient dans la question) bloque **toute** la réponse | Connu ; l'évaluation juge la réponse brute et compte le blocage séparément |
| Graphe | Neo4j AuraDB uniquement | La colonne graphe de `01`/`02` est le relevé Neo4j du 2026-12-05 | Documenté dans `05` §4 |
| Collisions de `chunk_id` | `216 / 33,770` chunks (0,64 %) partagent un ID et sont écrasés dans Qdrant | Corrigé pour les futurs builds (`source_path` dans l'ID) ; index actuel non reconstruit |
| Thésaurus ANSM | Version officielle absente | Explicitement `not_recorded`, non inventée |
| Hit@3 « strict » | Une référence source absente du corpus filtré ne peut pas être trouvée | Trois périmètres (`strict`, `any_exact`, `résolu`) reportés séparément |
| LLM seul | Pas de sources, donc pas de traçabilité | Mesuré `0` citation ; ne pas présenter comme cliniquement sûr |

> [!CAUTION]
> Pharmeazor est un outil d'information pharmaceutique, **pas** un dispositif
> médical. Toute décision clinique doit être vérifiée contre la notice officielle
> et par un professionnel de santé.

---

## 5. Reproductibilité

```powershell
# Retrieval (50 questions)
python -m evaluation.scripts.run_all_modes_eval

# Réconciliation du ground truth
python -m evaluation.scripts.reconcile_ground_truth

# Provenance des dates de collecte
python -m evaluation.scripts.backfill_collection_dates

# Évaluation des réponses (12 questions × 2 configurations)
python -m evaluation.scripts.run_answer_evaluation

# Re-scorer les réponses stockées sans les régénérer
python -m evaluation.scripts.run_answer_evaluation --rejudge

# Rafraîchir le relevé Neo4j live (nécessite une base joignable)
python -m evaluation.scripts.run_live_neo4j_evaluation

# Tests
python -m unittest discover
```

**Dernier passage des tests :** `104` tests, `OK`
(`evaluation/results/unittest.log`). **État git :** modifications non commitées
au moment de la rédaction ; les SHA cités dans `03` sont ceux du dernier commit
de travail, pas d'un commit de clôture.

**Environnement mesuré :** Python `3.14.3`, `torch 2.14.1+cu126`, CUDA disponible,
`BAAI/bge-m3` en cache local, Qdrant en mode disque
(`ai_api/Retrieval/vector_search/qdrant/storage`), Groq via `openai` compatible.
Les résultats peuvent varier avec la version du modèle servi par Groq ; la date
d'exécution et les prompts sont conservés pour audit.
