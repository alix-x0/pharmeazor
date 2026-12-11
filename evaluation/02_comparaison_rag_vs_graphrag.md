# RAG (Hybride RRF) vs. Retrieval Graphe — 50 Questions Cliniques

## 0. Ce qui est réellement mesuré

- **RAG :** BM25 + BGE-M3 dense, fusion RRF document-level.
- **Graphe :** Neo4j AuraDB (`15287` nœuds / `111145` relations), requêtes Cypher brutes, `max_facts=3`, sans règles R0–R7. Mesure du `2026-12-05T03:01:37`.
- **Ce n'est pas** le pipeline complet « graphe + règles R0–R7 » : les règles d'inférence sont évaluées séparément dans `06_evaluation_reponses.md` et `03_preuves_et_problemes.md`.
- Le benchmark Neo4j AuraDB reste dans `04_live_neo4j_vs_llm.md`.

## 1. Synthèse

| Périmètre | RAG Hybride (document) | Graphe Neo4j |
| :--- | :---: | :---: |
| Toutes questions avec GT (37) | 59.5% (22/37) | 45.9% (17/37) |
| Références strictement exactes (27) | 77.8% (21/27) | 59.3% (16/27) |
| Références résolues (37) | 70.3% (26/37) | 67.6% (25/37) |
| MRR document (37 GT) | `0.405` | `0.460` |
| Latence moyenne retrieval | `319.9 ms` | `62.0 ms` |

## 2. Sous-ensemble « multi-sauts » (heuristique)

> Le tag « multi-sauts » est dérivé de `bloc == N3` ou du type de question. Ce n'est pas une annotation clinique indépendante : 10 vignettes N3 sont concernées (10 questions avec GT).

| ID | Bloc | Type | RAG doc | Graphe |
| :--- | :---: | :--- | :---: | :---: |
| N3-01 | N3 | Contexte patient - interaction | 1 | 0 |
| N3-02 | N3 | Contexte patient - grossesse | 0 | 1 |
| N3-04 | N3 | Contexte patient - contre-indication | 1 | 1 |
| N3-05 | N3 | Contexte patient - contre-indication | 1 | 0 |
| N3-06 | N3 | Contexte patient - interaction | 0 | 0 |
| N3-07 | N3 | Contexte patient - interaction | 1 | 0 |
| N3-08 | N3 | Contexte patient - mise en route | 0 | 0 |
| N3-09 | N3 | Contexte patient - sujet âgé | 0 | 0 |
| N3-10 | N3 | Contexte patient - indication | 1 | 1 |
| N3-11 | N3 | Contexte patient - contre-indication | 0 | 0 |

## 3. Détail des 50 questions

| ID | Bloc | RAG doc | RAG chunk | Graphe | Faits graphe |
| :--- | :---: | :---: | :---: | :---: | :--- |
| N1-01 | N1 | 1 | 1 | 0 | DOLIPRANE 1000 MG, COMPRIMÉ -[HAS_MAX_DOSE]-> Posologie recommandée : environ 60... |
| N1-02 | N1 | N/A | N/A | N/A | DOLIPRANE 2,4% -[CONTAINS_ACTIVE_INGREDIENT]-> Paracétamol |
| N1-03 | N1 | 0 | 0 | 0 | DOLIRHUME -[CONTAINS_ACTIVE_INGREDIENT]-> Paracetamol/pseudoephedrine (sous form... |
| N1-04 | N1 | 0 | 0 | 0 | XAMADOL -[CONTAINS_ACTIVE_INGREDIENT]-> Paracetamol/tramadol chlorhydrate |
| N1-05 | N1 | 1 | 1 | 1 | BIOFENAC -[TREATS]-> Inflammatoire du diclofénac, de l'importance des |
| N1-06 | N1 | 1 | 1 | 1 | FLAGYL -[TREATS]-> Elles sont limitées aux infections dues aux germes définis co... |
| N1-07 | N1 | N/A | N/A | N/A | CIPROFLOXACINE BEKER -[CONTAINS_ACTIVE_INGREDIENT]-> Ciprofloxacine chlorhydrate... |
| N1-08 | N1 | 1 | 1 | 1 | LAZARTAN -[HAS_MAX_DOSE]-> Exceptionnels, la posologie pourra être augmentée jus... |
| N1-09 | N1 | 1 | 1 | 1 | DETENSIEL -[HAS_MAX_DOSE]-> La posologie maximale recommandée est de 20 mg une f... |
| N1-10 | N1 | N/A | N/A | N/A | CEBREX 100 -[CONTAINS_ACTIVE_INGREDIENT]-> Célécoxib |
| N1-11 | N1 | N/A | N/A | N/A | ASPIRINE CARDIO -[CONTAINS_ACTIVE_INGREDIENT]-> Acide acétylsalicylique |
| N1-12 | N1 | 0 | 0 | 0 | CO-IRBEZART -[CONTAINS_ACTIVE_INGREDIENT]-> Irbesartan/hydrochlorothiazide |
| N1-13 | N1 | 1 | 0 | 1 | IBUPROFENE BIOGARAN CONSEIL 400 MG, COMPRIMÉ PELLICULÉ -[HAS_POSOLOGY]-> Si un p... |
| N2-01 | N2 | 0 | 0 | 1 | Ibuprofène -[HAS_ATC_CODE]-> M01ae01 |
| N2-02 | N2 | 1 | 1 | 0 | DOLIPRANE 1000 MG, COMPRIMÉ -[HAS_MAX_DOSE]-> Posologie recommandée : environ 60... |
| N2-03 | N2 | 1 | 1 | 0 | AMLODIPINE -[CONTAINS_ACTIVE_INGREDIENT]-> Amlodipine besilate exprime en amlodi... |
| N2-04 | N2 | 1 | 1 | 1 | METRONIDAZOLE ARROW 500 MG, COMPRIMÉ PELLICULÉ SÉCABLE -[TREATS]-> Prévention de... |
| N2-05 | N2 | 1 | 1 | 1 | BISOPROLOL REF 10 MG, COMPRIMÉ PELLICULÉ SÉCABLE -[HAS_MAX_DOSE]-> La posologie... |
| N2-06 | N2 | 0 | 0 | 0 | Ceftriaxone -[HAS_ATC_CODE]-> J01dd04 |
| N2-07 | N2 | 0 | 0 | 0 | AMOXICILLINE/ACIDE CLAVULANIQUE ALMUS 500 MG/62,5 MG ADULTES, COMPRIMÉ PELLICULÉ... |
| N2-08 | N2 | 1 | 1 | 1 | Doxycycline -[CONTRAINDICATED_FOR]-> This drug is contraindicated in persons who... |
| N2-09 | N2 | 0 | 0 | 1 | Spironolactone -[HAS_ATC_CODE]-> C03da01 |
| N2-10 | N2 | 1 | 0 | 0 | ASPIRINE CARDIO -[CONTAINS_ACTIVE_INGREDIENT]-> Acide acétylsalicylique |
| N3-01 | N3 | 1 | 1 | 0 | DOLIPRANE 1000 MG, COMPRIMÉ -[CONTAINS_ACTIVE_INGREDIENT]-> Paracétamol |
| N3-02 | N3 | 0 | 0 | 1 | Ibuprofène -[HAS_ATC_CODE]-> M01ae01 |
| N3-03 | N3 | N/A | N/A | N/A | DOLIPRANE 2,4% -[CONTAINS_ACTIVE_INGREDIENT]-> Paracétamol |
| N3-04 | N3 | 1 | 1 | 1 | Spironolactone -[CONTRAINDICATED_FOR]-> · hypersensibilité à la substance active... |
| N3-05 | N3 | 1 | 1 | 0 | Bisoprolol -[HAS_ATC_CODE]-> C07ab07 |
| N3-06 | N3 | 0 | 0 | 0 | DOLIRHUME -[CONTAINS_ACTIVE_INGREDIENT]-> Paracetamol/pseudoephedrine (sous form... |
| N3-07 | N3 | 1 | 1 | 0 | Métronidazole -[INTERACTS_WITH]-> Anticoagulants oraux |
| N3-08 | N3 | 0 | 0 | 0 | Ramipril -[TREATS]-> · traitement de l’insuffisance cardiaque symptomatique |
| N3-09 | N3 | 0 | 0 | 0 | XAMADOL -[CONTAINS_ACTIVE_INGREDIENT]-> Paracetamol/tramadol chlorhydrate |
| N3-10 | N3 | 1 | 1 | 1 | LAZARTAN -[TREATS]-> Traitement de l'hypertension artérielle essentielle |
| N3-11 | N3 | 0 | 0 | 0 | XAMADOL -[CONTAINS_ACTIVE_INGREDIENT]-> Paracetamol/tramadol chlorhydrate |
| TR-01 | TR | 1 | 1 | 1 | MIBRAL -[HAS_MAX_DOSE]-> Par jour, qui peut être augmentée jusqu’à une posologie... |
| TR-02 | TR | 1 | 1 | 1 | MIBRAL -[CONTAINS_ACTIVE_INGREDIENT]-> Amlodipine besilate exprime en amlodipine |
| TR-03 | TR | 0 | 0 | 0 | EXFORGE -[CONTAINS_ACTIVE_INGREDIENT]-> Amlodipine besilate exprime en amlodipin... |
| TR-04 | TR | 0 | 0 | 0 | Paracétamol / codéine -[HAS_ATC_CODE]-> N02aj06 |
| TR-05 | TR | 1 | 0 | 0 | DOLIPRANE 1000 MG, COMPRIMÉ -[HAS_MAX_DOSE]-> Posologie recommandée : environ 60... |
| TR-06 | TR | 1 | 1 | 1 | FLAGYL -[CONTRAINDICATED_FOR]-> · hypersensibilité au métronidazole ou à la fami... |
| TR-07 | TR | 1 | 1 | 1 | IBUPROFENE BIOGARAN CONSEIL 400 MG, COMPRIMÉ PELLICULÉ -[HAS_POSOLOGY]-> Si un p... |
| TR-08 | TR | 0 | 0 | 0 | DOLIPRANE 1000 MG, COMPRIMÉ -[HAS_MAX_DOSE]-> Posologie recommandée : environ 60... |
| HS-01 | HS | N/A | N/A | N/A | no_entity_match |
| HS-02 | HS | N/A | N/A | N/A | no_relations_found |
| HS-03 | HS | N/A | N/A | N/A | DOLIPRANE 1000 MG, COMPRIMÉ -[CONTAINS_ACTIVE_INGREDIENT]-> Paracétamol |
| HS-04 | HS | N/A | N/A | N/A | FLAGYL -[CONTAINS_ACTIVE_INGREDIENT]-> Métronidazole |
| HS-05 | HS | N/A | N/A | N/A | DOLIPRANE 1000 MG, COMPRIMÉ -[CONTAINS_ACTIVE_INGREDIENT]-> Paracétamol |
| HS-06 | HS | N/A | N/A | N/A | no_entity_match |
| HS-07 | HS | N/A | N/A | N/A | Paracétamol -[HAS_ATC_CODE]-> N02be01 |
| HS-08 | HS | N/A | N/A | N/A | no_relations_found |
