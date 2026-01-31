"""
Query Service - Service de questions/réponses pour les utilisateurs.

Ce module orchestre le flux complet de question utilisateur:
1. Réception de la question
2. Anonymisation des données personnelles
3. Mapping sémantique (langage naturel -> termes techniques)
4. Interrogation du Rule Engine
5. Génération d'explication via LLM
6. Construction de la réponse finale
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from .knowledge_graph import ContractKnowledgeGraph
from .llm_extractor import BaseLLMProvider, MockLLMProvider
from .models import (
    AnalyticsEvent,
    Claim,
    ConfidenceLevel,
    CoverageDecision,
    UserFeedback,
    UserQuery,
    UserResponse,
)
from .rule_engine import EvaluationResult, InsuranceRuleEngine

logger = logging.getLogger(__name__)


# =============================================================================
# ANONYMIZER
# =============================================================================

class TextAnonymizer:
    """
    Anonymise les données personnelles dans le texte.
    
    Détecte et masque:
    - Noms propres
    - Emails
    - Numéros de téléphone
    - Adresses
    - Numéros de sécurité sociale
    - Dates de naissance
    """
    
    # Patterns de détection
    PATTERNS = {
        "email": (
            r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
            "[EMAIL]"
        ),
        "phone": (
            r'\b(?:(?:\+|00)33|0)\s*[1-9](?:[\s.-]*\d{2}){4}\b',
            "[TELEPHONE]"
        ),
        "ssn": (
            r'\b[12]\s*\d{2}\s*\d{2}\s*\d{2}\s*\d{3}\s*\d{3}\s*\d{2}\b',
            "[NIR]"
        ),
        "date_birth": (
            r'\b(?:né(?:e)?\s+(?:le\s+)?)?(?:0?[1-9]|[12][0-9]|3[01])[/.-](?:0?[1-9]|1[012])[/.-](?:19|20)\d{2}\b',
            "[DATE_NAISSANCE]"
        ),
        "postal_code": (
            r'\b(?:(?:0[1-9]|[1-8][0-9]|9[0-5]|97[1-6])\d{3})\b',
            "[CODE_POSTAL]"
        ),
        "iban": (
            r'\b[A-Z]{2}\d{2}(?:\s?\d{4}){4,7}\b',
            "[IBAN]"
        ),
    }
    
    # Mots indicateurs de noms propres
    NAME_INDICATORS = [
        r'\bje m\'appelle\s+([A-Z][a-zéèêëàâäùûüôöîï]+(?:\s+[A-Z][a-zéèêëàâäùûüôöîï]+)*)',
        r'\bmon nom est\s+([A-Z][a-zéèêëàâäùûüôöîï]+(?:\s+[A-Z][a-zéèêëàâäùûüôöîï]+)*)',
        r'\bMr?\.?\s+([A-Z][a-zéèêëàâäùûüôöîï]+)',
        r'\bMme\.?\s+([A-Z][a-zéèêëàâäùûüôöîï]+)',
    ]
    
    def anonymize(self, text: str) -> tuple[str, dict[str, list[str]]]:
        """
        Anonymise un texte.
        
        Args:
            text: Texte à anonymiser
            
        Returns:
            Tuple (texte_anonymisé, dict des entités détectées par catégorie)
        """
        result = text
        detected: dict[str, list[str]] = {}
        
        # Appliquer les patterns
        for category, (pattern, replacement) in self.PATTERNS.items():
            matches = re.findall(pattern, result, re.IGNORECASE)
            if matches:
                detected[category] = matches
                result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
        
        # Détecter et anonymiser les noms
        for pattern in self.NAME_INDICATORS:
            matches = re.findall(pattern, result)
            if matches:
                detected.setdefault("names", []).extend(matches)
                for name in matches:
                    result = result.replace(name, "[NOM]")
        
        return result, detected


# =============================================================================
# INTENT DETECTOR
# =============================================================================

@dataclass
class DetectedIntent:
    """Intention détectée dans la question utilisateur"""
    intent_type: str  # "coverage_check", "explanation", "comparison", "procedure", "general"
    confidence: float
    entities: dict[str, Any]
    keywords: list[str]


class IntentDetector:
    """
    Détecte l'intention et extrait les entités d'une question utilisateur.
    """
    
    # Patterns d'intention
    INTENT_PATTERNS = {
        "coverage_check": [
            r"suis[- ]?je couvert",
            r"est[- ]?ce couvert",
            r"est[- ]?ce rembours",
            r"couverture",
            r"pris en charge",
            r"rembours",
            r"si .+ arrive",
            r"en cas de",
            r"couvert pour",
            r"couvre",
            r"sont.*rembours",
            r"mes .+ sont.*rembours",
        ],
        "explanation": [
            r"pourquoi",
            r"comment ça marche",
            r"expliquer",
            r"comprendre",
            r"c'est quoi",
            r"qu'est[- ]ce que",
        ],
        "comparison": [
            r"différence entre",
            r"comparer",
            r"versus",
            r"mieux",
            r"meilleur",
        ],
        "procedure": [
            r"comment faire",
            r"procédure",
            r"démarche",
            r"étapes",
            r"documents? nécessaires?",
            r"déclarer",
        ],
        "pricing": [
            r"combien",
            r"prix",
            r"tarif",
            r"coût",
            r"cotisation",
        ],
    }
    
    # Patterns d'entités - plus complet
    ENTITY_PATTERNS = {
        "risk_type": [
            (r"(hospitalisation|hôpital|clinique|opération|chirurgie)", "hospitalisation"),
            (r"(dentaire|dentiste|dent)", "dentaire"),
            (r"(optique|lunettes|verres|lentilles|opticien)", "optique"),
            (r"(consultation|médecin|docteur|généraliste|spécialiste)", "consultation"),
            (r"(pharmacie|médicaments?|ordonnance)", "pharmacie"),
            (r"(maternité|grossesse|accouchement|enceinte)", "maternité"),
            (r"(incendie|feu)", "incendie"),
            (r"(vol|cambriolage)", "vol"),
            (r"(accident|blessure)", "accident"),
            (r"(décès|mort)", "décès"),
            (r"(invalidité|invalide|handicap)", "invalidité"),
            (r"(arrêt (?:de )?travail|incapacité)", "incapacité"),
            (r"(esthétique|plastique|cosmétique)", "esthétique"),
            (r"(ostéopath|osteo)", "ostéopathie"),
            (r"(acupuncture|acupuncteur)", "acupuncture"),
            (r"(chiropract|chiro)", "chiropractie"),
            (r"(kiné|kinésithérap)", "kinésithérapie"),
            (r"(psycholog|psy(?!chiatr))", "psychologie"),
            (r"(psychiatr)", "psychiatrie"),
            (r"(audioprothès|appareil auditif|prothèse auditive)", "audioprothèse"),
            (r"(prothès)", "prothèse"),
        ],
        "cause": [
            (r"(maladie|malade)", "maladie"),
            (r"(accident)", "accident"),
            (r"(domestique|maison|domicile)", "domestique"),
            (r"(travail|professionnel)", "professionnel"),
            (r"(sport|sportif)", "sport"),
        ],
    }
    
    def detect(self, question: str) -> DetectedIntent:
        """Détecte l'intention et les entités d'une question"""
        
        question_lower = question.lower()
        
        # Détecter l'intention
        intent_type = "general"
        max_matches = 0
        
        for itype, patterns in self.INTENT_PATTERNS.items():
            matches = sum(1 for p in patterns if re.search(p, question_lower))
            if matches > max_matches:
                max_matches = matches
                intent_type = itype
        
        # Si des entités de risque sont détectées, on considère que c'est une vérification de couverture
        confidence = min(0.95, 0.5 + max_matches * 0.15)
        
        # Extraire les entités
        entities: dict[str, Any] = {}
        keywords: list[str] = []
        
        for entity_type, patterns in self.ENTITY_PATTERNS.items():
            for pattern, value in patterns:
                if re.search(pattern, question_lower):
                    entities[entity_type] = value
                    keywords.append(value)
                    break
        
        # Si on a détecté un type de risque mais pas d'intention claire, 
        # considérer que c'est une vérification de couverture
        if entities.get("risk_type") and intent_type == "general":
            intent_type = "coverage_check"
            confidence = max(confidence, 0.7)
        
        return DetectedIntent(
            intent_type=intent_type,
            confidence=confidence,
            entities=entities,
            keywords=keywords,
        )


# =============================================================================
# QUERY SERVICE
# =============================================================================

@dataclass
class QueryContext:
    """Contexte d'une requête utilisateur"""
    query_id: str = field(default_factory=lambda: str(uuid4()))
    user_id: Optional[str] = None
    contract_ids: list[str] = field(default_factory=list)
    session_id: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class QueryService:
    """
    Service principal de questions/réponses.
    
    Exemple d'utilisation:
    
    ```python
    service = QueryService(
        knowledge_graph=kg,
        rule_engine=engine,
        llm_provider=llm,
    )
    
    response = service.ask(
        question="Si mon chat renverse une bougie et provoque un incendie, suis-je couvert ?",
        contract_ids=["contrat_habitation_123"],
    )
    
    print(response.answer_text)
    ```
    """
    
    def __init__(
        self,
        knowledge_graph: ContractKnowledgeGraph,
        rule_engine: InsuranceRuleEngine,
        llm_provider: Optional[BaseLLMProvider] = None,
    ):
        self.kg = knowledge_graph
        self.engine = rule_engine
        self.llm = llm_provider or MockLLMProvider()
        self.anonymizer = TextAnonymizer()
        self.intent_detector = IntentDetector()
        
        # Historique pour analytics
        self._query_history: list[UserQuery] = []
        self._response_history: list[UserResponse] = []
        self._feedback_history: list[UserFeedback] = []
    
    def ask(
        self,
        question: str,
        contract_ids: Optional[list[str]] = None,
        context: Optional[QueryContext] = None,
    ) -> UserResponse:
        """
        Traite une question utilisateur et retourne une réponse.
        
        Args:
            question: La question en langage naturel
            contract_ids: IDs des contrats concernés (optionnel)
            context: Contexte additionnel (optionnel)
            
        Returns:
            UserResponse avec la réponse et les métadonnées
        """
        logger.info(f"Processing question: {question[:100]}...")
        
        context = context or QueryContext()
        if contract_ids:
            context.contract_ids = contract_ids
        
        # Étape 1: Anonymisation
        anonymized_question, detected_pii = self.anonymizer.anonymize(question)
        logger.debug(f"Anonymized: {anonymized_question}")
        
        # Étape 2: Détection d'intention et extraction d'entités
        intent = self.intent_detector.detect(anonymized_question)
        logger.debug(f"Detected intent: {intent.intent_type}, entities: {intent.entities}")
        
        # Étape 3: Enrichissement sémantique via LLM (optionnel)
        semantic_mapping = {}
        if isinstance(self.llm, BaseLLMProvider) and not isinstance(self.llm, MockLLMProvider):
            try:
                semantic_mapping = self.llm.map_semantic(anonymized_question)
                # Fusionner avec les entités détectées
                for key in ["risk_type", "cause"]:
                    if key in semantic_mapping and key not in intent.entities:
                        intent.entities[key] = semantic_mapping[key]
            except Exception as e:
                logger.warning(f"Semantic mapping failed: {e}")
        
        # Créer l'objet UserQuery
        user_query = UserQuery(
            query_id=context.query_id,
            raw_question=question,
            anonymized_question=anonymized_question,
            detected_intent=intent.intent_type,
            extracted_entities=intent.entities,
            mapped_concepts=intent.keywords,
            contract_ids=context.contract_ids,
        )
        self._query_history.append(user_query)
        
        # Étape 4: Évaluation selon le type d'intention
        if intent.intent_type == "coverage_check":
            response = self._handle_coverage_check(user_query, intent, context)
        elif intent.intent_type == "explanation":
            response = self._handle_explanation(user_query, intent, context)
        elif intent.intent_type == "procedure":
            response = self._handle_procedure(user_query, intent, context)
        else:
            response = self._handle_general(user_query, intent, context)
        
        self._response_history.append(response)
        
        return response
    
    def _handle_coverage_check(
        self,
        query: UserQuery,
        intent: DetectedIntent,
        context: QueryContext,
    ) -> UserResponse:
        """Traite une question de vérification de couverture"""
        
        # Construire un Claim à partir des entités
        claim = Claim(
            risk_type=intent.entities.get("risk_type", ""),
            cause=intent.entities.get("cause", ""),
            description=query.anonymized_question,
            context=intent.entities,
        )
        
        # Évaluer pour chaque contrat concerné
        results: list[EvaluationResult] = []
        
        if context.contract_ids:
            for contract_id in context.contract_ids:
                result = self.engine.evaluate_claim(claim, contract_id)
                results.append(result)
        else:
            # Évaluer sur tous les contrats
            result = self.engine.evaluate_claim(claim)
            results.append(result)
        
        # Prendre le meilleur résultat (le plus favorable si plusieurs contrats)
        best_result = max(results, key=lambda r: r.confidence) if results else None
        
        if not best_result:
            return self._create_unknown_response(query)
        
        # Générer l'explication via LLM
        answer_text = self._generate_answer(query, best_result)
        
        return UserResponse(
            query_id=query.query_id,
            result_id=str(uuid4()),
            answer_text=answer_text,
            summary=self._create_summary(best_result),
            decision=best_result.decision,
            confidence_level=best_result.confidence_level,
            source_references=self._build_source_references(best_result),
            needs_human_review=best_result.confidence_level == ConfidenceLevel.LOW,
            suggested_actions=self._suggest_actions(best_result),
        )
    
    def _handle_explanation(
        self,
        query: UserQuery,
        intent: DetectedIntent,
        context: QueryContext,
    ) -> UserResponse:
        """Traite une demande d'explication"""
        
        # Chercher les garanties pertinentes
        risk_type = intent.entities.get("risk_type", "")
        covering_contracts = self.kg.find_covering_contracts(risk_type) if risk_type else []
        
        if covering_contracts:
            explanation_parts = []
            for contract, guarantee in covering_contracts[:3]:
                explanation_parts.append(
                    f"- {contract.product_name} ({contract.tier}): "
                    f"garantie '{guarantee.name}' - {guarantee.coverage_amount or 'voir conditions'}"
                )
            
            answer = f"Voici les informations sur la couverture '{risk_type}':\n\n"
            answer += "\n".join(explanation_parts)
            answer += "\n\nPour plus de détails, consultez les conditions générales de votre contrat."
        else:
            answer = (
                f"Je n'ai pas trouvé d'information spécifique sur '{risk_type}' "
                "dans les contrats disponibles. Je vous recommande de contacter "
                "votre conseiller pour plus de détails."
            )
        
        return UserResponse(
            query_id=query.query_id,
            result_id=str(uuid4()),
            answer_text=answer,
            summary=f"Explication sur {risk_type}" if risk_type else "Explication générale",
            decision=CoverageDecision.UNKNOWN,
            confidence_level=ConfidenceLevel.MEDIUM,
            needs_human_review=False,
        )
    
    def _handle_procedure(
        self,
        query: UserQuery,
        intent: DetectedIntent,
        context: QueryContext,
    ) -> UserResponse:
        """Traite une demande de procédure"""
        
        # Réponse générique pour les procédures
        answer = """Pour déclarer un sinistre ou effectuer une demande de remboursement, voici les étapes générales:

1. **Rassemblez les documents nécessaires**:
   - Factures originales ou devis
   - Ordonnances (pour les soins médicaux)
   - Rapport de police (en cas de vol/accident)

2. **Déclarez le sinistre**:
   - Via votre espace client en ligne
   - Par téléphone au service client
   - Par courrier recommandé

3. **Délais à respecter**:
   - Généralement 5 jours ouvrés pour la déclaration
   - 2 ans maximum pour demander un remboursement

Pour les détails spécifiques à votre contrat, consultez vos conditions générales ou contactez votre conseiller."""

        return UserResponse(
            query_id=query.query_id,
            result_id=str(uuid4()),
            answer_text=answer,
            summary="Procédure de déclaration/remboursement",
            decision=CoverageDecision.UNKNOWN,
            confidence_level=ConfidenceLevel.HIGH,
            needs_human_review=False,
            suggested_actions=[
                "Consultez votre espace client",
                "Contactez le service client",
            ],
        )
    
    def _handle_general(
        self,
        query: UserQuery,
        intent: DetectedIntent,
        context: QueryContext,
    ) -> UserResponse:
        """Traite une question générale"""
        
        # Utiliser le LLM pour une réponse plus naturelle
        answer = (
            "Je comprends votre question. Pour vous fournir une réponse précise, "
            "j'aurais besoin de plus de détails. Pouvez-vous préciser:\n\n"
            "- Le type de sinistre ou de soin concerné\n"
            "- Votre situation (salarié, TNS, retraité)\n"
            "- Le nom de votre contrat si vous le connaissez\n\n"
            "Vous pouvez aussi me poser des questions comme:\n"
            "- 'Suis-je couvert pour une hospitalisation ?'\n"
            "- 'Comment me faire rembourser mes lunettes ?'\n"
            "- 'Quelle est ma franchise en cas d'accident ?'"
        )
        
        return UserResponse(
            query_id=query.query_id,
            result_id=str(uuid4()),
            answer_text=answer,
            summary="Question générale - précisions nécessaires",
            decision=CoverageDecision.UNKNOWN,
            confidence_level=ConfidenceLevel.LOW,
            needs_human_review=True,
        )
    
    def _generate_answer(
        self,
        query: UserQuery,
        result: EvaluationResult,
    ) -> str:
        """Génère une réponse en langage naturel via LLM ou fallback amélioré"""
        
        # Utiliser la méthode generate_explanation du LLM si disponible
        try:
            llm_response = self.llm.generate_explanation(
                decision=result.decision,
                coverage_amount=result.coverage_amount or "",
                franchise=result.franchise or "",
                conditions=result.conditions_applied,
                source_clause=result.source_texts[0] if result.source_texts else "",
                user_question=query.raw_question,
            )
            
            # Vérifier si la réponse est du JSON brut (signe de mock mal configuré)
            if llm_response.startswith('{') or llm_response.startswith('['):
                return self._fallback_answer(result)
            
            return llm_response
        except Exception as e:
            logger.warning(f"LLM explanation failed: {e}")
            return self._fallback_answer(result)
    
    def _fallback_answer(self, result: EvaluationResult) -> str:
        """Réponse de fallback améliorée sans LLM"""
        
        parts = []
        
        # Décision principale avec formatage riche
        if result.decision == CoverageDecision.COVERED:
            parts.append("✅ **Oui, vous êtes couvert** pour cette situation.")
        elif result.decision == CoverageDecision.NOT_COVERED:
            parts.append("❌ **Non, vous n'êtes pas couvert** pour cette situation.")
        elif result.decision == CoverageDecision.PARTIAL:
            parts.append("⚠️ **Vous êtes partiellement couvert** pour cette situation.")
        elif result.decision == CoverageDecision.CONDITIONAL:
            parts.append("⚡ **Vous êtes couvert sous certaines conditions**.")
        else:
            parts.append("❓ Je ne peux pas déterminer votre couverture avec certitude.")
        
        # Détails de couverture
        details = []
        if result.coverage_amount:
            details.append(f"**Remboursement**: {result.coverage_amount}")
        if result.franchise:
            details.append(f"**Franchise**: {result.franchise}")
        if result.plafond:
            details.append(f"**Plafond**: {result.plafond}")
        
        if details:
            parts.append("\n\n📋 **Détails de la couverture**:")
            for d in details:
                parts.append(f"   • {d}")
        
        # Conditions appliquées
        if result.conditions_applied:
            parts.append("\n\n📌 **Conditions**:")
            for cond in result.conditions_applied[:3]:
                parts.append(f"   • {cond}")
        
        # Exclusions
        if result.exclusions_applied:
            parts.append("\n\n⛔ **Attention - Exclusions applicables**:")
            for excl in result.exclusions_applied[:3]:
                parts.append(f"   • {excl.description[:100]}")
        
        # Source
        if result.source_texts:
            parts.append("\n\n📖 **Source contractuelle**:")
            parts.append(f"   \"{result.source_texts[0][:200]}...\"")
        
        # Avertissement confiance basse
        if result.confidence_level == ConfidenceLevel.LOW:
            parts.append("\n\n💡 *Cette réponse est indicative. Pour confirmation, contactez votre conseiller.*")
        
        return "\n".join(parts)
    
    def _create_summary(self, result: EvaluationResult) -> str:
        """Crée un résumé court de la décision"""
        
        if result.decision == CoverageDecision.COVERED:
            return f"Couvert{' - ' + result.coverage_amount if result.coverage_amount else ''}"
        elif result.decision == CoverageDecision.NOT_COVERED:
            return "Non couvert"
        elif result.decision == CoverageDecision.PARTIAL:
            return "Partiellement couvert"
        elif result.decision == CoverageDecision.CONDITIONAL:
            return "Couvert sous conditions"
        return "À vérifier"
    
    def _build_source_references(self, result: EvaluationResult) -> list[dict[str, str]]:
        """Construit les références sources pour transparence"""
        
        refs = []
        
        for i, clause_id in enumerate(result.source_clauses):
            ref = {"clause_id": clause_id}
            if i < len(result.source_texts):
                ref["excerpt"] = result.source_texts[i][:200] + "..."
            refs.append(ref)
        
        return refs
    
    def _suggest_actions(self, result: EvaluationResult) -> list[str]:
        """Suggère des actions selon le résultat"""
        
        actions = []
        
        if result.confidence_level == ConfidenceLevel.LOW:
            actions.append("Contacter un conseiller pour confirmation")
        
        if result.decision == CoverageDecision.NOT_COVERED:
            actions.append("Vérifier si une option complémentaire existe")
        
        if result.exclusions_applied:
            actions.append("Consulter les conditions d'exclusion détaillées")
        
        return actions
    
    def _create_unknown_response(self, query: UserQuery) -> UserResponse:
        """Crée une réponse quand le résultat est indéterminé"""
        
        return UserResponse(
            query_id=query.query_id,
            result_id=str(uuid4()),
            answer_text=(
                "Je n'ai pas pu déterminer votre couverture avec les informations disponibles. "
                "Je vous recommande de contacter votre conseiller pour une réponse personnalisée."
            ),
            summary="Couverture indéterminée",
            decision=CoverageDecision.UNKNOWN,
            confidence_level=ConfidenceLevel.LOW,
            needs_human_review=True,
            suggested_actions=["Contacter un conseiller"],
        )
    
    # =========================================================================
    # Feedback & Analytics
    # =========================================================================
    
    def submit_feedback(
        self,
        response_id: str,
        rating: Optional[int] = None,
        was_helpful: Optional[bool] = None,
        was_accurate: Optional[bool] = None,
        correction_text: Optional[str] = None,
    ) -> UserFeedback:
        """Enregistre un feedback utilisateur"""
        
        feedback = UserFeedback(
            response_id=response_id,
            rating=rating,
            was_helpful=was_helpful,
            was_accurate=was_accurate,
            correction_text=correction_text,
        )
        
        self._feedback_history.append(feedback)
        
        logger.info(f"Feedback recorded for response {response_id}")
        
        return feedback
    
    def get_analytics_summary(self) -> dict[str, Any]:
        """Retourne un résumé analytics"""
        
        total_queries = len(self._query_history)
        total_responses = len(self._response_history)
        total_feedbacks = len(self._feedback_history)
        
        if not total_queries:
            return {"message": "No data available"}
        
        # Intents distribution
        intents = {}
        for q in self._query_history:
            intents[q.detected_intent] = intents.get(q.detected_intent, 0) + 1
        
        # Confidence distribution
        confidences = {"high": 0, "medium": 0, "low": 0}
        for r in self._response_history:
            confidences[r.confidence_level.value] += 1
        
        # Feedback stats
        avg_rating = None
        helpful_rate = None
        if total_feedbacks > 0:
            ratings = [f.rating for f in self._feedback_history if f.rating is not None]
            avg_rating = sum(ratings) / len(ratings) if ratings else None
            
            helpful_count = sum(1 for f in self._feedback_history if f.was_helpful)
            helpful_rate = helpful_count / total_feedbacks
        
        return {
            "total_queries": total_queries,
            "total_responses": total_responses,
            "total_feedbacks": total_feedbacks,
            "intents_distribution": intents,
            "confidence_distribution": confidences,
            "average_rating": avg_rating,
            "helpful_rate": helpful_rate,
        }


# =============================================================================
# FACTORY
# =============================================================================

def create_query_service(
    knowledge_graph: Optional[ContractKnowledgeGraph] = None,
    rule_engine: Optional[InsuranceRuleEngine] = None,
    llm_provider: Optional[BaseLLMProvider] = None,
) -> QueryService:
    """
    Factory pour créer un QueryService.
    
    Args:
        knowledge_graph: Instance du KG (crée une nouvelle si non fourni)
        rule_engine: Instance du Rule Engine (crée une nouvelle si non fourni)
        llm_provider: Provider LLM (utilise Mock si non fourni)
    """
    if knowledge_graph is None:
        knowledge_graph = ContractKnowledgeGraph()
    
    if rule_engine is None:
        rule_engine = InsuranceRuleEngine(knowledge_graph)
    
    return QueryService(
        knowledge_graph=knowledge_graph,
        rule_engine=rule_engine,
        llm_provider=llm_provider,
    )
