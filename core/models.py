"""
Modèles de données pour le système d'intelligence des contrats d'assurance.

Ces modèles représentent:
- Les contrats et leurs clauses
- Les garanties et exclusions
- Les règles de décision
- Les événements/sinistres
- Les résultats de requêtes
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional
from uuid import uuid4


# =============================================================================
# ENUMS
# =============================================================================

class DocumentType(str, Enum):
    """Type de document source"""
    CONDITIONS_GENERALES = "conditions_generales"
    CONDITIONS_PARTICULIERES = "conditions_particulieres"
    NOTICE_INFORMATION = "notice_information"
    TABLEAU_GARANTIES = "tableau_garanties"
    BAREME_COTISATIONS = "bareme_cotisations"
    AVENANT = "avenant"
    OTHER = "other"


class ClauseType(str, Enum):
    """Type de clause extraite"""
    GUARANTEE = "guarantee"          # Garantie couverte
    EXCLUSION = "exclusion"          # Exclusion de garantie
    CONDITION = "condition"          # Condition d'application
    FRANCHISE = "franchise"          # Franchise applicable
    PLAFOND = "plafond"              # Plafond de remboursement
    DELAI_CARENCE = "delai_carence"  # Délai de carence
    DEFINITION = "definition"        # Définition de terme
    PROCEDURE = "procedure"          # Procédure à suivre
    OTHER = "other"


class ProcessingStatus(str, Enum):
    """Statut de traitement d'un document"""
    PENDING = "pending"
    OCR_DONE = "ocr_done"
    EXTRACTED = "extracted"
    VALIDATED = "validated"
    INDEXED = "indexed"
    ERROR = "error"


class CoverageDecision(str, Enum):
    """Décision de couverture"""
    COVERED = "covered"              # Couvert
    NOT_COVERED = "not_covered"      # Non couvert
    PARTIAL = "partial"              # Partiellement couvert
    CONDITIONAL = "conditional"      # Couvert sous conditions
    UNKNOWN = "unknown"              # Impossible à déterminer


class ConfidenceLevel(str, Enum):
    """Niveau de confiance d'une extraction/décision"""
    HIGH = "high"       # > 0.9
    MEDIUM = "medium"   # 0.7 - 0.9
    LOW = "low"         # < 0.7


# =============================================================================
# CORE MODELS - Documents & Extraction
# =============================================================================

@dataclass
class SourceDocument:
    """Document source (PDF, scan, etc.)"""
    doc_id: str = field(default_factory=lambda: str(uuid4()))
    filename: str = ""
    file_path: str = ""
    doc_type: DocumentType = DocumentType.OTHER
    product_name: str = ""           # Ex: "Santé+ CCN52"
    product_code: str = ""           # Ex: "Ref125"
    insurer: str = ""                # Ex: "AGRICA"
    effective_date: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    status: ProcessingStatus = ProcessingStatus.PENDING
    raw_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedClause:
    """Clause extraite d'un document"""
    clause_id: str = field(default_factory=lambda: str(uuid4()))
    doc_id: str = ""                 # Référence au document source
    clause_type: ClauseType = ClauseType.OTHER
    title: str = ""                  # Titre/label de la clause
    content: str = ""                # Contenu textuel original
    structured_data: dict[str, Any] = field(default_factory=dict)  # Données structurées extraites
    page_number: Optional[int] = None
    section_ref: str = ""            # Ex: "Article 3.2"
    confidence: float = 0.0
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    validated: bool = False
    validated_by: Optional[str] = None
    validated_at: Optional[datetime] = None
    extraction_model: str = ""       # Modèle LLM utilisé
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class Guarantee:
    """Garantie d'assurance"""
    guarantee_id: str = field(default_factory=lambda: str(uuid4()))
    doc_id: str = ""
    clause_id: str = ""              # Clause source
    name: str = ""                   # Ex: "Hospitalisation"
    category: str = ""               # Ex: "Frais de santé", "Prévoyance"
    description: str = ""
    coverage_amount: Optional[str] = None      # Ex: "100% BR", "300€/jour"
    coverage_type: str = ""          # Ex: "remboursement", "forfait", "indemnité"
    conditions: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    waiting_period_days: Optional[int] = None
    max_duration: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Exclusion:
    """Exclusion de garantie"""
    exclusion_id: str = field(default_factory=lambda: str(uuid4()))
    doc_id: str = ""
    clause_id: str = ""
    guarantee_id: Optional[str] = None  # Garantie concernée (si spécifique)
    description: str = ""
    category: str = ""               # Ex: "actes volontaires", "guerre"
    conditions: list[str] = field(default_factory=list)  # Conditions où l'exclusion s'applique
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PricingRule:
    """Règle tarifaire"""
    rule_id: str = field(default_factory=lambda: str(uuid4()))
    doc_id: str = ""
    product_code: str = ""
    offer_tier: str = ""             # Ex: "Socle", "Intermédiaire", "Supérieur"
    regime: Optional[str] = None     # Ex: "Alsace-Moselle"
    structure: Optional[str] = None  # Ex: "Famille", "Isolé"
    price_value: float = 0.0
    price_unit: str = ""             # Ex: "€/mois", "% PMSS", "% TA"
    effective_date: Optional[str] = None
    source_ref: str = ""             # Référence dans le document


# =============================================================================
# CORE MODELS - Knowledge Graph Nodes
# =============================================================================

@dataclass
class Contract:
    """Contrat d'assurance (nœud principal du graphe)"""
    contract_id: str = field(default_factory=lambda: str(uuid4()))
    product_name: str = ""
    product_code: str = ""
    insurer: str = ""
    contract_type: str = ""          # Ex: "santé", "prévoyance"
    tier: str = ""                   # Ex: "Socle", "Intermédiaire"
    effective_date: Optional[str] = None
    source_docs: list[str] = field(default_factory=list)  # IDs des documents source
    guarantees: list[str] = field(default_factory=list)   # IDs des garanties
    pricing_rules: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RiskCategory:
    """Catégorie de risque/sinistre"""
    category_id: str = field(default_factory=lambda: str(uuid4()))
    name: str = ""                   # Ex: "Hospitalisation", "Incendie"
    parent_category: Optional[str] = None
    synonyms: list[str] = field(default_factory=list)
    description: str = ""
    related_guarantees: list[str] = field(default_factory=list)


@dataclass
class SemanticConcept:
    """Concept sémantique pour le mapping langage naturel → termes techniques"""
    concept_id: str = field(default_factory=lambda: str(uuid4()))
    canonical_name: str = ""         # Terme technique officiel
    synonyms: list[str] = field(default_factory=list)
    related_concepts: list[str] = field(default_factory=list)
    category: str = ""
    examples: list[str] = field(default_factory=list)


# =============================================================================
# CORE MODELS - Rule Engine
# =============================================================================

@dataclass
class DecisionRule:
    """Règle de décision pour le moteur de règles"""
    rule_id: str = field(default_factory=lambda: str(uuid4()))
    name: str = ""
    description: str = ""
    contract_id: str = ""
    guarantee_id: Optional[str] = None
    priority: int = 0                # Plus haut = évalué en premier
    
    # Conditions (format JSON-like pour flexibilité)
    conditions: dict[str, Any] = field(default_factory=dict)
    # Ex: {"risk_type": "hospitalisation", "cause": {"$in": ["maladie", "accident"]}}
    
    # Résultat si conditions matchent
    outcome: CoverageDecision = CoverageDecision.UNKNOWN
    coverage_amount: Optional[str] = None  # Ex: "100% BR", "200€/an"
    coverage_details: dict[str, Any] = field(default_factory=dict)
    # Ex: {"amount": "100% BR", "franchise": "0€", "plafond": "unlimited"}
    
    source_clause_id: str = ""       # Clause source
    source_text: str = ""            # Texte original
    active: bool = True
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class Claim:
    """Représentation d'un sinistre/événement pour évaluation"""
    claim_id: str = field(default_factory=lambda: str(uuid4()))
    risk_type: str = ""              # Ex: "hospitalisation", "accident"
    cause: str = ""                  # Ex: "maladie", "accident domestique"
    description: str = ""            # Description libre
    context: dict[str, Any] = field(default_factory=dict)
    # Ex: {"location": "domicile", "date": "2024-01-15", "amount_claimed": 1500}
    
    # Profil du demandeur (anonymisé)
    requester_profile: dict[str, Any] = field(default_factory=dict)
    # Ex: {"regime": "hors_alsace_moselle", "structure": "famille"}


# =============================================================================
# CORE MODELS - Query & Response
# =============================================================================

@dataclass
class UserQuery:
    """Question utilisateur"""
    query_id: str = field(default_factory=lambda: str(uuid4()))
    raw_question: str = ""
    anonymized_question: str = ""
    detected_intent: str = ""        # Ex: "coverage_check", "explanation", "comparison"
    extracted_entities: dict[str, Any] = field(default_factory=dict)
    # Ex: {"risk_type": "incendie", "cause": "accident domestique"}
    
    mapped_concepts: list[str] = field(default_factory=list)  # IDs des concepts mappés
    contract_ids: list[str] = field(default_factory=list)     # Contrats concernés
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class CoverageResult:
    """Résultat d'évaluation de couverture"""
    result_id: str = field(default_factory=lambda: str(uuid4()))
    query_id: str = ""
    claim_id: str = ""
    contract_id: str = ""
    
    decision: CoverageDecision = CoverageDecision.UNKNOWN
    confidence: float = 0.0
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    
    # Détails de la couverture
    coverage_amount: Optional[str] = None
    franchise: Optional[str] = None
    plafond: Optional[str] = None
    conditions_applied: list[str] = field(default_factory=list)
    exclusions_applied: list[str] = field(default_factory=list)
    
    # Traçabilité
    matched_rules: list[str] = field(default_factory=list)  # IDs des règles matchées
    source_clauses: list[str] = field(default_factory=list) # IDs des clauses sources
    explanation_technical: str = ""  # Explication technique
    
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class UserResponse:
    """Réponse finale à l'utilisateur"""
    response_id: str = field(default_factory=lambda: str(uuid4()))
    query_id: str = ""
    result_id: str = ""
    
    # Réponse générée par LLM
    answer_text: str = ""            # Réponse en langage naturel
    summary: str = ""                # Résumé court
    
    # Éléments de transparence
    decision: CoverageDecision = CoverageDecision.UNKNOWN
    confidence_level: ConfidenceLevel = ConfidenceLevel.LOW
    source_references: list[dict[str, str]] = field(default_factory=list)
    # Ex: [{"clause": "Article 3.2", "doc": "CG Santé+ 2024", "excerpt": "..."}]
    
    # Flags
    needs_human_review: bool = False
    suggested_actions: list[str] = field(default_factory=list)
    
    created_at: datetime = field(default_factory=datetime.now)


# =============================================================================
# CORE MODELS - Feedback & Analytics
# =============================================================================

@dataclass
class UserFeedback:
    """Feedback utilisateur pour amélioration continue"""
    feedback_id: str = field(default_factory=lambda: str(uuid4()))
    response_id: str = ""
    rating: Optional[int] = None     # 1-5
    was_helpful: Optional[bool] = None
    was_accurate: Optional[bool] = None
    correction_text: Optional[str] = None
    category: str = ""               # Ex: "incomprehension", "erreur", "manque_info"
    created_at: datetime = field(default_factory=datetime.now)


@dataclass
class AnalyticsEvent:
    """Événement pour analytics"""
    event_id: str = field(default_factory=lambda: str(uuid4()))
    event_type: str = ""             # Ex: "query", "feedback", "validation"
    entity_type: str = ""            # Ex: "clause", "rule", "response"
    entity_id: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)


# =============================================================================
# VALIDATION MODELS
# =============================================================================

@dataclass
class ValidationTask:
    """Tâche de validation humaine"""
    task_id: str = field(default_factory=lambda: str(uuid4()))
    entity_type: str = ""            # Ex: "clause", "rule", "response"
    entity_id: str = ""
    status: Literal["pending", "in_progress", "completed", "rejected"] = "pending"
    priority: int = 0
    assigned_to: Optional[str] = None
    original_data: dict[str, Any] = field(default_factory=dict)
    validated_data: Optional[dict[str, Any]] = None
    comments: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
