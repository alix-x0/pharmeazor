"""
Pharmeazor Graph Search Subsystem Package
=========================================
Clinical knowledge graph for enriching retrieved pharmaceutical context with:

- Structured ontology (entities, relations, interaction severity)
- Entity and relationship extraction
- Provenance and grounding validation
- GraphRAG factual context injection
"""

from ai_api.Retrieval.graph_search.entity_extractor import (
    EntityExtractor,
    make_entity_id,
    normalize_string,
)
from ai_api.Retrieval.graph_search.entity_normalizer import (
    EntityNormalizer,
    default_normalizer,
)
from ai_api.Retrieval.graph_search.ontology import (
    EntityType,
    InteractionSeverity,
    KGEntity,
    KGRelation,
    RelationType,
    SourceAuthority,
)
from ai_api.Retrieval.graph_search.provenance import (
    ProvenanceRecord,
    validate_relation_grounding,
    verify_text_in_document,
)
from ai_api.Retrieval.graph_search.relationship_extractor import (
    ExtractionResult,
    RelationshipExtractor,
    default_extractor,
    extract_relationships_from_corpus,
    extract_relationships_from_document,
)

__all__ = [
    "EntityType",
    "InteractionSeverity",
    "RelationType",
    "SourceAuthority",
    "KGEntity",
    "KGRelation",
    "EntityExtractor",
    "EntityNormalizer",
    "default_normalizer",
    "ProvenanceRecord",
    "validate_relation_grounding",
    "verify_text_in_document",
    "RelationshipExtractor",
    "ExtractionResult",
    "default_extractor",
    "extract_relationships_from_document",
    "extract_relationships_from_corpus",
    "make_entity_id",
    "normalize_string",
]
