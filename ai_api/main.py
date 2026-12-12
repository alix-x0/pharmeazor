from pathlib import Path
import logging
from threading import Lock
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from openai import OpenAI, OpenAIError
from pydantic import AliasChoices, BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parent
ROOT_DIR = API_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", API_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Pharmeazor AI API"
    GROQ_API_KEY: Optional[str] = None
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_COLLECTION: str = "pharmaceutical_drugs"
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USERNAME: str = "neo4j"
    NEO4J_PASSWORD: str = ""
    NEO4J_DATABASE: str = "neo4j"


settings = Settings()
app = FastAPI(
    title=settings.APP_NAME,
    description="Intelligent Pharmaceutical Assistant: BGE-M3 Hybrid RAG & Knowledge Graph Engine",
    version="2.0.0",
)
logger = logging.getLogger(__name__)
_graph_storage: Any = None
_graph_storage_lock = Lock()
_rag_pipeline: Any = None
_rag_pipeline_lock = Lock()


def get_rag_pipeline() -> Any:
    """Lazily initialize and cache the AugmentedRAG pipeline."""
    global _rag_pipeline
    if _rag_pipeline is None:
        with _rag_pipeline_lock:
            if _rag_pipeline is None:
                from ai_api.Augmentation.rag_pipeline import AugmentedRAG

                bm25_dir = API_DIR / "Retrieval" / "Keyword_Search" / "index"
                bm25_arg = bm25_dir if (bm25_dir / "chunks.jsonl").is_file() else None
                qdrant_url = f"http://{settings.QDRANT_HOST}:{settings.QDRANT_PORT}"

                try:
                    import httpx
                    httpx.get(f"{qdrant_url}/collections", timeout=1.5)
                    qdrant_reachable = True
                except Exception:
                    qdrant_reachable = False

                _rag_pipeline = AugmentedRAG.from_corpus(
                    bm25_index_dir=bm25_arg,
                    qdrant_url=qdrant_url if qdrant_reachable else None,
                    collection_name=settings.QDRANT_COLLECTION,
                    enable_keyword=True,
                    enable_semantic=qdrant_reachable,
                    default_mode="hybrid" if qdrant_reachable else "keyword",
                )
    return _rag_pipeline


def get_graph_storage() -> Any:
    """Create the Neo4j storage client on first use, not during API startup."""
    global _graph_storage
    if _graph_storage is None:
        with _graph_storage_lock:
            if _graph_storage is None:
                from ai_api.Retrieval.knowledge_graph.graph_storage import (
                    GraphStorage,
                    Neo4jConfig,
                )

                _graph_storage = GraphStorage(
                    Neo4jConfig(
                        uri=settings.NEO4J_URI,
                        username=settings.NEO4J_USERNAME,
                        password=settings.NEO4J_PASSWORD,
                        database=settings.NEO4J_DATABASE,
                    )
                )
    return _graph_storage


@app.on_event("shutdown")
def close_graph_storage() -> None:
    """Release the Neo4j driver pool and shared Qdrant clients on shutdown."""
    if _graph_storage is not None:
        _graph_storage.close()
    from ai_api.Retrieval.vector_search.vector_store import close_all_clients

    close_all_clients()

QUESTION_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Pharmeazor AI</title>
  <style>
    :root{color-scheme:light;font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#19352e;background:#f3f6f4}
    *{box-sizing:border-box}body{margin:0;padding:7vh 18px}.shell{max-width:760px;margin:auto}
    .card{background:white;border:1px solid #dce6e1;border-radius:18px;padding:clamp(22px,5vw,40px);box-shadow:0 12px 35px #153b2b0c}
    h1{margin:0 0 8px;font-size:clamp(28px,5vw,40px);letter-spacing:-.03em}.intro{color:#5c7068;margin:0 0 28px}
    label{display:block;font-weight:650;margin-bottom:8px}textarea{display:block;width:100%;min-height:125px;resize:vertical;padding:14px;border:1px solid #b9c9c2;border-radius:10px;font:inherit;color:inherit}
    textarea:focus{outline:3px solid #176b5525;border-color:#176b55}.actions{display:flex;align-items:center;gap:14px;margin-top:14px}
    button{border:0;border-radius:9px;padding:11px 20px;background:#176b55;color:white;font:inherit;font-weight:650;cursor:pointer}
    button:disabled{opacity:.55;cursor:wait}.hint{font-size:13px;color:#657a72}.status{margin:18px 0 0;color:#9a3d2e}
    .answer{margin-top:24px;border-top:1px solid #e2eae6;padding-top:22px}.answer[hidden]{display:none}
    .answer h2{font-size:18px;margin:0 0 5px}.asked,.model{font-size:13px;color:#657a72;margin:0 0 12px}
    .answer-text{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;color:#243e35}
  </style>
</head>
<body><main class="shell"><section class="card">
  <h1>Pharmeazor AI</h1>
  <p class="intro">Ask a question and see the model's response. Supports standard LLM queries and hybrid pharmaceutical RAG search.</p>
  <form id="ask-form">
    <label for="question">Your question</label>
    <textarea id="question" name="question" required maxlength="4000" placeholder="Type your question here"></textarea>
    <div class="actions"><button id="submit" type="submit">Ask</button><span class="hint">Powered by Groq &amp; BGE-M3 RAG</span></div>
  </form>
  <p id="status" class="status" role="status" aria-live="polite"></p>
  <section id="answer-card" class="answer" aria-live="polite" hidden>
    <h2>Answer</h2><p id="asked" class="asked"></p><p id="model" class="model"></p>
    <p id="answer-text" class="answer-text"></p>
  </section>
</section></main>
<script>
  const form=document.getElementById('ask-form');
  const questionField=document.getElementById('question');
  const submitButton=document.getElementById('submit');
  const status=document.getElementById('status');
  const answerCard=document.getElementById('answer-card');
  form.addEventListener('submit',async(event)=>{
    event.preventDefault();
    const question=questionField.value.trim();
    if(!question)return;
    submitButton.disabled=true;
    status.textContent='Thinking…';
    answerCard.hidden=true;
    try{
      const response=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question})});
      const payload=await response.json().catch(()=>({}));
      if(!response.ok)throw new Error(payload.detail||`Request failed (${response.status})`);
      document.getElementById('asked').textContent=`Question: ${payload.question}`;
      document.getElementById('model').textContent=`Model: ${payload.model}`;
      document.getElementById('answer-text').textContent=payload.answer;
      answerCard.hidden=false;
      status.textContent='';
    }catch(error){status.textContent=error.message||'Could not get a response.';}
    finally{submitButton.disabled=false;}
  });
</script></body></html>"""


# =====================================================================
# Request / Response Models
# =====================================================================

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question", mode="before")
    @classmethod
    def strip_question(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class RAGSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000, description="Clinical query or medication search")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of results to retrieve")
    mode: Literal["hybrid", "semantic", "bm25"] = Field(
        default="hybrid",
        description="Retrieval mode: 'hybrid' (BGE-M3 Dense + BM25 via RRF), 'semantic' (BGE-M3 Dense), or 'bm25' (lexical)",
    )
    dense_weight: float = Field(default=1.0, ge=0.0, le=2.0, description="RRF weight for BGE-M3 dense retrieval")
    bm25_weight: float = Field(
        default=1.0,
        ge=0.0,
        le=2.0,
        validation_alias=AliasChoices("bm25_weight", "sparse_weight"),
        description="RRF weight for BM25 lexical retrieval",
    )
    rrf_k: int = Field(default=60, ge=1, le=1000, description="RRF smoothing constant k")
    dci_filter: Optional[str] = Field(default=None, description="Filter by active ingredient (DCI)")
    section_category: Optional[str] = Field(default=None, description="Filter by clinical section")
    source_filter: Optional[str] = Field(default=None, description="Filter by source (anpp, bdpm, dailymed, pharmnet)")
    brand_filter: Optional[str] = Field(default=None, description="Filter by commercial brand name")


class RAGAskRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=4000,
        validation_alias=AliasChoices("question", "query"),
        description="Clinical question for RAG + automatic Neo4j KG fallback",
    )
    top_k: int = Field(default=5, ge=1, le=50)
    mode: Literal["hybrid", "semantic", "bm25", "keyword"] = Field(default="hybrid")
    dci_filter: Optional[str] = None
    section_category: Optional[str] = None
    source_filter: Optional[str] = None
    brand_filter: Optional[str] = None
    use_kg_fallback: bool = Field(
        default=True,
        description="Automatically fall back to live Neo4j KG reasoning if RAG abstains or retrieves nothing",
    )

    @field_validator("question", mode="before")
    @classmethod
    def strip_rag_question(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


# =====================================================================
# Core Endpoints
# =====================================================================

@app.get("/", response_class=HTMLResponse)
def root() -> HTMLResponse:
    return HTMLResponse(QUESTION_PAGE)


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "groq_model": settings.GROQ_MODEL,
        "groq_key_configured": bool(settings.GROQ_API_KEY),
        "architecture": {
            "rag_available": True,
            "hybrid_strategy": "BGE-M3 Dense + BM25 (RRF)",
            "retrieval_modes": ["hybrid", "semantic", "bm25"],
            "knowledge_graph_ontology_available": True,
        },
    }


def generate_answer(question: str) -> dict[str, str]:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be empty.")
    if not settings.GROQ_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured. Set it in ai_api/.env.",
        )

    try:
        with OpenAI(
            api_key=settings.GROQ_API_KEY,
            base_url=settings.GROQ_BASE_URL,
            timeout=30.0,
        ) as client:
            response = client.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a helpful general-purpose assistant. Answer clearly and concisely "
                            "in the user's language. You do not have access to Pharmeazor's collected medicine data "
                            "or external sources; never claim that you searched or cited them. For medical "
                            "questions, give general educational information, not diagnosis or personalized treatment."
                        ),
                    },
                    {"role": "user", "content": question},
                ],
            )
    except OpenAIError as exc:
        logger.warning("Groq chat completion failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="The Groq request failed. Check the API key, model, and provider availability.",
        ) from exc

    answer = response.choices[0].message.content if response.choices else None
    if not answer:
        raise HTTPException(status_code=502, detail="Groq returned an empty answer.")

    return {"question": question, "answer": answer, "model": settings.GROQ_MODEL}


@app.post("/ask")
async def ask(body: AskRequest) -> Dict[str, Any]:
    """Answer a pharmaceutical question using live Neo4j Knowledge Graph reasoning."""
    from ai_api.Augmentation.ask_orchestrator import ask_question

    try:
        kg_result = await ask_question(body.question)
    except Exception as exc:
        logger.warning("Live KG /ask failed (%s), falling back to baseline", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail=f"Knowledge Graph reasoning unavailable: {exc}",
        ) from exc

    return {
        "question": body.question,
        "model": settings.GROQ_MODEL,
        **kg_result,
    }


@app.post("/ask/baseline")
def ask_baseline(body: AskRequest) -> dict[str, str]:
    """LLM-only baseline without corpus or KG retrieval."""
    return generate_answer(body.question)


@app.get("/ask", response_class=HTMLResponse)
def ask_page() -> HTMLResponse:
    return HTMLResponse(QUESTION_PAGE)


# =====================================================================
# RAG Endpoints
# =====================================================================

@app.post("/rag/search")
def rag_search(request: RAGSearchRequest) -> Dict[str, Any]:
    """
    Performs retrieval across pharmaceutical chunks using BGE-M3 Dense (semantic),
    BM25 (lexical), or RRF hybrid fusion.
    """
    try:
        from ai_api.Retrieval.vector_search.retriever import search_drugs
        from ai_api.provenance import annotate_document_version
        results = search_drugs(
            query=request.query,
            limit=request.top_k,
            dci=request.dci_filter,
            category=request.section_category,
            source=request.source_filter,
            brand=request.brand_filter,
            mode=request.mode,
            dense_weight=request.dense_weight,
            bm25_weight=request.bm25_weight,
            rrf_k=request.rrf_k,
        )
        for result in results:
            if not isinstance(result.metadata, dict):
                result.metadata = {}
            annotate_document_version(result.content or "", result.metadata)
        return {
            "query": request.query,
            "mode": request.mode,
            "total_retrieved": len(results),
            "results": [r.to_dict() for r in results],
        }
    except Exception as exc:
        logger.error(f"RAG search failed: {exc}")
        raise HTTPException(status_code=500, detail=f"RAG search error: {str(exc)}")


@app.post("/rag/ask")
async def rag_ask(request: RAGAskRequest) -> Dict[str, Any]:
    """
    Answer a clinical question via AugmentedRAG (BM25 / Dense / Hybrid RRF),
    automatically falling back to live Neo4j KG reasoning if RAG abstains or
    retrieves no supporting passages.
    """
    rag_payload: Optional[Dict[str, Any]] = None
    rag_error: Optional[str] = None

    try:
        rag = get_rag_pipeline()
        requested_mode = request.mode
        available = rag.available_modes()
        if requested_mode == "bm25":
            requested_mode = "keyword"
        if requested_mode not in available and available:
            requested_mode = rag.default_mode if rag.default_mode in available else available[0]
        rag_answer = rag.answer(
            request.question,
            mode=requested_mode,
            limit=request.top_k,
            filter_dci=request.dci_filter,
            filter_category=request.section_category,
            filter_source=request.source_filter,
            filter_brand=request.brand_filter,
        )
        rag_payload = rag_answer.to_dict()
        from ai_api.Augmentation.rules import (
            audit_numeric_citations,
            is_conversational_greeting,
        )

        rag_payload["citation_audit"] = audit_numeric_citations(
            rag_answer.answer,
            len(rag_answer.hits),
        )
        is_greeting = is_conversational_greeting(request.question)
        needs_fallback = (
            not is_greeting
            and (rag_answer.abstained or len(rag_answer.hits) == 0)
        )
    except Exception as exc:
        logger.warning("RAG ask failed (%s); checking KG fallback", exc)
        rag_error = str(exc)
        needs_fallback = True

    if needs_fallback and request.use_kg_fallback:
        from ai_api.Augmentation.ask_orchestrator import ask_question

        try:
            kg_result = await ask_question(request.question)
            return {
                "question": request.question,
                "mode": request.mode,
                "fallback_used": True,
                "fallback_source": "neo4j_kg",
                "rag_error": rag_error,
                "rag_abstained": rag_payload["abstained"] if rag_payload else True,
                "model": settings.GROQ_MODEL,
                **kg_result,
            }
        except Exception as kg_exc:
            if rag_payload is not None:
                return {
                    **rag_payload,
                    "fallback_used": False,
                    "fallback_error": str(kg_exc),
                    "chains": [],
                }
            raise HTTPException(
                status_code=503,
                detail=f"Both RAG ({rag_error}) and Neo4j KG ({kg_exc}) failed.",
            ) from kg_exc

    if rag_payload is None:
        raise HTTPException(status_code=500, detail=f"RAG ask error: {rag_error}")

    return {
        **rag_payload,
        "fallback_used": False,
        "chains": [],
    }


# =====================================================================
# Knowledge Graph Endpoints
# =====================================================================

@app.get("/kg/ontology")
def get_ontology() -> Dict[str, Any]:
    """
    Returns the defined pharmaceutical ontology entity types and relation types.
    """
    try:
        from ai_api.Retrieval.knowledge_graph.ontology import EntityType, RelationType
        return {
            "entity_types": [e.value for e in EntityType],
            "relation_types": [r.value for r in RelationType],
        }
    except Exception as exc:
        logger.error(f"Failed to load ontology: {exc}")
        raise HTTPException(status_code=500, detail=f"Ontology error: {str(exc)}")


def _connected_graph_storage() -> Any:
    """Return the configured storage client or a clear service-unavailable error."""
    try:
        storage = get_graph_storage()
        storage.verify_connectivity()
        return storage
    except Exception as exc:
        logger.warning("Neo4j is unavailable (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail=(
                "Neo4j is unavailable. Start the Neo4j service, configure NEO4J_URI, "
                "NEO4J_USERNAME, and NEO4J_PASSWORD in ai_api/.env, and install ai_api/requirements.txt."
            ),
        ) from exc


@app.get("/kg/health")
def graph_health() -> Dict[str, str]:
    """Check that the configured Neo4j database is reachable and authenticated."""
    _connected_graph_storage()
    return {"status": "ok", "database": settings.NEO4J_DATABASE}


@app.get("/kg/stats")
def graph_statistics() -> Dict[str, Any]:
    """Return node and relationship counts from Neo4j."""
    storage = _connected_graph_storage()
    try:
        return storage.get_graph_statistics()
    except Exception as exc:
        logger.exception("Failed to query Neo4j graph statistics")
        raise HTTPException(status_code=503, detail="Could not read graph statistics from Neo4j.") from exc


@app.get("/kg/entities/{entity_id}/neighbors")
def graph_entity_neighbors(
    entity_id: str,
    relation_type: Optional[List[str]] = Query(default=None),
    direction: str = Query(default="both"),
) -> Dict[str, Any]:
    """Return directly connected entities, relations, and provenance."""
    from ai_api.Retrieval.knowledge_graph.ontology import RelationType

    if direction not in {"in", "out", "both"}:
        raise HTTPException(status_code=422, detail="direction must be 'in', 'out', or 'both'.")
    try:
        selected_types = [RelationType(value) for value in relation_type] if relation_type else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Unknown relation type: {exc}") from exc

    storage = _connected_graph_storage()
    try:
        neighbors = storage.get_neighbors(
            entity_id,
            relation_types=selected_types,
            direction=direction,
        )
    except Exception as exc:
        logger.exception("Failed to query Neo4j neighbors")
        raise HTTPException(status_code=503, detail="Could not read graph neighbors from Neo4j.") from exc
    return {"entity_id": entity_id, "direction": direction, "neighbors": neighbors}


@app.get("/kg/entities/{entity_id}")
def graph_entity(entity_id: str) -> Dict[str, Any]:
    """Fetch one entity node by its canonical graph ID."""
    storage = _connected_graph_storage()
    try:
        entity = storage.get_entity_by_id(entity_id)
    except Exception as exc:
        logger.exception("Failed to query Neo4j entity")
        raise HTTPException(status_code=503, detail="Could not read the entity from Neo4j.") from exc
    if entity is None:
        raise HTTPException(status_code=404, detail=f"Graph entity '{entity_id}' was not found.")
    return entity.to_dict()


class InteractionAnalyzeRequest(BaseModel):
    drugs: List[str] = Field(min_length=2)
    user_role: str = "patient"


@app.post("/api/v1/interactions/analyze")
def analyze_drug_interactions(body: InteractionAnalyzeRequest) -> Dict[str, Any]:
    """Analyze pairwise drug-drug interactions strictly grounded in the Neo4j Knowledge Graph."""
    import json
    from itertools import combinations
    from ai_api.Augmentation.ask_orchestrator import (
        _extract_keywords,
        _fetch_subgraph,
        _open_driver,
        _resolve_entities,
    )
    from ai_api.Augmentation.inference_rules import apply_rules, collect_versions

    clean_drugs = [d.strip() for d in body.drugs if d and d.strip()]
    if len(clean_drugs) < 2:
        raise HTTPException(status_code=400, detail="At least two medications are required.")

    if not settings.GROQ_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured. Set it in ai_api/.env.",
        )

    level_colors = {
        "DANGER": "#ef4444",
        "CAUTION": "#f59e0b",
        "SAFE": "#10b981",
        "UNKNOWN": "#64748b",
    }

    driver = _open_driver()
    explained_pairs: List[Dict[str, Any]] = []
    try:
        for drug_a, drug_b in combinations(clean_drugs, 2):
            kw_a = _extract_keywords(drug_a) or [drug_a.lower()]
            kw_b = _extract_keywords(drug_b) or [drug_b.lower()]
            entities_a = _resolve_entities(driver, kw_a)
            entities_b = _resolve_entities(driver, kw_b)

            # Deduplicate resolved entities
            seen_ids: set[str] = set()
            pair_entities: List[Dict[str, Any]] = []
            for ent in entities_a + entities_b:
                eid = str(ent.get("id") or ent.get("name") or "")
                if eid and eid not in seen_ids:
                    seen_ids.add(eid)
                    pair_entities.append(ent)

            names_a = {str(e.get("name", "")).casefold() for e in entities_a} | {drug_a.casefold()}
            names_b = {str(e.get("name", "")).casefold() for e in entities_b} | {drug_b.casefold()}

            kept_facts: List[Dict[str, Any]] = []
            if pair_entities:
                rows, _ = _fetch_subgraph(driver, [e["id"] for e in pair_entities])
                rule_res = apply_rules(rows, pair_entities)
                all_kept = rule_res.get("kept", [])

                # Prefer direct interaction/contraindication/precaution facts linking A and B
                interaction_rels = {"INTERACTS_WITH", "CONTRAINDICATED_FOR", "REQUIRES_PRECAUTION_FOR"}
                cross_facts = [
                    f for f in all_kept
                    if (
                        (str(f.get("subject", "")).casefold() in names_a and str(f.get("object", "")).casefold() in names_b)
                        or (str(f.get("subject", "")).casefold() in names_b and str(f.get("object", "")).casefold() in names_a)
                    )
                ]
                rel_facts = [
                    f for f in all_kept
                    if f.get("relation") in interaction_rels
                ]
                kept_facts = cross_facts or rel_facts

            if not kept_facts:
                explained_pairs.append({
                    "drug_a": drug_a,
                    "drug_b": drug_b,
                    "level": "UNKNOWN",
                    "color": level_colors["UNKNOWN"],
                    "grounded_in_kg": False,
                    "sources": [],
                    "versions": [],
                    "darija_risk_label": "غير متوفر في قاعدة المعرفة",
                    "darija_explanation": (
                        f"ما لقيناش دليل مسجل في قاعدة المعرفة (Neo4j KG) على تفاعل بين {drug_a} و {drug_b}. "
                        "يُرجى استشارة الصيدلي أو الطبيب."
                    ),
                    "french_explanation": (
                        f"Aucune interaction documentée entre {drug_a} et {drug_b} n'a été trouvée "
                        "dans le graphe de connaissances (Neo4j KG). Veuillez consulter un pharmacien ou un médecin."
                    ),
                    "medical_explanation": (
                        f"No documented interaction between {drug_a} and {drug_b} was found in the "
                        "Neo4j Knowledge Graph. Please consult a pharmacist or physician."
                    ),
                })
                continue

            evidence_lines = []
            sources_list: List[Dict[str, Any]] = []
            seen_docs: set[str] = set()
            for idx, fact in enumerate(kept_facts[:20], start=1):
                src_doc = fact.get("source_doc") or "Unknown"
                evidence_lines.append(
                    f"[{idx}] {fact.get('subject')} -[{fact.get('relation')}]-> {fact.get('object')} "
                    f"| severity={fact.get('severity') or 'N/A'} "
                    f"| source={src_doc} | authority={fact.get('source_authority') or 'N/A'} "
                    f"| details={fact.get('description') or ''}"
                )
                if src_doc not in seen_docs:
                    seen_docs.add(src_doc)
                    sources_list.append({
                        "source_doc": src_doc,
                        "source_authority": fact.get("source_authority"),
                        "collection_date": fact.get("collection_date"),
                        "version_id": fact.get("version_id"),
                        "relation": fact.get("relation"),
                        "severity": fact.get("severity"),
                    })

            kg_context = "\n".join(evidence_lines)
            versions = collect_versions(kept_facts)

            prompt = (
                f"Evaluate the interaction between '{drug_a}' and '{drug_b}' strictly using ONLY "
                f"the Knowledge Graph facts below. Do NOT invent facts outside these passages.\n"
                f"User role: {body.user_role}.\n\n"
                f"KNOWLEDGE GRAPH EVIDENCE:\n{kg_context}\n\n"
                "Return ONLY valid JSON with these exact keys:\n"
                '{"level": "DANGER"|"CAUTION"|"SAFE", '
                '"darija_risk_label": "short Arabic/Darija risk label", '
                '"darija_explanation": "clear explanation in Algerian Darija (Arabic script) grounded in the evidence", '
                '"french_explanation": "clear explanation in French grounded in the evidence", '
                '"medical_explanation": "clear clinical explanation in English grounded in the evidence"}'
            )

            try:
                with OpenAI(
                    api_key=settings.GROQ_API_KEY,
                    base_url=settings.GROQ_BASE_URL,
                    timeout=30.0,
                ) as client:
                    resp = client.chat.completions.create(
                        model=settings.GROQ_MODEL,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You are a clinical pharmacology assistant. Output ONLY valid JSON grounded "
                                    "strictly in the provided Knowledge Graph evidence. Classify major/contraindicated "
                                    "interactions as DANGER, moderate/precaution as CAUTION, and safe/no interaction as SAFE."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.1,
                    )
                raw_content = (resp.choices[0].message.content or "").strip()
                if raw_content.startswith("```"):
                    raw_content = raw_content.strip("`").lstrip("json").strip()
                parsed = json.loads(raw_content)
            except Exception as exc:
                logger.warning("Interaction analysis failed for %s + %s: %s", drug_a, drug_b, exc)
                raise HTTPException(
                    status_code=502,
                    detail=f"Interaction analysis failed for {drug_a} and {drug_b}: {exc}",
                ) from exc

            level = str(parsed.get("level", "CAUTION")).upper()
            if level not in level_colors:
                level = "CAUTION"

            explained_pairs.append({
                "drug_a": drug_a,
                "drug_b": drug_b,
                "level": level,
                "color": level_colors[level],
                "grounded_in_kg": True,
                "sources": sources_list,
                "versions": versions,
                "darija_risk_label": parsed.get("darija_risk_label", ""),
                "darija_explanation": parsed.get("darija_explanation", ""),
                "french_explanation": parsed.get("french_explanation", ""),
                "medical_explanation": parsed.get("medical_explanation", ""),
            })
    finally:
        driver.close()

    return {"explained_pairs": explained_pairs}


from ai_api.Augmentation.ask_orchestrator import router as kg_reasoning_router

app.include_router(kg_reasoning_router)
