"""
Modèles RBAC (Role-Based Access Control)

Architecture:
- Organization: Groupe partageant la même base documentaire
- User: Utilisateur avec un rôle (assuré ou assureur)
- Session: Session de conversation avec logs
- SessionLog: Entrées de log pour analyse et feedback

Rôles:
- ASSURE: Peut poser des questions, voir ses conversations
- ASSUREUR: Peut voir toutes les conversations de son org, analyser, améliorer
- ADMIN: Gestion complète de l'organisation
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4


# =============================================================================
# ENUMS
# =============================================================================

class UserRole(str, Enum):
    """Rôles utilisateur"""
    ASSURE = "assure"           # Client assuré - peut poser des questions
    ASSUREUR = "assureur"       # Agent assureur - peut voir/analyser les sessions
    ADMIN = "admin"             # Admin organisation - gestion complète
    SUPER_ADMIN = "super_admin" # Admin plateforme - toutes les organisations


class SessionStatus(str, Enum):
    """Statut de session de conversation"""
    ACTIVE = "active"                 # Session en cours
    COMPLETED = "completed"           # Session terminée normalement
    NEEDS_REVIEW = "needs_review"     # Nécessite une review assureur
    ESCALATED = "escalated"           # Escaladé à un humain
    FEEDBACK_RECEIVED = "feedback_received"  # Feedback reçu


class LogLevel(str, Enum):
    """Niveau de log"""
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class FeedbackType(str, Enum):
    """Type de feedback"""
    HELPFUL = "helpful"           # Réponse utile
    NOT_HELPFUL = "not_helpful"   # Réponse pas utile
    INCORRECT = "incorrect"       # Réponse incorrecte
    INCOMPLETE = "incomplete"     # Réponse incomplète
    ESCALATE = "escalate"         # Demande d'escalade humain


# =============================================================================
# ORGANIZATION
# =============================================================================

@dataclass
class Organization:
    """
    Organisation partageant une base documentaire.
    
    Une organisation représente une entité (entreprise, branche, etc.)
    qui a accès à un ensemble de documents spécifiques.
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Identification
    name: str = ""                    # Nom de l'organisation
    slug: str = ""                    # Identifiant URL-safe
    description: str = ""             # Description
    
    # Configuration
    logo_url: Optional[str] = None
    primary_color: str = "#1E3A5F"    # Couleur thème
    
    # Accès aux données
    allowed_document_ids: list[str] = field(default_factory=list)  # Documents accessibles
    allowed_products: list[str] = field(default_factory=list)       # Produits accessibles
    conventions_collectives: list[str] = field(default_factory=list)  # CCN associées
    
    # Paramètres
    max_users: int = 100
    features_enabled: list[str] = field(default_factory=lambda: ["query", "history"])
    
    # Métadonnées
    is_active: bool = True
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "logo_url": self.logo_url,
            "primary_color": self.primary_color,
            "allowed_document_ids": self.allowed_document_ids,
            "allowed_products": self.allowed_products,
            "conventions_collectives": self.conventions_collectives,
            "max_users": self.max_users,
            "features_enabled": self.features_enabled,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


# =============================================================================
# USER
# =============================================================================

@dataclass
class User:
    """
    Utilisateur de la plateforme.
    
    Peut être:
    - ASSURE: Un assuré qui pose des questions
    - ASSUREUR: Un agent qui analyse et répond
    - ADMIN: Un administrateur de l'organisation
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Identification
    email: str = ""
    hashed_password: str = ""         # Mot de passe hashé (bcrypt)
    
    # Profil
    first_name: str = ""
    last_name: str = ""
    display_name: str = ""            # Nom affiché
    avatar_url: Optional[str] = None
    
    # Organisation & Rôle
    organization_id: str = ""
    role: UserRole = UserRole.ASSURE
    
    # Pour les assurés: contexte permanent
    user_context_id: Optional[str] = None  # Lien vers UserContextReferentiel
    
    # Pour les assureurs: département/spécialité
    department: Optional[str] = None
    specialties: list[str] = field(default_factory=list)  # Ex: ["santé", "prévoyance"]
    
    # Métadonnées
    is_active: bool = True
    is_verified: bool = False
    last_login: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    
    # Préférences
    preferences: dict = field(default_factory=dict)
    
    def to_dict(self, include_sensitive: bool = False) -> dict:
        data = {
            "id": self.id,
            "email": self.email if include_sensitive else self.email.split("@")[0] + "@***",
            "first_name": self.first_name,
            "last_name": self.last_name,
            "display_name": self.display_name or f"{self.first_name} {self.last_name}",
            "avatar_url": self.avatar_url,
            "organization_id": self.organization_id,
            "role": self.role.value,
            "is_active": self.is_active,
            "is_verified": self.is_verified,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "created_at": self.created_at.isoformat(),
        }
        if self.role == UserRole.ASSUREUR:
            data["department"] = self.department
            data["specialties"] = self.specialties
        return data
    
    def has_permission(self, permission: str) -> bool:
        """Vérifie si l'utilisateur a une permission"""
        permissions = {
            UserRole.ASSURE: ["query", "view_own_history", "give_feedback"],
            UserRole.ASSUREUR: ["query", "view_own_history", "view_org_sessions", 
                               "respond_escalation", "view_analytics", "export_data"],
            UserRole.ADMIN: ["query", "view_own_history", "view_org_sessions",
                           "respond_escalation", "view_analytics", "export_data",
                           "manage_users", "manage_org", "manage_documents"],
            UserRole.SUPER_ADMIN: ["*"],  # Toutes les permissions
        }
        user_perms = permissions.get(self.role, [])
        return "*" in user_perms or permission in user_perms


# =============================================================================
# SESSION
# =============================================================================

@dataclass
class ConversationSession:
    """
    Session de conversation entre un assuré et le système.
    
    Contient:
    - Historique des échanges
    - Métriques de la session
    - Statut pour suivi assureur
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Propriétaire
    user_id: str = ""
    organization_id: str = ""
    
    # Contexte
    topic: str = ""                    # Sujet principal détecté
    detected_intent: str = ""          # Intent principal
    user_context_snapshot: dict = field(default_factory=dict)  # Snapshot du contexte au début
    
    # Statut
    status: SessionStatus = SessionStatus.ACTIVE
    
    # Métriques
    total_messages: int = 0
    avg_certitude_score: float = 0.0
    min_certitude_score: float = 1.0
    escalation_requested: bool = False
    
    # Timing
    started_at: datetime = field(default_factory=datetime.utcnow)
    last_activity_at: datetime = field(default_factory=datetime.utcnow)
    ended_at: Optional[datetime] = None
    
    # Review assureur
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_notes: str = ""
    
    # Feedback
    user_feedback: Optional[FeedbackType] = None
    feedback_comment: str = ""
    feedback_at: Optional[datetime] = None
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "organization_id": self.organization_id,
            "topic": self.topic,
            "detected_intent": self.detected_intent,
            "status": self.status.value,
            "total_messages": self.total_messages,
            "avg_certitude_score": self.avg_certitude_score,
            "min_certitude_score": self.min_certitude_score,
            "escalation_requested": self.escalation_requested,
            "started_at": self.started_at.isoformat(),
            "last_activity_at": self.last_activity_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "reviewed_by": self.reviewed_by,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "user_feedback": self.user_feedback.value if self.user_feedback else None,
            "feedback_comment": self.feedback_comment,
        }


# =============================================================================
# SESSION LOG
# =============================================================================

@dataclass
class SessionLog:
    """
    Entrée de log pour une session.
    
    Permet:
    - Traçabilité complète des échanges
    - Analyse par les assureurs
    - Amélioration du modèle
    - Debug et audit
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Appartenance
    session_id: str = ""
    organization_id: str = ""
    
    # Contenu
    log_type: str = "message"  # message, system, error, feedback, escalation
    level: LogLevel = LogLevel.INFO
    
    # Message (pour type=message)
    role: str = ""  # user, assistant, system
    content: str = ""
    content_anonymized: str = ""  # Version anonymisée pour analyse
    
    # Métriques (pour type=message role=assistant)
    certitude_score: Optional[float] = None
    certitude_breakdown: dict = field(default_factory=dict)
    sources_used: list[dict] = field(default_factory=list)
    decision_tree_path: list[str] = field(default_factory=list)
    processing_time_ms: int = 0
    
    # Pour amélioration modèle
    was_helpful: Optional[bool] = None
    correction_suggested: str = ""
    correct_answer: str = ""  # Si la réponse était incorrecte
    
    # Métadonnées
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: dict = field(default_factory=dict)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "organization_id": self.organization_id,
            "log_type": self.log_type,
            "level": self.level.value,
            "role": self.role,
            "content": self.content,
            "content_anonymized": self.content_anonymized,
            "certitude_score": self.certitude_score,
            "certitude_breakdown": self.certitude_breakdown,
            "sources_used": self.sources_used,
            "decision_tree_path": self.decision_tree_path,
            "processing_time_ms": self.processing_time_ms,
            "was_helpful": self.was_helpful,
            "correction_suggested": self.correction_suggested,
            "timestamp": self.timestamp.isoformat(),
            "metadata": self.metadata,
        }


# =============================================================================
# ESCALATION
# =============================================================================

@dataclass
class Escalation:
    """
    Escalation d'une session vers un assureur humain.
    
    Créée quand:
    - Certitude trop basse
    - Demande explicite de l'utilisateur
    - Problématique détectée
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Références
    session_id: str = ""
    organization_id: str = ""
    created_by_user_id: str = ""
    
    # Raison
    reason: str = ""
    auto_generated: bool = False  # True si généré automatiquement
    trigger_message_id: str = ""  # Log qui a déclenché l'escalation
    
    # Assignation
    assigned_to_user_id: Optional[str] = None
    assigned_at: Optional[datetime] = None
    
    # Résolution
    status: str = "pending"  # pending, in_progress, resolved, closed
    resolution_notes: str = ""
    resolved_at: Optional[datetime] = None
    resolved_by_user_id: Optional[str] = None
    
    # Métadonnées
    priority: int = 2  # 1=urgent, 2=normal, 3=low
    tags: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "organization_id": self.organization_id,
            "created_by_user_id": self.created_by_user_id,
            "reason": self.reason,
            "auto_generated": self.auto_generated,
            "assigned_to_user_id": self.assigned_to_user_id,
            "assigned_at": self.assigned_at.isoformat() if self.assigned_at else None,
            "status": self.status,
            "resolution_notes": self.resolution_notes,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "priority": self.priority,
            "tags": self.tags,
            "created_at": self.created_at.isoformat(),
        }


# =============================================================================
# FEEDBACK POUR AMÉLIORATION
# =============================================================================

@dataclass
class ModelFeedback:
    """
    Feedback structuré pour améliorer le modèle.
    
    Agrège les retours des assureurs pour identifier:
    - Questions récurrentes mal traitées
    - Gaps documentaires
    - Améliorations possibles
    """
    id: str = field(default_factory=lambda: str(uuid4()))
    
    # Source
    session_log_id: str = ""
    organization_id: str = ""
    submitted_by_user_id: str = ""
    
    # Question originale
    original_question: str = ""
    original_question_anonymized: str = ""
    
    # Réponse et évaluation
    ai_response: str = ""
    ai_certitude_score: float = 0.0
    
    # Feedback
    is_correct: bool = True
    correction: str = ""
    missing_info: list[str] = field(default_factory=list)
    suggested_sources: list[str] = field(default_factory=list)
    
    # Catégorisation
    category: str = ""  # garantie, cotisation, sinistre, etc.
    sub_category: str = ""
    tags: list[str] = field(default_factory=list)
    
    # Statut
    status: str = "pending"  # pending, reviewed, integrated, rejected
    reviewed_at: Optional[datetime] = None
    integrated_at: Optional[datetime] = None
    
    # Métadonnées
    created_at: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_log_id": self.session_log_id,
            "organization_id": self.organization_id,
            "original_question_anonymized": self.original_question_anonymized,
            "ai_certitude_score": self.ai_certitude_score,
            "is_correct": self.is_correct,
            "correction": self.correction,
            "missing_info": self.missing_info,
            "category": self.category,
            "sub_category": self.sub_category,
            "tags": self.tags,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
        }
