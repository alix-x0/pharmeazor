# Soumission — conformité et décision

**Révision :** 2026-12-11
**Objet :** champs à recopier dans le formulaire de conformité (le dépôt ne
contient pas ce formulaire). Les preuves sont dans les rapports `01`, `03`, `05`,
`06` et `07`.

---

## 1. Dépôt

```text
https://github.com/alix-x0/pharmeazor
```

Branche : `ali`.

## 2. Lien vers une preuve

```text
evaluation/03_preuves_et_problemes.md
```

Commit de référence :
[`6ec1f79`](https://github.com/alix-x0/pharmeazor/commit/6ec1f79dec8a0fa9c6452ec5eb68d03c82f11361)
(*fixed the issues in (a corriger)*, Ali Kheir Eddine Djeridi, 2026-12-09).

> Le dépôt va dans le champ **« Dépôt »**, pas dans **« Lien vers une preuve »**.
> Le second champ contient le **fichier de preuve** (et, si le formulaire le
> permet, son commit).

Preuve alternative pour la comparaison RAG / GraphRAG :
`evaluation/02_comparaison_rag_vs_graphrag.md` @ `6ec1f79`.

## 3. Outils d'IA — nom exact et usage

| Outil | Nom exact | Fournisseur / exécution | Usage |
| :--- | :--- | :--- | :--- |
| Génération et juge | `openai/gpt-oss-120b` | Groq API (OpenAI-compatible) | **Composant du système** : LLM seul, RAG hybride, GraphRAG + règles, juge des réponses |
| Embeddings denses | `BAAI/bge-m3` | Auto-hébergé (GPU CUDA) | **Composant du système** : retrieval sémantique |
| Retrieval lexical | `bm25s` | Auto-hébergé (CPU) | **Composant du système** : BM25 |
| Base vectorielle | Qdrant | Auto-hébergé (disque) | **Composant du système** |
| Graphe | Neo4j AuraDB | Cloud Neo4j | **Composant du système** : GraphRAG |
| Aide au code | *à compléter* | *à compléter* | **Aide à l'écriture / relecture du code** (à déclarer par l'équipe) |

> **À faire avant soumission :** remplacer la dernière ligne par le nom exact
> de l'outil d'aide au code réellement utilisé (par exemple `GitHub Copilot`,
> `ChatGPT`, `Claude`, `OpenCode`) et son fournisseur. Aucun outil de ce type
> n'est nommé dans le dépôt ; ne pas en inventer un.

## 4. Attribution du rapport `01`

| Personne | Questions | Exécution | Analyse |
| :--- | :--- | :--- | :--- |
| **Amir Abada** (`am4iir`) | Auteur de la banque initiale des 50 questions (`1f0230b`) | Évaluation semaine 2, relevé live Neo4j vs LLM | Règles, orchestrateur, comparaison RAG / GraphRAG |
| **Ali Kheir Eddine Djeridi** (`alix-x0`) | Correction de la banque pour `TR-04` (`6ec1f79`) | Exécution des 4 modes sur les 50 questions | Analyse des résultats et rédaction de `01`, corrections 1–13 |

Amir n'a pas modifié `01_evaluation_4_modes_50_questions.md` ; Ali est l'auteur
des deux versions du fichier dans git (`17b944f`, `6ec1f79`).

## 5. Décision

```text
Décision : Partiellement rempli.

- Mesures 1 à 3 (hybride, réponses 12 × 3, règles/graphe) : OUI.
  Chiffres, artefacts JSON et commit 6ec1f79 fournis.
- Conformité : PARTIEL.
  Dépôt/preuve corrigés dans 03 §8.2 et 07 §1.3 (à recopier dans le
  formulaire) ; liste des outils d'aide au code à compléter.
- Réserves : tuning in-sample ; GraphRAG + règles moins exact que le RAG
  hybride (5/12 vs 7/12) ; R5 non déclenchée ; chiffres graphe de 01/02 =
  relevé du 2026-12-05 (pas une nouvelle capture live).
```

## 6. Preuves des demandes 1–3

### 6.1 Hybride — contrôle sur les 28 questions du retour

| Périmètre (28 questions) | BM25 | Sémantique | Hybride | Graphe |
| :--- | :---: | :---: | :---: | :---: |
| Avant correction | 60.7% (17/28) | 71.4% (20/28) | 53.6% (15/28) | 53.6% (15/28) |
| Après correction | 60.7% (17/28) | 71.4% (20/28) | **78.6% (22/28)** | 60.7% (17/28) |

- Sémantique juste / hybride faux : **`N2-09`** uniquement (bonne référence 3ᵉ
  sémantique, `009_biogaran-25` la devance par RRF).
- Hybride juste / sémantique faux : **`N1-13`**, **`N2-10`**, **`TR-05`**.
- Doublons de chunks dans le Top-3 : **0/37** après dédoublonnage document.
- 9 questions exclues : `TR-04` corrigée + 8 monographes frères → `37/37`.
- Détail : `01` §2 (contrôle 28) et `03` §3.3.1 / §4.4.

### 6.2 Réponses — 12 questions × 3 configurations

| Configuration | Exacte | Partielle | Fausse | Abstention | Exacte+Partielle | Citations |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| LLM seul | 5 | 7 | 0 | 0 | 12/12 | 0/12 |
| RAG hybride | 5 | 2 | 2 | 3 | 7/12 | 12/12 |
| GraphRAG + règles | 1 | 4 | 5 | 2 | 5/12 | 10/12 |

- Réponse finale `N3-01` avec citations : `06` §4.
- Citations vérifiées contre les passages réellement envoyés ; GraphRAG :
  `10/10` réponses non-abstentionnaires citent une source valide (`invalid = 0`,
  `6` réponses réparées par un bloc `Sources` déterministe) ; les `2` abstentions
  (`N3-06`, `N1-07`) sont exemptées et portent un marqueur explicite.
- Détail : `06` §1–§4, `results/answer_evaluation.json`.

### 6.3 Règles et graphe

- Déclenchements Graphe : `R0` 12, `R1` 10, `R2` 10, `R3` 10, `R4` 1,
  `R5` 0, `R6` 2, `R7` 0, `NUMERIC_VERIFY` 10.
- RAG hybride : `RAG_R1` 12 (`60` passages gardés, `0` rejeté), `RAG_R2` 12
  (`0` conflit), `NUMERIC_VERIFY` 12 (`61` valeurs, `14` absentes, `7` bloquées).
- Tests : `127` tests, `OK` (`results/unittest.log`).
- Graphe : `111 145` relations, `604` rejetées par la validation de citation.
- Validation manuelle : `21/30` justes (`70,0 %`), `8` fausses, `1` incertaine.
- Détail : `05`, `06` §2.

---

## 7. Ce qui reste à faire côté formulaire

1. Recopier le **Dépôt** et le **Lien vers une preuve** ci-dessus.
2. Remplacer la ligne « Aide au code » par le nom exact de l'outil utilisé.
3. Choisir **« Partiellement rempli »** pour la Décision tant que le point 2
   n'est pas fait ; passer à **« Rempli »** ensuite.
