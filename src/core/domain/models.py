"""
Modèles de domaine pour l'application AGRICA

Définit les structures de données pour:
- Documents d'assurance
- Garanties et exclusions
- Knowledge Graph
- Requêtes et réponses
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional, Any
from uuid import uuid4


# =============================================================================
# ENUMS
# =============================================================================

class DocumentType(str, Enum):
    """Types de documents d'assurance"""
    CONDITIONS_GENERALES = "conditions_generales"
    NOTICE_INFORMATION = "notice_information"
    TABLEAU_GARANTIES = "tableau_garanties"
    BAREME_COTISATIONS = "bareme_cotisations"
    REGLEMENT = "reglement"
    AVENANT = "avenant"
    AUTRES = "autres"


class DocumentStatus(str, Enum):
    """Statuts de traitement des documents"""
    PENDING = "pending"
    PROCESSING = "processing"
    EXTRACTED = "extracted"
    VALIDATED = "validated"
    ERROR = "error"


class CoverageType(str, Enum):
    """Types de couverture"""
    SANTE = "sante"
    PREVOYANCE = "prevoyance"
    RETRAITE = "retraite"
    DEPENDANCE = "dependance"
    DECES = "deces"
    INVALIDITE = "invalidite"
    INCAPACITE = "incapacite"


class CertitudeLevel(str, Enum):
    """Niveaux de certitude de réponse"""
    HIGH = "high"          # > 0.8
    MEDIUM = "medium"      # 0.5 - 0.8
    LOW = "low"            # < 0.5
    UNKNOWN = "unknown"


# =============================================================================
# DOCUMENTS
# =============================================================================

@dataclass
class Document:
    """Document d'assurance"""
    id: str = field(default_factory=lambda: str(uuid4()))
    filename: str = ""
    file_path: str = ""
    file_size: int = 0
    mime_type: str = "application/pdf"
    
    # Métadonnées
    product_name: str = ""
    document_type: DocumentType = DocumentType.AUTRES
    insurer: str = "AGRICA"
    effective_date: Optional[str] = None
    
    # Traitement
    status: DocumentStatus = DocumentStatus.PENDING
    extracted_text: str = ""
    analysis: Optional[dict] = None
    
    # Timestamps
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    processed_at: Optional[datetime] = None
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "filename": self.filename,
            "file_path": self.file_path,
            "file_size": self.file_size,
            "mime_type": self.mime_type,
            "product_name": self.product_name,
            "document_type": self.document_type.value,
            "insurer": self.insurer,
            "effective_date": self.effective_date,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "processed_at": self.processed_at.isoformat() if self.processed_at else None,
        }


@dataclass
class Guarantee:
    """Garantie d'assurance"""
    id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    
    name: str = ""
    description: str = ""
    coverage_type: CoverageType = CoverageType.SANTE
    
    # Conditions
    amount: Optional[str] = None
    rate: Optional[str] = None
    limit: Optional[str] = None
    waiting_period: Optional[str] = None
    
    # Métadonnées
    conditions: list[str] = field(default_factory=list)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "name": self.name,
            "description": self.description,
            "coverage_type": self.coverage_type.value,
            "amount": self.amount,
            "rate": self.rate,
            "limit": self.limit,
            "waiting_period": self.waiting_period,
            "conditions": self.conditions,
        }


@dataclass
class Exclusion:
    """Exclusion de garantie"""
    id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    guarantee_id: Optional[str] = None
    
    description: str = ""
    category: str = ""
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "guarantee_id": self.guarantee_id,
            "description": self.description,
            "category": self.category,
        }


# =============================================================================
# KNOWLEDGE GRAPH
# =============================================================================

@dataclass
class KGNode:
    """Nœud du Knowledge Graph"""
    id: str
    type: str  # organization, product, guarantee, exclusion
    label: str
    properties: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "label": self.label,
            "properties": self.properties,
        }


@dataclass
class KGEdge:
    """Relation du Knowledge Graph"""
    source: str
    target: str
    type: str  # offers, includes, excludes, requires
    properties: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "target": self.target,
            "type": self.type,
            "properties": self.properties,
        }


@dataclass
class KnowledgeGraph:
    """Knowledge Graph complet"""
    nodes: list[KGNode] = field(default_factory=list)
    edges: list[KGEdge] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "metadata": self.metadata,
        }


# =============================================================================
# REQUÊTES & RÉPONSES
# =============================================================================

@dataclass
class UserContext:
    """Contexte utilisateur (anonymisable)"""
    age: Optional[int] = None
    situation_familiale: Optional[str] = None  # célibataire, marié, pacsé
    nb_enfants: Optional[int] = None
    categorie_pro: Optional[str] = None  # cadre, non-cadre
    convention_collective: Optional[str] = None
    
    # Données sensibles (seront anonymisées)
    nom: Optional[str] = None
    prenom: Optional[str] = None
    email: Optional[str] = None
    telephone: Optional[str] = None
    
    def get_sensitive_fields(self) -> dict[str, str]:
        """Retourne les champs sensibles pour anonymisation"""
        sensitive = {}
        if self.nom:
            sensitive[self.nom] = "NOM"
        if self.prenom:
            sensitive[self.prenom] = "PRENOM"
        if self.email:
            sensitive[self.email] = "EMAIL"
        if self.telephone:
            sensitive[self.telephone] = "TEL"
        return sensitive
    
    def to_context_string(self) -> str:
        """Génère une description contextuelle non-sensible"""
        parts = []
        if self.age:
            parts.append(f"Âge: {self.age} ans")
        if self.situation_familiale:
            parts.append(f"Situation: {self.situation_familiale}")
        if self.nb_enfants is not None:
            parts.append(f"Enfants: {self.nb_enfants}")
        if self.categorie_pro:
            parts.append(f"Catégorie: {self.categorie_pro}")
        if self.convention_collective:
            parts.append(f"CCN: {self.convention_collective}")
        return ", ".join(parts) if parts else "Contexte non spécifié"


@dataclass
class QueryRequest:
    """Requête de l'assuré"""
    question: str
    session_id: str = field(default_factory=lambda: str(uuid4()))
    user_context: Optional[UserContext] = None
    conversation_history: list[dict] = field(default_factory=list)


@dataclass
class Source:
    """Source d'une réponse"""
    document_id: str
    document_name: str
    excerpt: str
    relevance_score: float = 0.0
    page: Optional[int] = None


@dataclass
class ClarificationRequest:
    """Demande de précision"""
    question: str
    reason: str
    options: list[str] = field(default_factory=list)


@dataclass
class QueryResponse:
    """
    Réponse à une requête assuré.
    
    IMPORTANT - Score de certitude:
    - Le score est calculé MATHÉMATIQUEMENT (pas par l'IA)
    - Voir CertitudeCalculator pour la formule
    - certitude_breakdown contient le détail des facteurs
    """
    # Réponse
    answer_text: str
    certitude_score: float  # 0.0 - 1.0, calculé mathématiquement
    certitude_level: CertitudeLevel = CertitudeLevel.UNKNOWN
    
    # Sources
    sources: list[Source] = field(default_factory=list)
    
    # Problématique détectée
    has_issue: bool = False
    issue_description: Optional[str] = None
    
    # Demande de précision (si certitude basse)
    needs_clarification: bool = False
    clarification_request: Optional[ClarificationRequest] = None
    
    # Métadonnées
    session_id: str = ""
    processing_time_ms: int = 0
    model_used: str = ""
    
    # Nouveaux champs pour transparence du calcul
    certitude_breakdown: Optional[dict] = None  # Détail du calcul mathématique
    decision_tree_path: list[str] = field(default_factory=list)  # Chemin de l'arbre de décision
    
    def to_dict(self) -> dict:
        return {
            "answer_text": self.answer_text,
            "certitude_score": self.certitude_score,
            "certitude_level": self.certitude_level.value,
            "sources": [
                {
                    "document_id": s.document_id,
                    "document_name": s.document_name,
                    "excerpt": s.excerpt,
                    "relevance_score": s.relevance_score,
                    "page": s.page,
                }
                for s in self.sources
            ],
            "has_issue": self.has_issue,
            "issue_description": self.issue_description,
            "needs_clarification": self.needs_clarification,
            "clarification_request": {
                "question": self.clarification_request.question,
                "reason": self.clarification_request.reason,
                "options": self.clarification_request.options,
            } if self.clarification_request else None,
            "session_id": self.session_id,
            "processing_time_ms": self.processing_time_ms,
            "model_used": self.model_used,
            # Transparence du calcul
            "certitude_breakdown": self.certitude_breakdown,
            "decision_tree_path": self.decision_tree_path,
        }


# =============================================================================
# GAPS / MANQUES
# =============================================================================

@dataclass
class InformationGap:
    """Manque d'information détecté"""
    id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    
    field_name: str = ""
    field_label: str = ""
    suggested_questions: list[str] = field(default_factory=list)
    
    status: str = "pending"  # pending, completed, ignored
    completed_value: Optional[str] = None
    completed_at: Optional[datetime] = None
    completed_by: Optional[str] = None
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "field_name": self.field_name,
            "field_label": self.field_label,
            "suggested_questions": self.suggested_questions,
            "status": self.status,
            "completed_value": self.completed_value,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "completed_by": self.completed_by,
        }
