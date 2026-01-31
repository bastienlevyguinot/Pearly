"""
Rule Engine pour l'évaluation des couvertures d'assurance.

Ce module évalue si un sinistre est couvert par un contrat en:
1. Matchant les conditions des règles
2. Vérifiant les exclusions
3. Calculant le montant de couverture
4. Fournissant les sources pour traçabilité
"""

from __future__ import annotations

import logging
import operator
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from .knowledge_graph import ContractKnowledgeGraph
from .models import (
    Claim,
    ConfidenceLevel,
    Contract,
    CoverageDecision,
    CoverageResult,
    DecisionRule,
    Exclusion,
)

logger = logging.getLogger(__name__)


# =============================================================================
# CONDITION EVALUATOR
# =============================================================================

class ConditionEvaluator:
    """
    Évalue des conditions JSON-like contre des données.
    
    Opérateurs supportés:
    - Égalité directe: {"field": "value"}
    - $eq: {"field": {"$eq": "value"}}
    - $ne: {"field": {"$ne": "value"}}
    - $in: {"field": {"$in": ["val1", "val2"]}}
    - $nin: {"field": {"$nin": ["val1", "val2"]}}
    - $gt, $gte, $lt, $lte: comparaisons numériques
    - $contains: {"field": {"$contains": "substring"}}
    - $regex: {"field": {"$regex": "pattern"}}
    - $and: [condition1, condition2, ...]
    - $or: [condition1, condition2, ...]
    - $not: condition
    - $exists: {"field": {"$exists": true/false}}
    """
    
    OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
        "$eq": operator.eq,
        "$ne": operator.ne,
        "$gt": operator.gt,
        "$gte": operator.ge,
        "$lt": operator.lt,
        "$lte": operator.le,
    }
    
    def evaluate(self, conditions: dict[str, Any], data: dict[str, Any]) -> bool:
        """
        Évalue un ensemble de conditions contre des données.
        
        Args:
            conditions: Dictionnaire de conditions
            data: Données à évaluer
            
        Returns:
            True si toutes les conditions sont satisfaites
        """
        if not conditions:
            return True
        
        # Opérateurs logiques au niveau racine
        if "$and" in conditions:
            return all(self.evaluate(c, data) for c in conditions["$and"])
        
        if "$or" in conditions:
            return any(self.evaluate(c, data) for c in conditions["$or"])
        
        if "$not" in conditions:
            return not self.evaluate(conditions["$not"], data)
        
        # Évaluer chaque condition de champ
        for field, condition in conditions.items():
            if field.startswith("$"):
                continue
            
            if not self._evaluate_field(field, condition, data):
                return False
        
        return True
    
    def _evaluate_field(
        self,
        field: str,
        condition: Any,
        data: dict[str, Any],
    ) -> bool:
        """Évalue une condition sur un champ spécifique"""
        
        # Récupérer la valeur du champ (support des champs imbriqués avec ".")
        value = self._get_nested_value(data, field)
        
        # Condition simple (égalité)
        if not isinstance(condition, dict):
            return self._match_value(value, condition)
        
        # Opérateurs
        for op, op_value in condition.items():
            if op == "$in":
                if value is None:
                    return False
                if not any(self._match_value(value, v) for v in op_value):
                    return False
                    
            elif op == "$nin":
                if value is not None and any(self._match_value(value, v) for v in op_value):
                    return False
                    
            elif op == "$contains":
                if value is None or op_value.lower() not in str(value).lower():
                    return False
                    
            elif op == "$regex":
                if value is None or not re.search(op_value, str(value), re.IGNORECASE):
                    return False
                    
            elif op == "$exists":
                field_exists = value is not None
                if field_exists != op_value:
                    return False
                    
            elif op in self.OPERATORS:
                if value is None:
                    return False
                try:
                    if not self.OPERATORS[op](value, op_value):
                        return False
                except TypeError:
                    return False
        
        return True
    
    def _get_nested_value(self, data: dict, field: str) -> Any:
        """Récupère une valeur potentiellement imbriquée"""
        parts = field.split(".")
        current = data
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return None
        return current
    
    def _match_value(self, actual: Any, expected: Any) -> bool:
        """Compare deux valeurs (case-insensitive pour strings)"""
        if actual is None:
            return expected is None
        if isinstance(actual, str) and isinstance(expected, str):
            return actual.lower() == expected.lower()
        return actual == expected


# =============================================================================
# RULE ENGINE
# =============================================================================

@dataclass
class RuleMatch:
    """Résultat d'un match de règle"""
    rule: DecisionRule
    score: float  # Score de match (0.0 - 1.0)
    matched_conditions: list[str]
    explanation: str


@dataclass
class EvaluationResult:
    """Résultat complet d'une évaluation"""
    decision: CoverageDecision
    confidence: float
    confidence_level: ConfidenceLevel
    
    # Détails de couverture
    coverage_amount: Optional[str] = None
    franchise: Optional[str] = None
    plafond: Optional[str] = None
    conditions_applied: list[str] = field(default_factory=list)
    
    # Règles matchées (triées par priorité)
    matched_rules: list[RuleMatch] = field(default_factory=list)
    
    # Exclusions applicables
    exclusions_applied: list[Exclusion] = field(default_factory=list)
    
    # Sources pour traçabilité
    source_clauses: list[str] = field(default_factory=list)
    source_texts: list[str] = field(default_factory=list)
    
    # Explication technique
    explanation: str = ""


class InsuranceRuleEngine:
    """
    Moteur de règles pour l'évaluation des couvertures d'assurance.
    
    Workflow:
    1. Recevoir un Claim (sinistre à évaluer)
    2. Identifier le contrat concerné
    3. Récupérer les règles applicables
    4. Évaluer les conditions de chaque règle
    5. Vérifier les exclusions
    6. Calculer la décision finale avec explications
    """
    
    def __init__(self, knowledge_graph: ContractKnowledgeGraph):
        self.kg = knowledge_graph
        self.evaluator = ConditionEvaluator()
    
    def evaluate_claim(
        self,
        claim: Claim,
        contract_id: Optional[str] = None,
    ) -> EvaluationResult:
        """
        Évalue si un sinistre est couvert.
        
        Args:
            claim: Le sinistre à évaluer
            contract_id: ID du contrat (optionnel, sinon cherche tous les contrats)
            
        Returns:
            EvaluationResult avec la décision et les détails
        """
        logger.info(f"Evaluating claim: {claim.claim_id} for risk_type={claim.risk_type}")
        
        # Construire les données à évaluer
        eval_data = self._build_eval_data(claim)
        
        # Récupérer les règles à évaluer
        if contract_id:
            rules = self.kg.get_rules_for_contract(contract_id)
            contracts = [self.kg.get_contract(contract_id)] if self.kg.get_contract(contract_id) else []
        else:
            rules = self.kg.get_all_rules()
            contracts = list(self.kg._contracts.values())
        
        if not rules:
            logger.warning("No rules found for evaluation")
            return self._no_rules_result(claim)
        
        # Évaluer chaque règle
        matched_rules: list[RuleMatch] = []
        
        for rule in rules:
            if not rule.active:
                continue
            
            match_result = self._evaluate_rule(rule, eval_data)
            if match_result:
                matched_rules.append(match_result)
        
        # Trier par priorité (plus haute priorité en premier) puis par score
        matched_rules.sort(key=lambda m: (-m.rule.priority, -m.score))
        
        # Vérifier les exclusions
        exclusions_applied = []
        if contract_id:
            exclusions_applied = self.kg.check_exclusions(
                contract_id,
                claim.risk_type,
                claim.cause,
            )
        
        # Déterminer la décision finale
        return self._compute_final_decision(
            claim,
            matched_rules,
            exclusions_applied,
            eval_data,
        )
    
    def _build_eval_data(self, claim: Claim) -> dict[str, Any]:
        """Construit les données d'évaluation à partir du claim"""
        data = {
            "risk_type": claim.risk_type.lower() if claim.risk_type else "",
            "cause": claim.cause.lower() if claim.cause else "",
            "description": claim.description.lower() if claim.description else "",
        }
        
        # Si pas de risk_type explicite mais description présente, enrichir
        # avec des mots-clés de la description
        if not data["risk_type"] and data["description"]:
            desc = data["description"]
            # Détection automatique du type de risque basée sur la description
            risk_mappings = {
                "hospitalisation": ["hospitalisation", "hôpital", "clinique", "opération"],
                "optique": ["lunettes", "verres", "lentilles", "optique", "opticien"],
                "dentaire": ["dentaire", "dentiste", "dent"],
                "consultation": ["médecin", "docteur", "consultation", "généraliste"],
                "pharmacie": ["médicaments", "médicament", "pharmacie", "ordonnance"],
                "esthétique": ["esthétique", "plastique", "cosmétique"],
                "ostéopathie": ["ostéopath", "osteo"],
                "acupuncture": ["acupuncture"],
                "invalidité": ["invalidité", "invalide", "handicap"],
                "incapacité": ["arrêt de travail", "incapacité"],
                "décès": ["décès", "mort"],
                "maternité": ["maternité", "grossesse", "accouchement", "enceinte"],
                "kinésithérapie": ["kiné", "kinésithérap"],
            }
            
            for risk_type, keywords in risk_mappings.items():
                if any(kw in desc for kw in keywords):
                    data["risk_type"] = risk_type
                    break
        
        # Ajouter le contexte
        data.update(claim.context)
        
        # Ajouter le profil
        data.update({f"profile_{k}": v for k, v in claim.requester_profile.items()})
        
        # Mapping sémantique: enrichir avec les concepts du KG
        risk_concept = self.kg.map_term_to_concept(claim.risk_type) if claim.risk_type else None
        if risk_concept:
            data["risk_concept"] = risk_concept
        
        cause_concept = self.kg.map_term_to_concept(claim.cause) if claim.cause else None
        if cause_concept:
            data["cause_concept"] = cause_concept
        
        return data
    
    def _evaluate_rule(
        self,
        rule: DecisionRule,
        data: dict[str, Any],
    ) -> Optional[RuleMatch]:
        """Évalue une règle contre les données"""
        
        try:
            if self.evaluator.evaluate(rule.conditions, data):
                # Calculer le score basé sur la spécificité des conditions
                score = self._calculate_match_score(rule, data)
                matched_conds = self._get_matched_conditions(rule, data)
                
                return RuleMatch(
                    rule=rule,
                    score=score,
                    matched_conditions=matched_conds,
                    explanation=f"Rule '{rule.name}' matched: {', '.join(matched_conds)}",
                )
        except Exception as e:
            logger.warning(f"Error evaluating rule {rule.rule_id}: {e}")
        
        return None
    
    def _calculate_match_score(
        self,
        rule: DecisionRule,
        data: dict[str, Any],
    ) -> float:
        """
        Calcule un score de match basé sur la spécificité.
        Plus il y a de conditions matchées, plus le score est élevé.
        """
        if not rule.conditions:
            return 0.5  # Règle sans conditions = match générique
        
        num_conditions = self._count_conditions(rule.conditions)
        matched = self._count_matched_conditions(rule.conditions, data)
        
        if num_conditions == 0:
            return 0.5
        
        return matched / num_conditions
    
    def _count_conditions(self, conditions: dict) -> int:
        """Compte le nombre de conditions"""
        count = 0
        for key, value in conditions.items():
            if key in ("$and", "$or"):
                count += sum(self._count_conditions(c) for c in value)
            elif key == "$not":
                count += self._count_conditions(value)
            elif not key.startswith("$"):
                count += 1
        return count
    
    def _count_matched_conditions(self, conditions: dict, data: dict) -> int:
        """Compte le nombre de conditions matchées"""
        count = 0
        for key, value in conditions.items():
            if key == "$and":
                count += sum(self._count_matched_conditions(c, data) for c in value)
            elif key == "$or":
                # Pour OR, on compte le max
                counts = [self._count_matched_conditions(c, data) for c in value]
                count += max(counts) if counts else 0
            elif key == "$not":
                # Pour NOT, on compte si la négation est vraie
                if not self.evaluator.evaluate(value, data):
                    count += self._count_conditions(value)
            elif not key.startswith("$"):
                if self.evaluator._evaluate_field(key, value, data):
                    count += 1
        return count
    
    def _get_matched_conditions(
        self,
        rule: DecisionRule,
        data: dict[str, Any],
    ) -> list[str]:
        """Retourne la liste des conditions matchées"""
        matched = []
        
        def extract_matches(conditions: dict, prefix: str = "") -> None:
            for key, value in conditions.items():
                if key in ("$and", "$or"):
                    for i, cond in enumerate(value):
                        extract_matches(cond, f"{prefix}{key}[{i}].")
                elif key == "$not":
                    extract_matches(value, f"{prefix}$not.")
                elif not key.startswith("$"):
                    if self.evaluator._evaluate_field(key, value, data):
                        matched.append(f"{prefix}{key}={data.get(key, value)}")
        
        extract_matches(rule.conditions)
        return matched
    
    def _compute_final_decision(
        self,
        claim: Claim,
        matched_rules: list[RuleMatch],
        exclusions: list[Exclusion],
        eval_data: dict[str, Any],
    ) -> EvaluationResult:
        """Calcule la décision finale basée sur les règles matchées et exclusions"""
        
        # Si exclusions applicables, généralement non couvert
        if exclusions:
            return EvaluationResult(
                decision=CoverageDecision.NOT_COVERED,
                confidence=0.9,
                confidence_level=ConfidenceLevel.HIGH,
                exclusions_applied=exclusions,
                explanation=f"Exclusion(s) applicable(s): {', '.join(e.description[:50] for e in exclusions)}",
                source_clauses=[e.clause_id for e in exclusions if e.clause_id],
            )
        
        # Si aucune règle matchée
        if not matched_rules:
            return EvaluationResult(
                decision=CoverageDecision.UNKNOWN,
                confidence=0.3,
                confidence_level=ConfidenceLevel.LOW,
                explanation="Aucune règle applicable trouvée pour ce sinistre.",
            )
        
        # Prendre la règle de plus haute priorité/score
        best_match = matched_rules[0]
        rule = best_match.rule
        
        # Extraire les détails de couverture (d'abord du champ dédié, puis des coverage_details)
        coverage_details = rule.coverage_details or {}
        
        # Le coverage_amount peut être soit dans rule.coverage_amount soit dans coverage_details
        coverage_amount = rule.coverage_amount or coverage_details.get("amount") or coverage_details.get("coverage_amount")
        
        # Calculer la confiance basée sur le score et le nombre de règles
        # Score de base plus élevé si des règles ont été matchées
        base_confidence = 0.7 if matched_rules else 0.3
        confidence = min(0.95, base_confidence + best_match.score * 0.2)
        
        if len(matched_rules) > 1:
            # Plus de règles concordantes = plus de confiance
            concordant = sum(1 for m in matched_rules if m.rule.outcome == rule.outcome)
            confidence = min(0.98, confidence + 0.05 * concordant)
        
        # Bonus si des détails de couverture sont disponibles
        if coverage_amount:
            confidence = min(0.98, confidence + 0.05)
        if rule.source_text:
            confidence = min(0.98, confidence + 0.05)
        
        # Déterminer le niveau de confiance
        if confidence >= 0.9:
            confidence_level = ConfidenceLevel.HIGH
        elif confidence >= 0.7:
            confidence_level = ConfidenceLevel.MEDIUM
        else:
            confidence_level = ConfidenceLevel.LOW
        
        return EvaluationResult(
            decision=CoverageDecision(rule.outcome) if isinstance(rule.outcome, str) else rule.outcome,
            confidence=confidence,
            confidence_level=confidence_level,
            coverage_amount=coverage_amount,
            franchise=coverage_details.get("franchise"),
            plafond=coverage_details.get("plafond"),
            conditions_applied=[m.explanation for m in matched_rules[:3]],
            matched_rules=matched_rules,
            source_clauses=[rule.source_clause_id] if rule.source_clause_id else [],
            source_texts=[rule.source_text] if rule.source_text else [],
            explanation=self._build_explanation(best_match, matched_rules),
        )
    
    def _build_explanation(
        self,
        best_match: RuleMatch,
        all_matches: list[RuleMatch],
    ) -> str:
        """Construit une explication technique de la décision"""
        lines = [
            f"Décision basée sur la règle: {best_match.rule.name}",
            f"Score de correspondance: {best_match.score:.2f}",
            f"Conditions matchées: {', '.join(best_match.matched_conditions)}",
        ]
        
        if len(all_matches) > 1:
            lines.append(f"Autres règles concordantes: {len(all_matches) - 1}")
        
        if best_match.rule.source_text:
            lines.append(f"Source: {best_match.rule.source_text[:200]}...")
        
        return "\n".join(lines)
    
    def _no_rules_result(self, claim: Claim) -> EvaluationResult:
        """Résultat quand aucune règle n'est disponible"""
        return EvaluationResult(
            decision=CoverageDecision.UNKNOWN,
            confidence=0.0,
            confidence_level=ConfidenceLevel.LOW,
            explanation="Aucune règle de décision n'est configurée pour évaluer ce sinistre.",
        )
    
    # =========================================================================
    # Utility Methods
    # =========================================================================
    
    def add_rule(self, rule: DecisionRule) -> str:
        """Ajoute une règle au moteur via le Knowledge Graph"""
        return self.kg.add_rule(rule)
    
    def get_rules_summary(self) -> dict[str, Any]:
        """Retourne un résumé des règles disponibles"""
        rules = self.kg.get_all_rules()
        
        by_outcome = {}
        for rule in rules:
            outcome = rule.outcome.value if hasattr(rule.outcome, 'value') else str(rule.outcome)
            by_outcome[outcome] = by_outcome.get(outcome, 0) + 1
        
        return {
            "total_rules": len(rules),
            "active_rules": len([r for r in rules if r.active]),
            "by_outcome": by_outcome,
        }


# =============================================================================
# FACTORY
# =============================================================================

def create_rule_engine(knowledge_graph: Optional[ContractKnowledgeGraph] = None) -> InsuranceRuleEngine:
    """
    Factory pour créer un Rule Engine.
    
    Args:
        knowledge_graph: Instance du KG (crée une nouvelle instance si non fourni)
    """
    if knowledge_graph is None:
        knowledge_graph = ContractKnowledgeGraph()
    
    return InsuranceRuleEngine(knowledge_graph)
