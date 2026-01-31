"""
Service de Session Logs

Gère:
- Enregistrement des échanges conversation
- Anonymisation des logs
- Analyse pour amélioration modèle
- Détection automatique d'escalation
- Agrégation pour feedback
"""

from datetime import datetime
from typing import Optional
from dataclasses import asdict

from src.core.domain.rbac_models import (
    SessionLog,
    LogLevel,
    ConversationSession,
    SessionStatus,
    Escalation,
    ModelFeedback,
    FeedbackType,
)
from src.core.security import anonymization_service


class SessionLogService:
    """
    Service de gestion des logs de session.
    
    Fonctionnalités:
    - Log chaque message (question/réponse)
    - Anonymise automatiquement le contenu
    - Détecte les sessions problématiques
    - Prépare les données pour review assureur
    """
    
    # Seuils pour détection automatique
    LOW_CERTITUDE_THRESHOLD = 0.4
    ESCALATION_KEYWORDS = [
        "parler à quelqu'un",
        "contacter",
        "humain",
        "conseiller",
        "pas satisfait",
        "ne comprends pas",
        "impossible",
        "urgente",
        "problème grave"
    ]
    
    def __init__(self):
        self._logs_buffer: list[SessionLog] = []
        self._sessions_to_review: set[str] = set()
    
    # =========================================================================
    # LOGGING
    # =========================================================================
    
    async def log_user_message(
        self,
        session: ConversationSession,
        content: str,
        db_client=None
    ) -> SessionLog:
        """
        Log un message utilisateur.
        
        Le contenu est anonymisé automatiquement.
        """
        # Anonymiser le contenu
        anon_result = anonymization_service.anonymize(
            content,
            session.id,
            {}  # Pas de mapping spécifique, utilise les patterns généraux
        )
        
        log = SessionLog(
            session_id=session.id,
            organization_id=session.organization_id,
            log_type="message",
            level=LogLevel.INFO,
            role="user",
            content=content,
            content_anonymized=anon_result.anonymized_text,
            timestamp=datetime.utcnow(),
            metadata={
                "pii_detected": len(anon_result.mapping) > 0,
                "pii_count": len(anon_result.mapping),
            }
        )
        
        # Détecter demande d'escalation
        if self._detect_escalation_request(content):
            log.metadata["escalation_requested"] = True
            self._sessions_to_review.add(session.id)
        
        # Sauvegarder
        if db_client:
            await db_client.create_session_log(log.to_dict())
        
        self._logs_buffer.append(log)
        
        return log
    
    async def log_assistant_response(
        self,
        session: ConversationSession,
        content: str,
        certitude_score: float,
        certitude_breakdown: dict,
        sources_used: list[dict],
        decision_tree_path: list[str],
        processing_time_ms: int,
        db_client=None
    ) -> SessionLog:
        """
        Log une réponse du système.
        """
        log = SessionLog(
            session_id=session.id,
            organization_id=session.organization_id,
            log_type="message",
            level=LogLevel.INFO,
            role="assistant",
            content=content,
            content_anonymized=content,  # Réponse déjà safe
            certitude_score=certitude_score,
            certitude_breakdown=certitude_breakdown,
            sources_used=sources_used,
            decision_tree_path=decision_tree_path,
            processing_time_ms=processing_time_ms,
            timestamp=datetime.utcnow(),
        )
        
        # Vérifier si certitude trop basse
        if certitude_score < self.LOW_CERTITUDE_THRESHOLD:
            log.level = LogLevel.WARNING
            log.metadata["low_certitude"] = True
            self._sessions_to_review.add(session.id)
        
        # Sauvegarder
        if db_client:
            await db_client.create_session_log(log.to_dict())
        
        self._logs_buffer.append(log)
        
        # Mettre à jour les métriques de session
        await self._update_session_metrics(session, certitude_score, db_client)
        
        return log
    
    async def log_system_event(
        self,
        session: ConversationSession,
        event_type: str,
        message: str,
        level: LogLevel = LogLevel.INFO,
        metadata: dict = None,
        db_client=None
    ) -> SessionLog:
        """
        Log un événement système.
        """
        log = SessionLog(
            session_id=session.id,
            organization_id=session.organization_id,
            log_type="system",
            level=level,
            role="system",
            content=message,
            content_anonymized=message,
            timestamp=datetime.utcnow(),
            metadata={
                "event_type": event_type,
                **(metadata or {})
            }
        )
        
        if db_client:
            await db_client.create_session_log(log.to_dict())
        
        return log
    
    async def log_error(
        self,
        session: ConversationSession,
        error_message: str,
        error_type: str = "unknown",
        stack_trace: str = None,
        db_client=None
    ) -> SessionLog:
        """
        Log une erreur.
        """
        log = SessionLog(
            session_id=session.id,
            organization_id=session.organization_id,
            log_type="error",
            level=LogLevel.ERROR,
            role="system",
            content=error_message,
            content_anonymized=error_message,
            timestamp=datetime.utcnow(),
            metadata={
                "error_type": error_type,
                "stack_trace": stack_trace,
            }
        )
        
        # Les erreurs déclenchent une review
        self._sessions_to_review.add(session.id)
        
        if db_client:
            await db_client.create_session_log(log.to_dict())
        
        return log
    
    # =========================================================================
    # FEEDBACK
    # =========================================================================
    
    async def log_user_feedback(
        self,
        session: ConversationSession,
        log_id: str,
        feedback_type: FeedbackType,
        comment: str = "",
        db_client=None
    ) -> SessionLog:
        """
        Log le feedback utilisateur sur une réponse.
        """
        log = SessionLog(
            session_id=session.id,
            organization_id=session.organization_id,
            log_type="feedback",
            level=LogLevel.INFO,
            role="user",
            content=comment,
            content_anonymized=anonymization_service.anonymize(comment, session.id, {}).anonymized_text,
            timestamp=datetime.utcnow(),
            metadata={
                "feedback_type": feedback_type.value,
                "target_log_id": log_id,
            }
        )
        
        # Feedback négatif = review nécessaire
        if feedback_type in [FeedbackType.NOT_HELPFUL, FeedbackType.INCORRECT, FeedbackType.ESCALATE]:
            self._sessions_to_review.add(session.id)
        
        if db_client:
            await db_client.create_session_log(log.to_dict())
            
            # Mettre à jour la session avec le feedback
            await db_client.update_session(session.id, {
                "user_feedback": feedback_type.value,
                "feedback_comment": log.content_anonymized,
                "feedback_at": datetime.utcnow().isoformat(),
            })
        
        return log
    
    # =========================================================================
    # ESCALATION
    # =========================================================================
    
    async def create_escalation(
        self,
        session: ConversationSession,
        reason: str,
        trigger_log: SessionLog,
        auto_generated: bool = True,
        priority: int = 2,
        db_client=None
    ) -> Escalation:
        """
        Crée une escalation pour review par un assureur.
        """
        escalation = Escalation(
            session_id=session.id,
            organization_id=session.organization_id,
            created_by_user_id=session.user_id,
            reason=reason,
            auto_generated=auto_generated,
            trigger_message_id=trigger_log.id,
            priority=priority,
            tags=self._extract_tags(session, trigger_log),
        )
        
        # Mettre à jour le statut de la session
        session.status = SessionStatus.ESCALATED
        session.escalation_requested = True
        
        if db_client:
            await db_client.create_escalation(escalation.to_dict())
            await db_client.update_session(session.id, {
                "status": SessionStatus.ESCALATED.value,
                "escalation_requested": True,
            })
        
        # Log l'événement
        await self.log_system_event(
            session,
            "escalation_created",
            f"Escalation créée: {reason}",
            LogLevel.WARNING,
            {"escalation_id": escalation.id, "auto_generated": auto_generated},
            db_client
        )
        
        return escalation
    
    async def check_and_escalate(
        self,
        session: ConversationSession,
        latest_log: SessionLog,
        db_client=None
    ) -> Optional[Escalation]:
        """
        Vérifie si une escalation automatique est nécessaire.
        
        Critères:
        - Certitude très basse (< 0.3)
        - Multiple réponses basse certitude
        - Mot-clé d'escalation détecté
        - Feedback négatif
        """
        escalation = None
        reason = None
        priority = 2
        
        # Certitude très basse
        if latest_log.certitude_score is not None and latest_log.certitude_score < 0.3:
            reason = f"Certitude très basse ({latest_log.certitude_score:.2f})"
            priority = 2
        
        # Demande explicite d'escalation
        if latest_log.metadata.get("escalation_requested"):
            reason = "Demande explicite de l'utilisateur"
            priority = 1
        
        # Session avec trop de problèmes
        if session.min_certitude_score < 0.3 and session.total_messages > 3:
            reason = f"Session problématique (min certitude: {session.min_certitude_score:.2f})"
            priority = 2
        
        if reason and session.id not in self._sessions_to_review:
            escalation = await self.create_escalation(
                session,
                reason,
                latest_log,
                auto_generated=True,
                priority=priority,
                db_client=db_client
            )
        
        return escalation
    
    # =========================================================================
    # MODEL FEEDBACK
    # =========================================================================
    
    async def create_model_feedback(
        self,
        session_log: SessionLog,
        submitted_by_user_id: str,
        is_correct: bool,
        correction: str = "",
        missing_info: list[str] = None,
        category: str = "",
        tags: list[str] = None,
        db_client=None
    ) -> ModelFeedback:
        """
        Crée un feedback structuré pour amélioration du modèle.
        À utiliser par les assureurs lors de la review.
        """
        # Récupérer le message original
        # (en production, récupérer depuis la base)
        
        feedback = ModelFeedback(
            session_log_id=session_log.id,
            organization_id=session_log.organization_id,
            submitted_by_user_id=submitted_by_user_id,
            original_question=session_log.content,
            original_question_anonymized=session_log.content_anonymized,
            ai_response=session_log.content if session_log.role == "assistant" else "",
            ai_certitude_score=session_log.certitude_score or 0.0,
            is_correct=is_correct,
            correction=correction,
            missing_info=missing_info or [],
            category=category,
            tags=tags or [],
            status="pending",
        )
        
        if db_client:
            await db_client.create_model_feedback(feedback.to_dict())
        
        return feedback
    
    # =========================================================================
    # ANALYTICS HELPERS
    # =========================================================================
    
    async def get_sessions_to_review(
        self,
        organization_id: str,
        db_client
    ) -> list[ConversationSession]:
        """
        Récupère les sessions nécessitant une review.
        """
        sessions = await db_client.get_sessions_by_status(
            organization_id,
            [SessionStatus.NEEDS_REVIEW.value, SessionStatus.ESCALATED.value]
        )
        return sessions
    
    async def get_session_logs(
        self,
        session_id: str,
        db_client,
        include_content: bool = False
    ) -> list[SessionLog]:
        """
        Récupère les logs d'une session.
        
        Si include_content=False, retourne uniquement les métadonnées
        (pour protection RGPD).
        """
        logs = await db_client.get_session_logs(session_id)
        
        if not include_content:
            for log in logs:
                log["content"] = "[REDACTED]"
        
        return logs
    
    async def get_feedback_stats(
        self,
        organization_id: str,
        db_client,
        days: int = 30
    ) -> dict:
        """
        Statistiques de feedback pour une organisation.
        """
        return await db_client.get_feedback_stats(organization_id, days)
    
    # =========================================================================
    # PRIVATE HELPERS
    # =========================================================================
    
    def _detect_escalation_request(self, content: str) -> bool:
        """Détecte si le message demande une escalation"""
        content_lower = content.lower()
        return any(kw in content_lower for kw in self.ESCALATION_KEYWORDS)
    
    async def _update_session_metrics(
        self,
        session: ConversationSession,
        certitude_score: float,
        db_client
    ):
        """Met à jour les métriques de session"""
        session.total_messages += 1
        
        # Mise à jour moyenne
        if session.avg_certitude_score == 0:
            session.avg_certitude_score = certitude_score
        else:
            # Moyenne mobile
            session.avg_certitude_score = (
                session.avg_certitude_score * (session.total_messages - 1) + certitude_score
            ) / session.total_messages
        
        # Min
        session.min_certitude_score = min(session.min_certitude_score, certitude_score)
        session.last_activity_at = datetime.utcnow()
        
        # Statut needs_review si certitude basse
        if session.min_certitude_score < self.LOW_CERTITUDE_THRESHOLD:
            session.status = SessionStatus.NEEDS_REVIEW
        
        if db_client:
            await db_client.update_session(session.id, {
                "total_messages": session.total_messages,
                "avg_certitude_score": session.avg_certitude_score,
                "min_certitude_score": session.min_certitude_score,
                "last_activity_at": session.last_activity_at.isoformat(),
                "status": session.status.value,
            })
    
    def _extract_tags(
        self,
        session: ConversationSession,
        log: SessionLog
    ) -> list[str]:
        """Extrait des tags pour catégorisation"""
        tags = []
        
        # Depuis l'arbre de décision
        if log.decision_tree_path:
            tags.extend(log.decision_tree_path[1:3])  # Skip 'root'
        
        # Depuis le topic de session
        if session.topic:
            tags.append(session.topic)
        
        return list(set(tags))


# =============================================================================
# SINGLETON
# =============================================================================

session_log_service = SessionLogService()
