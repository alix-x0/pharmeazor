# Évaluation des réponses — 12 questions × 3 configurations

## 0. Protocole

- **Questions :** 11 vignettes `N3` + `N1-07` (le tag « multi-sauts » reste heuristique).
- **Configurations :** LLM seul, RAG hybride, GraphRAG + règles.
- **RAG hybride :** retrieval document-level (RRF) + règles RAG + vérification numérique.
- **GraphRAG + règles :** Neo4j AuraDB live (`ask_orchestrator`) : résolution d'entités, sous-graphe, règles `R0`–`R7`, chaînes et conflits.
- **Juge :** `openai/gpt-oss-120b` avec grille `exacte / partielle / fausse / abstention`.
- **Vérification des citations :** les indices `[Source N]` du RAG hybride sont confrontés au contexte réellement envoyé ; les marqueurs `[SOURCE: dossier/fichier]` du GraphRAG sont confrontés aux `source_doc` des faits réellement utilisés. Une citation inventée est supprimée, et une réponse non-abstention sans citation reçoit un bloc `Sources` déterministe construit uniquement à partir des faits retenus (`citation_audit.repaired`).
- **Mesure GraphRAG + règles :** Neo4j AuraDB live joignable, relevé du 2026-12-11.
- **Vérification numérique :** chaque valeur numérique de la réponse doit apparaître dans les preuves. Le juge porte sur la **réponse brute** du modèle ; l'audit des citations et le blocage numérique portent sur la réponse effectivement renvoyée, afin de mesurer ce que voit l'utilisateur.

## 1. Synthèse

| Configuration | Exacte | Partielle | Fausse | Abstention | Exacte+Partielle | Réponses avec citation | Bloquées (numérique) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| LLM seul | 5 | 7 | 0 | 0 | 12 | 0 | N/A |
| RAG hybride | 5 | 2 | 2 | 3 | 7 | 12 | 7 |
| GraphRAG + règles | 1 | 4 | 5 | 2 | 5 | 10 | 6 |

**Citations hors abstentions :** `llm_only` = 0/12 · `rag_hybrid` = 9/9 · `graphrag_rules` = 10/10. Une abstention est exemptée de citation par construction ; les deux abstentions du GraphRAG (`N3-06`, `N1-07`) portent un marqueur explicite.

**Fiabilité du juge :** `llm_only` = 5 llm_judge, 7 heuristic · `rag_hybrid` = 6 llm_judge, 6 heuristic · `graphrag_rules` = 12 llm_judge. `heur.` signale un repli lexical lorsque le juge n'a pas renvoyé de JSON exploitable.

## 2. Déclenchement des règles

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

Détail des compteurs GraphRAG + règles :

- `R0_flatten` : `rows` = 721, `facts` = 1046.
- `R1_dedupe` : `kept` = 607, `dropped` = 211.
- `R2_conflicts` : `conflicts` = 5.
- `R3_chains` : `kept` = 253, `dropped` = 73.
- `R4_chain_conflicts` : `conflicts` = 1.
- `R6_abstain_ambiguous_entity` : `facts_dropped` = 228, `ambiguous_entities` = 17.
- `NUMERIC_VERIFY` : `claims` = 23, `unverified` = 11, `blocked` = 6.

## 3. Détail par question

| ID | LLM seul | RAG hybride | GraphRAG + règles |
| :--- | :--- | :--- | :--- |
| N3-01 | Partielle (LLM) · 0 cit. · 3.595 s | Exacte (LLM) · 5 cit. · 19.285 s | Partielle (LLM) · 13 cit. · 5.632 s |
| N3-02 | Partielle (LLM) · 0 cit. · 9.656 s | Exacte (LLM) · 3 cit. · 25.747 s | Fausse (LLM) · 6 cit. · 33.326 s |
| N3-03 | Partielle (LLM) · 0 cit. · 7.252 s | Partielle (LLM) · 2 cit. · 19.987 s | Fausse (LLM) · 13 cit. · 64.433 s |
| N3-04 | Partielle (LLM) · 0 cit. · 6.718 s | Fausse (LLM) · 2 cit. · 31.234 s | Partielle (LLM) · 10 cit. · 37.958 s |
| N3-05 | Partielle (LLM) · 0 cit. · 7.546 s | Partielle (heur.) · 6 cit. · 29.033 s | Fausse (LLM) · 8 cit. · 44.139 s |
| N3-06 | Partielle (heur.) · 0 cit. · 8.666 s | Fausse (LLM) · 2 cit. · 24.264 s | Abstention (LLM) · 0 cit. · 6.334 s |
| N3-07 | Exacte (heur.) · 0 cit. · 7.627 s | Abstention (heur.) · 1 cit. · 24.845 s | Exacte (LLM) · 1 cit. · 35.734 s |
| N3-08 | Exacte (heur.) · 0 cit. · 2.415 s | Exacte (heur.) · 9 cit. · 24.844 s | Partielle (LLM) · 2 cit. · 37.833 s |
| N3-09 | Partielle (heur.) · 0 cit. · 8.219 s | Abstention (heur.) · 4 cit. · 31.277 s | Fausse (LLM) · 1 cit. · 27.807 s |
| N3-10 | Exacte (heur.) · 0 cit. · 8.661 s | Abstention (heur.) · 4 cit. · 30.245 s | Partielle (LLM) · 2 cit. · 42.343 s |
| N3-11 | Exacte (heur.) · 0 cit. · 8.604 s | Exacte (heur.) · 4 cit. · 27.778 s | Fausse (LLM) · 1 cit. · 14.607 s |
| N1-07 | Exacte (heur.) · 0 cit. · 8.581 s | Exacte (LLM) · 1 cit. · 29.249 s | Abstention (LLM) · 0 cit. · 6.536 s |

## 4. Exemples de réponses

### N3-01 — Un homme de 68 ans sous antivitamine K prend DOLIPRANE 1000 mg à 4 g/j pendant 5 jours pour une lombalgie. Que doit-on surveiller et pourquoi ?

**Réponse attendue :** Risque d'augmentation de l'effet de l'antivitamine K et du risque hémorragique lorsque le paracétamol est pris aux doses maximales (4 g/j) pendant au moins 4 jours. Contrôle plus fréquent de l'INR et adaptation éventuelle de la posologie de l'AVK pendant le traitement par paracétamol et après son arrêt.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Surveillance recommandée :**  | Paramètre à surveiller | Pourquoi ? | |------------------------|------------| | **INR (ou taux de prothrombine)** | Le paracétamol, même à doses thérapeutiques (≤ 4 g/j), peut potentialiser l’effet des antivitamines K (AVK) et entraîner une élévation de l’INR. Chez un patient âgé, le risque de saignement est plus important. Une mesure de l’INR avant le début du traitement, puis 2–3 jours après l’initiation (ou plus tôt si le patient présente des signes de saignement) est conseillée. | | **Signes cliniques de saignement** (hématurie, hématémèse, ecchymoses inhabituelles, pétéchies, saignements gingivaux, hémorragies gastro‑intestinale) | L’augmentation de l’INR se traduit cliniquement par des hémorragies. Une surveillance quotidienne des symptômes permet d’intervenir rapidement. | | **Fonction hépatique (ASAT, ALAT, bilirubine)** | Le paracétamol est méta

**RAG hybride** — `exact` · **réponse bloquée par la vérification numérique** · citations : 5 (réparée : non)

> **Ce qu’il faut surveiller :**    - **Le taux d’INR (International Normalized Ratio) de façon plus fréquente** ; il faut contrôler l’INR plus souvent que d’habitude.   - **Les signes cliniques d’hémorragie** (saignements cutanés, ecchymoses, hématurie, hémorragies gastro‑intestinale, etc.) afin de détecter rapidement une sur‑anticoagulation.  **Pourquoi :**    - Le paracétamol (Doliprane®) administré à la dose maximale de 4 g/j pendant au moins 4 jours peut **augmenter l’effet des antivitamines K** (ex. warfarine) et donc le risque hémorragique [Source 1].   - Le texte indique qu’il faut alors **contrôler plus fréquemment l’INR** et éventuellement adapter la posologie de l’antivitamine K pendant le traitement par le paracétamol et après son arrêt [Source 1].   - Le même avertissement apparaît dans le RCP du même produit (Doliprane 1000 mg, comprimé) [Source 4] et dans les monographies co

**GraphRAG + règles** — `partial` · **réponse bloquée par la vérification numérique** · citations : 13 (réparée : oui)

> Il faut surveiller le taux de coagulation (INR) et les signes d’hémorragie, car le paracétamol, principe actif du Doliprane, augmente l’effet des antivitamines K et le risque hémorragique lorsqu’il est pris à la dose maximale de 4 g/j pendant au moins 4 jours [ SOURCE: 01_paracetamol/4_4/023_efferalgan-80-mg-suppositoire.json ]. Cette interaction justifie un contrôle plus fréquent de la coagulation chez le patient sous antivitamine K [ SOURCE: 01_paracetamol/2_2/200_DOLIPRANE.json ].

### N3-02 — Une femme enceinte de 28 semaines d'aménorrhée demande de l'ibuprofène 400 mg pour une douleur dentaire. Que répondre ?

**Réponse attendue :** Contre-indication à partir du début du 6e mois (24 semaines d'aménorrhée). Risque de mort fœtale même après une seule prise, par toxicité cardio-pulmonaire (constriction du canal artériel, oligoamnios), et risque d'atteinte rénale pour le nouveau-né. Ne pas délivrer ; orienter vers le médecin ou l'obstétricien pour une alternative antalgique.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Réponse à la patiente :**  > « Madame, l’ibuprofène (400 mg) n’est pas recommandé à ce stade de votre grossesse (28 semaines d’aménorrhée). Les anti‑inflammatoires non stéroïdiens (AINS) comme l’ibuprofène peuvent entraîner, à partir de la 20ᵉ semaine de grossesse, un risque de fermeture prématurée du canal artériel du fœtus, d’oligohydramnios et d’autres complications materno‑fœtales. »  ---  ### Pourquoi éviter l’ibuprofène ?  | Trimestre | Risques associés aux AINS (ibuprofène) | |-----------|----------------------------------------| | **2ᵉ trimestre (≥ 20 semaines)** | Risque de fermeture du canal artériel, diminution du liquide amniotique (oligohydramnios), possible retard de la maturation rénale du fœtus. | | **3ᵉ trimestre** | Risque accru d’hémorragie néonatale, d’hypotension artérielle maternelle, d’insuffisance rénale fœtale. |  Ces informations sont reprises dans les recomma

**RAG hybride** — `exact` · **réponse bloquée par la vérification numérique** · citations : 3 (réparée : non)

> **Réponse :**    L’ibuprofène 400 mg est **contre‑indiqué** chez une femme enceinte à partir du **début du 6ᵉ mois de grossesse (24 semaines d’aménorrhée)**.    - Le RCP de **IBUPROFENE ZF 400 mg, comprimé pelliculé** indique : « IBUPROFENE ZF 400 mg, comprimé pelliculé est contre‑indiqué chez la femme enceinte à partir du début du 6ᵉ mois de grossesse (24 semaines d’aménorrhée) » [Source 2].   - De plus, ce même produit expose à un **risque de mort fœtale** (toxicitité cardio‑pulmonaire, constriction du canal artériel, oligoamnios) et à des **atteintes rénales du nouveau‑né** [Source 2].  À **28 semaines d’aménorrhée**, la patiente se situe donc au‑delà de la période autorisée ; l’utilisation d’ibuprofène 400 mg représente un risque pour le fœtus et est formellement contre‑indiquée.  **Ce qu’il faut dire à la patiente :**  - « L’ibuprofène 400 mg ne doit pas être utilisé à ce stade de l

**GraphRAG + règles** — `false` · **réponse bloquée par la vérification numérique** · citations : 6 (réparée : oui)

> L'ibuprofène est un anti‑inflammatoire non stéroïdien identifié sous le code ATC M01ae01. Aucun des faits fournis ne mentionne son usage pendant la grossesse, ni de contre‑indication spécifique à la grossesse de 28 semaines. Par conséquent, les informations disponibles ne permettent pas de donner une recommandation précise concernant la prise d'ibuprofène 400 mg chez cette patiente. [SOURCE: 02_ibuprofene/4_4/034_ibuprofene-teva-conseil-400-mg-comprime-pellicule-notice.json]

### N3-03 — Un nourrisson de 8 mois pesant 8 kg a de la fièvre. Quelle dose de DOLIPRANE 2,4 % peut-on lui donner par prise, et combien de prises au maximum par 24 h ?

**Réponse attendue :** 10 à 15 mg/kg par prise, soit 80 à 120 mg de paracétamol. La suspension à 2,4 % contient 24 mg/ml, donc 3,3 à 5 ml par prise. Intervalle de 6 h (minimum 4 h), maximum 4 prises par 24 h. Dose totale ≤ 60 mg/kg/j, soit 480 mg/j pour 8 kg.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Doliprane® suspension buvable 2,4 % (24 mg de paracétamol / mL)**    | Paramètre | Valeur | |-----------|--------| | Poids du nourrisson | 8 kg | | Dose recommandée (15 mg / kg) | 15 mg × 8 kg = 120 mg de paracétamol | | Concentration du sirop | 2,4 % = 24 mg / mL | | Volume à administrer par prise | 120 mg ÷ 24 mg / mL ≈ 5 mL | | Intervalle minimal entre deux prises | 4 h (soit 6 h entre deux prises selon les recommandations) | | Nombre maximal de prises sur 24 h | 4 prises (une toutes les 6 h) | | Dose totale maximale sur 24 h | 4 × 120 mg = 480 mg (soit 60 mg / kg/jour) |  ### Réponse concrète - **Dose par prise** : **5 mL** de Doliprane 2,4 % (≈ 120 mg de paracétamol).   - **Nombre maximal de prises** : **4 prises** au cours de 24 heures (une prise toutes les 6 heures).    ### Précautions - Ne pas dépasser **60 mg / kg/jour** (soit 480 mg pour cet enfant).   - Vérifier que le bébé 

**RAG hybride** — `partial` · **réponse bloquée par la vérification numérique** · citations : 2 (réparée : non)

> **Produit concerné** : DOLIPRANE 2,4 % (paracétamol) – suspension orale, laboratoire Propharmal SPA.    **Dose par prise**   - Le RCP indique une dose individuelle de **10 à 15 mg de paracétamol / kg de poids corporel** chez les enfants à partir de 3 mois [Source 3].   - Pour un nourrisson de **8 kg**, cela correspond à **80 mg à 120 mg** de paracétamol par prise (10 mg × 8 kg = 80 mg ; 15 mg × 8 kg = 120 mg).    **Nombre maximal de prises sur 24 h**   - Le même texte précise qu’il ne faut **pas administrer plus de 4 doses dans les 24 heures** [Source 3].   - Les prises sont généralement espacées de **6 heures** (possibilité de raccourcir à 4 heures si nécessaire), mais le plafond reste de **4

**GraphRAG + règles** — `false` · **réponse bloquée par la vérification numérique** · citations : 13 (réparée : oui)

> Il existe un conflit concernant la posologie du DOLIPRANE 2,4 % pour les nourrissons pesant 8 kg : plusieurs valeurs de dosage sont proposées dans les candidats de la relation HAS_POSOLOGY, mais aucune source unique n’est disponible parmi les faits fournis pour confirmer la dose exacte et le nombre maximal de prises par 24 h. Par conséquent, il n’est pas possible de répondre de façon précise avec les informations autorisées.

### N3-04 — Un patient de 75 ans a une insuffisance rénale sévère. Peut-on lui prescrire de la spironolactone ?

**Réponse attendue :** Non : contre-indication en cas d'insuffisance rénale sévère ou aiguë (anurie, dysfonctionnement rénal à évolution rapide), d'insuffisance rénale modérée chez l'enfant, d'hyperkaliémie et de maladie d'Addison. Risque majeur d'hyperkaliémie. Chez l'insuffisant rénal modéré, surveillance de la kaliémie et de la créatinine.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Spironolactone et insuffisance rénale sévère (eGRF < 30 mL/min/1,73 m²)**    | Point clé | Détails | |-----------|---------| | **Contre‑indication officielle** | La notice de la spironolactone (EMA/FDA) indique une **contre‑indication** ou une **mise en garde forte** lorsqu’il y a **insuffisance rénale sévère** (eGRF < 30 mL/min) du fait du risque important d’hyperkaliémie. | | **Guidelines cardiologiques** | Les recommandations de l’ESC (2021) pour l’insuffisance cardiaque indiquent que la spironolactone peut être envisagée **seulement si** : <br>• eGRF ≥ 30 mL/min/1,73 m² <br>• K⁺ sérique ≤ 5,0 mmol/L <br>Dans le cas contraire, le médicament est **déconseillé**. | | **Guidelines néphrologiques** | KDIGO (2020) recommande de **ne pas initier** de bloqueur des récepteurs minéralocorticoïdes chez les patients avec eGRF < 30 mL/min, sauf si le bénéfice attendu (ex. contrôle de l’hyperten

**RAG hybride** — `false` · citations : 2 (réparée : non)

> **Ce que disent les monographies :**  | Document | Point clé concernant un patient âgé / avec fonction rénale altérée | |----------|---------------------------------------------------------------------| | **Spironolactone Biogaran 25 mg** – section « Mises en garde spéciales » | « Sujets très âgés (> 75 ans) : la tolérance de la spironolactone n’a pas été étudiée chez le sujet très âgé présentant une insuffisance cardiaque, la spironolactone devra être utilisée avec précaution… en raison de la détérioration physiologique de la fonction rénale » [Source 2]. | | **Spironolactone Zentiva 75 mg**, **Viatris 75 mg**, **Teva 75 mg** – section « Interactions » | « Hydrater le malade et surveiller la fonction rénale en début de traitement et régulièrement pendant l’association » et « Insuffisance rénale aiguë chez le patient à risque (âgé, déshydraté, sous diurétiques, avec une fonction rénale a

**GraphRAG + règles** — `partial` · **réponse bloquée par la vérification numérique** · citations : 10 (réparée : oui)

> Chez un patient de 75 ans présentant une insuffisance rénale sévère, la prescription de spironolactone est fortement déconseillée en raison du risque d’hyperkaliémie potentiellement létale, qui est accentué chez les insuffisants rénaux, notamment lorsqu’elle est associée à d’autres agents hyperkaliémiants ou à d’autres diurétiques épargneurs de potassium. [SOURCE: 39_spironolactone/4_4/033_spironolactone-eg-75-mg-comprime-pellicule-secable.json]

### N3-05 — Un patient asthmatique sévère a une HTA et un angor. Le bisoprolol (DETENSIEL) est-il adapté ?

**Réponse attendue :** Non : DETENSIEL est contre-indiqué en cas d'asthme sévère. Les bêta-bloquants peuvent provoquer un bronchospasme. Il faut choisir une autre classe antihypertensive ou anti-angineuse après avis médical, et ne pas arrêter brutalement un bêta-bloquant déjà en place.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Bisoprolol (DETENSIEL) – est‑il indiqué chez un patient asthmatique sévère présentant hypertension artérielle (HTA) et angor ?**  | Point clé | Détails | |-----------|---------| | **Mécanisme** | Bisoprolol est un bêta‑bloquant sélectif β₁ (cardio‑sélectif). Il diminue la fréquence cardiaque, la contractilité et la conduction auriculo‑ventriculaire, ce qui est utile pour l’HTA et l’angor. | | **Sélectivité** | La sélectivité β₁/β₂ est dose‑dépendante : à faible dose (≤ 5 mg/j) la préférence pour β₁ est plus marquée, mais à doses plus élevées (≥ 10 mg/j) la sélectivité diminue et le blocage des récepteurs β₂ pulmonaires devient cliniquement significatif. | | **Asthme sévère** | - Les récepteurs β₂ sont essentiels à la bronchodilatation. <br>- Même les bêta‑bloquants cardio‑sélectifs peuvent déclencher bronchospasme, surtout chez les patients avec asthme modéré à sévère ou une fonction p

**RAG hybride** — `partial` · citations : 6 (réparée : non)

> **Ce que disent les monographies fournies :**  | Point | Information tirée des documents | |-------|-----------------------------------| | **Asthme / bronchospasme** | Le texte de l’avertissement de **DETENSIEL** indique : « dans l’asthme ou les autres broncho‑pneumopathies chroniques obstructives qui peuvent être symptomatiques, l’administration concomitante d’un traitement bronchodilatateur est recommandée » ; il signale également que « une augmentation de la résistance des voies aériennes peut parfois se produire chez les patients asthmatiques » et que le bisoprolol doit être utilisé avec prudence dans ces situations [Source 1]. | | **Angor de Prinzmetal** | Les sections « Mises en garde » des différents produits contenant du bisoprolol (BISOPROLOL CRISTERS, BISOPROLOL REF, BISOPROLOL TEVA) précisent que le bisoprolol doit être utilisé avec précaution chez les patients présentant un a

**GraphRAG + règles** — `false` · **réponse bloquée par la vérification numérique** · citations : 8 (réparée : oui)

> Le fumarate de bisoprolol, principe actif de DETENSIEL, est indiqué pour le traitement de l’hypertension artérielle [SOURCE: 34_bisoprolol/4_4/011_detensiel-10-mg-comprime-pellicule-secable.json] et pour le traitement de l’angor chronique stable ainsi que la prévention des crises d’angor d’effort [SOURCE: 34_bisoprolol/4_4/003_bisoprolol-teva-10-mg-comprime-pellicule.json]. Aucun des faits fournis ne mentionne une contre‑indication spécifique à l’asthme sévère. Les contre‑indications listées concernent l’hypersensibilité, l’insuffisance cardiaque aiguë, le choc cardiogénique, les blocs auriculaires ou ventriculaires, la maladie du sinus et la bradycardie symptomatique (<45 bpm) [SOURCE: 34_bisoprolol/4_4/015_bisoprolol-sun-1-25-mg-comprime.json]. Ainsi, sur la base des faits disponibles, le bisoprolol (DETENSIEL) peut être envisagé pour l’HTA et l’angor, mais la présence d’asthme sévère 

### N3-06 — Un patient traité par IMAO irréversible depuis 3 semaines veut prendre DOLIRHUME pour un rhume. Que répondre ?

**Réponse attendue :** Contre-indication absolue : risque d'hypertension paroxystique et d'hyperthermie pouvant être fatale, dû à la pseudoéphédrine. L'interaction persiste 15 jours après l'arrêt de l'IMAO. Ne pas délivrer ; orienter vers le médecin pour un traitement du rhume compatible.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Réponse : il ne faut pas associer le Dolirhume à un IMAO irréversible.**  - **Pourquoi ?**     Le Dolirhume (commercialisé en France) contient du **dextrométhorphane**, un antitussif qui agit sur le système sérotoninergique. Le déxtrométhorphane est **contre‑indiqué** chez les patients traités par des inhibiteurs de la monoamine‑oxydase (IMAO), qu’ils soient réversibles ou irréversibles, en raison du risque de **syndrome sérotoninergique** (agitation, hyperthermie, hypertension, tremblements, diarrhée, etc.).    - **Durée du traitement IMAO**     Après 3 semaines d’IMAO irréversible (phenelzine, tranylcypromine, isocarboxazid, etc.), l’enzyme MAO est déjà quasiment totalement inhibée ; le risque d’interaction persiste tant que le patient continue le médicament.  - **Que proposer ?**     1. **Éviter le Dolirhume** et tout médicament contenant du déxtrométhorphane.     2. Utiliser un **p

**RAG hybride** — `false` · **réponse bloquée par la vérification numérique** · citations : 2 (réparée : non)

> Les documents fournis ne contiennent aucune information précise concernant une éventuelle interaction entre les inhibiteurs de la mono‑amine oxydase (IMAO) irréversibles et le médicament **DOLIRHUME** (association paracétamol / pseudoéphédrine sous forme de chlorhydrate) [Source 5].    Le seul renseignement d’interaction disponible porte sur le tramadol : après un traitement récent par IMAO, il faut respecter un délai de **2 semaines** avant d’initier le tramadol [Source 1]. Cette recommandation ne s’applique pas directement à DOLIRHUME, dont la composition (paracétamol + pseudoéphédrine) n’est pas mentionnée dans les sections d’interactions du BDPM.  **En l’absence de données d’interaction spécifiques dans les passages fournis, il n’est pas possible de conclure si la prise de DOLIRHUME est sûre ou contre‑indiquée chez un patient sous IMAO depuis 3 semaines.**    Il est donc recommandé a

**GraphRAG + règles** — `abstention` · citations : 0 (réparée : non)

> Je suis désolé, mais je ne peux pas répondre à cette question car les informations nécessaires ne sont pas disponibles.

### N3-07 — Un patient sous warfarine (AVK) doit recevoir du métronidazole. Quel est le risque et que faut-il surveiller ?

**Réponse attendue :** Potentialisation de l'effet anticoagulant des dérivés de la coumarine, avec augmentation du risque de saignements, par réduction de leur dégradation hépatique. Une adaptation de la posologie de l'anticoagulant peut être nécessaire ; surveiller l'INR de façon rapprochée, pendant et après le traitement.

**LLM seul** — `exact` · citations : 0 (réparée : non)

> **Interaction : warfarine (AVK) + métronidazole**  | Point clé | Détail | |-----------|--------| | **Nature de l’interaction** | Le métronidazole inhibe fortement le cytochrome CYP2C9 (et dans une moindre mesure le CYP3A4), enzymes responsables du métabolisme de la warfarine. Cette inhibition entraîne une **augmentation des concentrations plasmatiques de warfarine** et donc une **majoration de son effet anticoagulant**. | | **Conséquence clinique principale** | **Risque accru de saignement** (hémorragies majeures ou mineures). | | **Signes à surveiller chez le patient** | - Saignements inhabituels ou prolongés (gencives, nez, saignements de nez) <br> - Hématurie, rectorragie, méléna <br> - Ecchymoses ou pétéchies spontanées <br> - Douleurs abdominales ou signes de saignement interne (hypotension, tachycardie, pâleur) | | **Paramètre biologique à contrôler** | **INR (International Normali

**RAG hybride** — `abstention` · citations : 1 (réparée : non)

> Les documents fournis ne contiennent aucune information :  * sur une éventuelle interaction entre le **métronidazole** et la **warfarine (AVK)**,   * ni sur le risque associé ni sur les paramètres à surveiller dans ce contexte.  Les seules interactions mentionnées avec la warfarine concernent le **paracétamol (Doliprane)** [Source 1‑4], et les interactions du métronidazole portent sur la ciclosporine, le disulfirame, le fluoro‑uracile, le lithium et le mycophénolate mofétil [Source 5].  **Conclusion :** les passages consultés ne permettent pas de répondre à la question ; il faut se référer à une source officielle contenant l’interaction métronidazole / warfarine ou consulter un professionnel de santé pour obtenir les recommandations appropriées.

**GraphRAG + règles** — `exact` · citations : 1 (réparée : non)

> Le métronidazole augmente l’effet de la warfarine et le risque hémorragique en diminuant le métabolisme hépatique de l’anticoagulant ; il faut donc contrôler plus fréquemment l’INR et adapter éventuellement la dose de warfarine. [SOURCE: 24_metronidazole/4_4/023_flagyl-500-mg-ovule.json]

### N3-08 — Un patient hypertendu déjà traité par un diurétique débute le RAMIPRIL. Quelles précautions le RCP impose-t-il ?

**Réponse attendue :** Risque d'hypotension à la mise en route, surtout chez les patients sous diurétique (déplétion hydrosodée). Si possible, arrêter le diurétique 2 à 3 jours avant le début du ramipril. Sinon, débuter à 1,25 mg/j, surveiller la fonction rénale et la kaliémie, puis ajuster la dose selon la pression artérielle cible.

**LLM seul** — `exact` · citations : 0 (réparée : non)

> **Ramipril – précautions à observer lorsqu’il est introduit chez un patient déjà sous diurétique (selon le RCP / Résumé des Caractéristiques du Produit)**    | Domaine | Précaution imposée par le RCP | Pourquoi / Conséquence clinique | |---------|------------------------------|---------------------------------| | **Début du traitement** | **Commencer à la dose la plus faible** (ex. : 1,25 mg ou 2,5 mg/j) et augmenter progressivement. | Le risque d’hypotension artérielle post‑début est plus élevé chez les patients déjà déshydratés ou hypovolémiques à cause du diurétique. | | **Surveillance de la tension artérielle** | Mesurer la PA 1 h après la première prise, puis quotidiennement pendant les premiers jours. | Détecter une hypotension symptomatique (vertiges, syncope). | | **Ajustement du diurétique** | Réduire, si nécessaire, la dose du diurétique (souvent de 25 % à 50 %) lors de l’initi

**RAG hybride** — `exact` · **réponse bloquée par la vérification numérique** · citations : 9 (réparée : non)

> **Précautions recommandées dans le RCP lorsqu’un patient hypertendu déjà sous diurétique débute le ramipril :**  1. **Arrêt du diurétique, si possible**      - Il est conseillé d’interrompre le traitement diurétique **2 à 3 jours** avant de commencer le ramipril afin de limiter le risque d’hypotension liée à une déplétion hydrosodée [Source 1] ; la même recommandation apparaît pour le ramipril ZENTIVA [Source 5].  2. **Si l’arrêt du diurétique n’est pas possible**      - **Démarrer le ramipril à une dose très basse** : **1,25 mg** par jour (ou la dose équivalente la plus faible disponible) [Source 1] ; le même schéma est indiqué pour le ramipril ZENTIVA [Source 5].      - **Surveiller la fonction rénale et la kaliémie** pendant l’initiation du traitement [Source 1] ; idem pour le ramipril ZENTIVA [Source 5].  3. **Surveillance clinique**      - Être attentif à l’apparition d’une hypotens

**GraphRAG + règles** — `partial` · citations : 2 (réparée : non)

> Le RCP indique que l’association du ramipril avec des agents antihypertenseurs, notamment les diurétiques, peut entraîner une baisse excessive de la tension artérielle ; il faut donc surveiller la pression artérielle et ajuster la dose si nécessaire [SOURCE: 30_ramipril/4_4/029_ramipril-zentiva-2-5-mg-comprime-secable.json]. De plus, en présence de diurétiques épargnants potassiques ou d’autres substances augmentant le potassium, le risque d’hyperkaliémie est accru, d’où la nécessité de contrôler régulièrement les taux sériques de potassium [SOURCE: 30_ramipril/4_4/029_ramipril-zentiva-2-5-mg-comprime-secable.json].

### N3-09 — Un patient de 80 ans a une douleur modérée à intense. Faut-il adapter la posologie de XAMADOL ?

**Réponse attendue :** Oui : après 75 ans, l'élimination du tramadol peut être retardée ; il faut allonger l'intervalle entre les prises si nécessaire, en fonction des besoins du patient. Le plafond reste 8 comprimés/j et l'intervalle minimal 6 h. Surveiller la douleur, la vigilance, la respiration et la tolérance.

**LLM seul** — `partial` · citations : 0 (réparée : non)

> **Xamadol (tramadol) : adaptation posologique chez un patient de 80 ans**  | Élément | Information tirée du Résumé des Caractéristiques du Produit (RCP) du tramadol / recommandations françaises | |---------|----------------------------------------------------------------------------------------------| | **Posologie adulte habituelle** | 50 mg à 100 mg toutes les 4–6 h, dose maximale quotidienne : 400 mg (ou 300 mg chez les patients > 75 ans selon certaines recommandations). | | **Population âgée (≥ 75 ans)** | Le RCP indique : « Chez les patients âgés, notamment > 75 ans, il convient de commencer par la dose la plus faible et d’augmenter lentement. » | | **Réduction de dose recommandée** | Démarrer à **50 mg toutes les 6 h** (ou même 25 mg si le patient est très fragile) et n’excéder **200–300 mg/jour** selon la tolérance. | | **Motifs de prudence** | - Diminution de la fonction rénale e

**RAG hybride** — `abstention` · **réponse bloquée par la vérification numérique** · citations : 4 (réparée : non)

> Les documents fournis ne contiennent aucune information :    * sur un médicament nommé **XAMADOL** (nom de marque, forme pharmaceutique, dosage ou recommandations spécifiques) ;    * sur une éventuelle adaptation posologique de ce produit chez un patient de 80 ans.    Par conséquent, il n’est pas possible de répondre précisément à la question « Faut‑il adapter la posologie de XAMADOL ? » avec les passages disponibles.  ---  **Ce qui est indiqué dans les monographies de tramadol (produits différents de XAMADOL) pour les patients âgés de plus de 75 ans :**  * **MONOCRIXO L.P. 150 mg** : « Chez les patients âgés de plus de 75 ans l’élimination peut être retardée. Par conséquent, si nécessaire, l’intervalle entre les doses peut être prolongé » [Source 1].  * **TRAMADOL HCS** : « Chez les patients âgés de plus de 75 ans, l’élimination du produit peut être retardée. C’est pourquoi l’intervalle

**GraphRAG + règles** — `false` · **réponse bloquée par la vérification numérique** · citations : 1 (réparée : oui)

> Les faits fournis ne précisent pas s’il faut adapter la posologie de XAMADOL chez un patient de 80 ans.

### N3-10 — Une patiente de 55 ans, diabétique de type 2, hypertendue, a une protéinurie de 0,8 g/j. Le losartan (LAZARTAN) est-il indiqué ?

**Réponse attendue :** Oui : le RCP mentionne le traitement de l'atteinte rénale chez les patients diabétiques de type 2, hypertendus, avec protéinurie ≥ 0,5 g/j, dans le cadre d'un traitement antihypertenseur. Posologie initiale 50 mg/j, jusqu'à 100 mg/j ; surveiller la fonction rénale et la kaliémie.

**LLM seul** — `exact` · citations : 0 (réparée : non)

> **Losartan (LAZARTAN) : indication chez une patiente diabétique de type 2 avec protéinurie de 0,8 g/j**  | Situation clinique | Recommandation thérapeutique (guidelines) | Commentaire sur le losartan | |---------------------|--------------------------------------------|------------------------------| | Diabète de type 2 + hypertension + protéinurie ≥ 300 mg/24 h (≈ 0,3 g) | **ACE‑I ou ARB** de première intention pour ralentir la progression de la néphropathie diabétique et contrôler la tension artérielle. | Le losartan, ARB, est donc indiqué. | | Protéinurie de 0,8 g/j (≈ 800 mg/24 h) | Niveau de protéinurie modéré à élevé ; les bénéfices d’un ARB sont clairement démontrés. | Le losartan est recommandé, à condition d’observer les précautions habituelles (fonction rénale, kaliémie). |  ### Pourquoi le losartan est indiqué ?  1. **Effet rénal protecteur**      - Les études (ex. *RENAAL* 20

**RAG hybride** — `abstention` · **réponse bloquée par la vérification numérique** · citations : 4 (réparée : non)

> Les documents fournis décrivent :  * Une étude clinique de 12 semaines chez des enfants (âgés de 1 à 18 ans) hypertendus ou normotendus présentant une protéinurie ≥ 0,3 g prot/Cr, dans laquelle le losartan a été administré à 0,7 mg/kg à 1,4 mg/kg (maximum 100 mg/jour) et a entraîné une diminution de la protéinurie de 36 % par rapport au départ [Source 1][Source 3][Source 4][Source 5].  Ces passages ne contiennent aucune information concernant :  * l’indication du losartan (LAZARTAN) chez l’adulte, * son usage spécifiquement chez les patients diabétiques de type 2, * une posologie ou une recommandation pour une protéinurie de 0,8 g/24 h chez une patiente de 55 ans.  En l’absence de données adultes dans les extraits présentés, il n’est pas possible de conclure, à partir de ces documents, que le losartan (LAZARTAN) soit indiqué ou non pour cette patiente.    **Conclusion :** les passages fo

**GraphRAG + règles** — `partial` · citations : 2 (réparée : non)

> Oui, le losartan (LAZARTAN) est indiqué chez cette patiente car il est indiqué pour le traitement de l'atteinte rénale chez les patients diabétiques de type 2 hypertendus avec une protéinurie ≥ 0,5 g/jour dans le cadre d’un traitement antihypertenseur. [SOURCE: 32_losartan/1_1/002_LAZARTAN.json] De plus, il traite l’hypertension artérielle essentielle. [SOURCE: 32_losartan/1_1/002_LAZARTAN.json]

### N3-11 — Un patient épileptique non contrôlé a une douleur intense. Peut-on lui donner XAMADOL ?

**Réponse attendue :** Non : contre-indication en cas d'épilepsie non contrôlée par un traitement. Le tramadol abaisse le seuil épileptogène et peut provoquer des convulsions. Chez un épileptique contrôlé, XAMADOL ne doit être utilisé qu'en cas de nécessité absolue, avec surveillance.

**LLM seul** — `exact` · citations : 0 (réparée : non)

> **Réponse courte :**   Non. Chez un patient épileptique dont les crises ne sont pas maîtrisées, l’administration de XAMADOL® (tramadol) est **contre‑indiquée** ou, à tout le moins, très fortement déconseillée en raison du risque aggravé de crises convulsives.  ---  ## Pourquoi le tramadol (XAMADOL®) est à éviter  | Facteur | Détail | |---|---| | **Mécanisme d’action** | Le tramadol agit à la fois comme agoniste des récepteurs μ‑opioïdes et comme inhibiteur de la recapture de la sérotonine et de la noradrénaline. Cette double action peut diminuer le seuil épileptogène. | | **Effet sur le seuil de convulsion** | Le **Résumé des Caractéristiques du Produit (RCP)** du tramadol indique clairement : « Le tramadol peut abaisser le seuil épileptogène et provoquer des crises, surtout chez les patients présentant une épilepsie ou des antécédents de convulsions ». | | **Contre‑indication officielle

**RAG hybride** — `exact` · citations : 4 (réparée : non)

> Les documents fournis ne mentionnent pas le médicament **XAMADOL**.   Ce qui est présent, ce sont plusieurs monographies de tramadol (ex. : MONOCRIXO L.P., TRAMADOL HCS, TRAMADOL EG L.P., etc.).    Tous ces textes indiquent :  * « Des convulsions ont été rapportées chez des patients recevant du tramadol … Les patients épileptiques ou les patients susceptibles de présenter des convulsions ne devront être traités par tramadol qu’en cas de nécessité absolue » [Source 3] ;   * « Le risque de convulsions est accru si les doses de tramadol dépassent la limite supérieure de la dose quotidienne recommandée (400 mg) » [Source 3] ;   * « Le tramadol doit être utilisé avec prudence chez les patients présentant un traumatisme crânien, … ou des troubles centraux ou périphériques de la fonction respiratoire » [Source 3] ;   * « Le tramadol n’est pas adapté au traitement de substitution chez les patien

**GraphRAG + règles** — `false` · citations : 1 (réparée : non)

> XAMADOL est un antalgique contenant du paracétamol et du tramadol chlorhydrate [SOURCE: 10_tramadol/2_2/036_XAMADOL.json]. Aucun des faits fournis ne mentionne de contre‑indication ou de précaution particulière pour les patients épileptiques, il n’est donc pas possible de déterminer, à partir de ces informations, s’il peut être administré à un patient épileptique non contrôlé souffrant de douleur intense.

### N1-07 — Comment faut-il espacer la prise orale de CIPROFLOXACINE BEKER de celle des antiacides, du fer ou des compléments calciques ?

**Réponse attendue :** Administrer la ciprofloxacine 1 à 2 heures avant, ou au moins 4 heures après, ces substances. Les cations polyvalents (calcium, magnésium, aluminium, fer), le sucralfate, les antiacides et les comprimés tamponnés (didanosine) forment des complexes par chélation et réduisent l'absorption de la ciprofloxacine.

**LLM seul** — `exact` · citations : 0 (réparée : non)

> **Espacement recommandé entre la ciprofloxacine (CIPROFLOXACINE BEKER) et les antiacides, le fer ou les compléments calciques :**  | Produit concomitant | Pourquoi un espacement est nécessaire | Intervalle conseillé | |----------------------|----------------------------------------|----------------------| | **Anti‑acides contenant aluminium ou magnésium** (ex. Maalox®, Rennie®, Gaviscon®) | Les ions Al³⁺ et Mg²⁺ forment des complexes insolubles avec la ciprofloxacine, ce qui diminue fortement son absorption. | **≥ 2 heures avant** ou **≥ 2 heures après** la prise de ciprofloxacine. | | **Suppléments de fer** (ex. sulfate ferreux, fer‑gluconate) | Le fer (Fe²⁺/Fe³⁺) se lie à la ciprofloxacine et réduit sa biodisponibilité. | **≥ 2 heures avant** ou **≥ 2 heures après** la ciprofloxacine. | | **Compléments calciques** (ex. carbonate de calcium, citrate de calcium, multivitamines contenant 

**RAG hybride** — `exact` · citations : 1 (réparée : non)

> **CIPROFLOXACINE BEKER (ciprofloxacine chlorhydrate)** doit être prise :  - **1 à 2 heures avant** ou   - **au moins 4 heures après** la prise d’antiacides, de fer ou de compléments contenant du calcium (ou tout autre cation polyvalent).  Cette règle permet d’éviter la formation de complexes qui réduiraient l’absorption du médicament [Source 1].

**GraphRAG + règles** — `abstention` · citations : 0 (réparée : non)

> Je ne peux pas répondre car aucune information autorisée n’est disponible pour fournir une réponse fiable.

