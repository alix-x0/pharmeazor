# Conformité, Modèles & Attribution — Pharmeazor

**Date :** 2026-12-09 (corrections) · **mesure GraphRAG + règles :** 2026-12-11  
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

### 1.2 Attribution par personne (rapport `01`)

| Personne | Contribution | Preuve (commit) |
| :--- | :--- | :--- |
| **Ali Kheir Eddine Djeridi** (`alix-x0`) | Exécution et analyse du rapport `01_evaluation_4_modes_50_questions.md` sur les 50 questions, corrections de la revue, et mesure **GraphRAG + règles** du `06` (2026-12-11) | `17b944f` (version initiale), [`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361) (corrections) |
| **Amir Abada** (`am4iir`) | Banque de 50 questions, évaluation semaine 2, relevé live Neo4j vs LLM, règles et orchestrateur | `1f0230b`, `c2b09b6`, `a286e59`, `c1a2f59`, `355aee1` |

Ali est l'auteur des deux versions de `01` dans git ; Amir n'a pas modifié ce
fichier. La banque initiale est d'Amir ; Ali l'a corrigée pour TR-04.

### 1.3 Dépôt et preuve

- **Dépôt :** `https://github.com/alix-x0/pharmeazor` (branche `ali`).
- **Lien vers une preuve :** PR [#25](https://github.com/alix-x0/pharmeazor/pull/25)
  (code `ab95dda`, mesure `530178f`) ; le document de preuve reste
  [`03_preuves_et_problemes.md`](03_preuves_et_problemes.md).
  — le dépôt ne doit pas être placé dans ce champ.
- Champs prêts à recopier : [`00_soumission_conformite.md`](00_soumission_conformite.md).

### 1.4 Outils d'IA — nom exact et usage

| Outil | Nom exact | Fournisseur / exécution | Usage |
| :--- | :--- | :--- | :--- |
| Génération et juge | `openai/gpt-oss-120b` | Groq API (OpenAI-compatible) | Composant du système : LLM seul, RAG hybride, GraphRAG + règles, juge |
| Embeddings denses | `BAAI/bge-m3` | Auto-hébergé (GPU CUDA) | Composant du système : retrieval sémantique |
| Retrieval lexical | `bm25s` | Auto-hébergé (CPU) | Composant du système : BM25 |
| Base vectorielle | Qdrant | Auto-hébergé (disque) | Composant du système |
| Graphe | Neo4j AuraDB | Cloud Neo4j | Composant du système : GraphRAG |
| Aide au code | *à compléter* | *à compléter* | Aide à l'écriture / relecture du code |

> **Réserve honnête :** aucun outil d'aide au code n'est nommé dans le dépôt.
> La dernière ligne doit être remplie par l'équipe avec le nom exact du
> fournisseur ; elle ne doit pas être inventée.

### 1.5 Décision de conformité

```text
Partiellement rempli.
- Mesures 1 à 3 : OUI (chiffres, artefacts JSON, commit 6ec1f79).
- Conformité : PARTIEL (Dépôt/preuve à recopier ; outils d'aide au code à lister).
- Réserves : tuning in-sample ; GraphRAG + règles 5/12 vs RAG hybride 7/12 ;
  R5 non déclenchée ; graphe 01/02 = relevé du 2026-12-05.
```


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
| Graphe | Neo4j AuraDB uniquement | La colonne graphe de `01`/`02` est le relevé Neo4j du 2026-12-05 ; la configuration GraphRAG + règles de `06` a été mesurée en live le 2026-12-11 | Documenté dans `05` §4 et `06` §0 |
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

# Évaluation des réponses (12 questions × 3 configurations)
python -m evaluation.scripts.run_answer_evaluation

# Ajouter / rafraîchir uniquement GraphRAG + règles (Neo4j joignable)
python -m evaluation.scripts.run_answer_evaluation --configs graphrag_rules

# Re-scorer les réponses stockées sans les régénérer
python -m evaluation.scripts.run_answer_evaluation --rejudge

# Rafraîchir le relevé Neo4j live (nécessite une base joignable)
python -m evaluation.scripts.run_live_neo4j_evaluation

# Tests
python -m unittest discover
```

**Dernier passage des tests :** `111` tests, `OK`
(`evaluation/results/unittest.log`). **État git :** corrections de code, de
données et d'évaluation incluses dans le commit
[`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
(Ali Kheir Eddine Djeridi, branche `ali`) ; `17b944f` est le commit de base. Les
sections 1.2 et 1.3 sont des précisions documentaires appuyées sur ce commit, et
la mesure GraphRAG + règles du 2026-12-11 a été produite après lui (artefacts de
résultats uniquement).

**Environnement mesuré :** Python `3.14.3`, `torch 2.14.1+cu126`, CUDA disponible,
`BAAI/bge-m3` en cache local, Qdrant en mode disque
(`ai_api/Retrieval/vector_search/qdrant/storage`), Groq via `openai` compatible.
Les résultats peuvent varier avec la version du modèle servi par Groq ; la date
d'exécution et les prompts sont conservés pour audit.
