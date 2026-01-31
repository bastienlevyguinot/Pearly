"""
Service de calcul du score de certitude

Calcule le score de certitude de manière MATHÉMATIQUE et DÉTERMINISTE,
sans intervention de l'IA.

Le score est basé sur:
- Correspondance avec le Knowledge Graph
- Nombre de sources trouvées
- Qualité des sources
- Manques d'information détectés
- Correspondance avec le contexte utilisateur
"""

from dataclasses import dataclass
from typing import Optional
from enum import Enum


class CertitudeLevel(Enum):
    """Niveaux de certitude"""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


@dataclass
class CertitudeFactors:
    """Facteurs utilisés pour calculer le score de certitude"""
    # Sources
    sources_count: int = 0
    sources_with_excerpts: int = 0
    unique_documents_count: int = 0
    
    # Knowledge Graph
    kg_nodes_matched: int = 0
    kg_relevant_guarantees: int = 0
    kg_relevant_exclusions: int = 0
    
    # Qualité des données
    has_gaps_in_relevant_docs: bool = False
    gaps_count_in_relevant: int = 0
    
    # Correspondance utilisateur
    user_context_coverage: float = 0.0  # 0-1: quelle part du contexte est couverte
    product_match: bool = False
    coverage_type_match: bool = False
    
    # Question
    question_has_keywords: bool = False
    question_complexity: int = 1  # 1=simple, 2=moyen, 3=complexe
    
    # Decision Tree
    decision_tree_path_found: bool = False
    decision_tree_depth: int = 0


@dataclass 
class CertitudeResult:
    """Résultat du calcul de certitude"""
    score: float  # 0.0 à 1.0
    level: CertitudeLevel
    factors: CertitudeFactors
    explanation: str
    confidence_breakdown: dict[str, float]


class CertitudeCalculator:
    """
    Calculateur mathématique du score de certitude.
    
    Formule:
    score = Σ(weight_i × factor_i) / Σ(weight_i)
    
    Avec normalisation et pénalités.
    """
    
    # Poids des différents facteurs (total = 1.0)
    WEIGHTS = {
        "sources": 0.25,           # 25% - Nombre et qualité des sources
        "kg_coverage": 0.20,       # 20% - Couverture du Knowledge Graph
        "data_quality": 0.15,      # 15% - Qualité des données (pas de gaps)
        "user_match": 0.15,        # 15% - Correspondance avec contexte utilisateur
        "decision_tree": 0.15,     # 15% - Correspondance avec arbre de décision
        "question_match": 0.10,    # 10% - Pertinence par rapport à la question
    }
    
    # Seuils pour les niveaux
    THRESHOLDS = {
        CertitudeLevel.HIGH: 0.75,
        CertitudeLevel.MEDIUM: 0.50,
        CertitudeLevel.LOW: 0.25,
    }
    
    def calculate(self, factors: CertitudeFactors) -> CertitudeResult:
        """
        Calcule le score de certitude de manière mathématique.
        
        Args:
            factors: Facteurs mesurés
            
        Returns:
            CertitudeResult avec score, niveau et explication
        """
        breakdown = {}
        
        # 1. Score Sources (0-1)
        sources_score = self._calculate_sources_score(factors)
        breakdown["sources"] = sources_score
        
        # 2. Score Knowledge Graph (0-1)
        kg_score = self._calculate_kg_score(factors)
        breakdown["kg_coverage"] = kg_score
        
        # 3. Score Qualité des données (0-1)
        data_quality_score = self._calculate_data_quality_score(factors)
        breakdown["data_quality"] = data_quality_score
        
        # 4. Score Correspondance utilisateur (0-1)
        user_match_score = self._calculate_user_match_score(factors)
        breakdown["user_match"] = user_match_score
        
        # 5. Score Arbre de décision (0-1)
        decision_tree_score = self._calculate_decision_tree_score(factors)
        breakdown["decision_tree"] = decision_tree_score
        
        # 6. Score Pertinence question (0-1)
        question_score = self._calculate_question_score(factors)
        breakdown["question_match"] = question_score
        
        # Calcul du score pondéré
        weighted_score = sum(
            breakdown[key] * self.WEIGHTS[key]
            for key in self.WEIGHTS
        )
        
        # Normaliser entre 0 et 1
        final_score = max(0.0, min(1.0, weighted_score))
        
        # Déterminer le niveau
        level = self._determine_level(final_score)
        
        # Générer l'explication
        explanation = self._generate_explanation(factors, breakdown, final_score)
        
        return CertitudeResult(
            score=round(final_score, 3),
            level=level,
            factors=factors,
            explanation=explanation,
            confidence_breakdown=breakdown
        )
    
    def _calculate_sources_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur les sources trouvées.
        
        - 0 source = 0.0
        - 1 source = 0.5
        - 2 sources = 0.7
        - 3+ sources = 0.85
        - Bonus si sources avec extraits
        - Bonus si documents uniques multiples
        """
        if factors.sources_count == 0:
            return 0.0
        
        # Score de base selon le nombre
        base_scores = {1: 0.5, 2: 0.7, 3: 0.85}
        base = base_scores.get(factors.sources_count, 0.9)
        
        # Bonus pour sources avec extraits (+10% max)
        excerpt_ratio = factors.sources_with_excerpts / max(factors.sources_count, 1)
        excerpt_bonus = excerpt_ratio * 0.1
        
        # Bonus pour documents uniques (+5% si > 1)
        doc_bonus = 0.05 if factors.unique_documents_count > 1 else 0.0
        
        return min(1.0, base + excerpt_bonus + doc_bonus)
    
    def _calculate_kg_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur la couverture du Knowledge Graph.
        
        - Nœuds matchés
        - Garanties pertinentes trouvées
        - Exclusions identifiées
        """
        if factors.kg_nodes_matched == 0:
            return 0.0
        
        # Score basé sur les nœuds matchés (plafonné à 10)
        nodes_score = min(factors.kg_nodes_matched / 10, 1.0) * 0.4
        
        # Score basé sur les garanties (plafonné à 5)
        guarantees_score = min(factors.kg_relevant_guarantees / 5, 1.0) * 0.4
        
        # Bonus si exclusions identifiées (important pour la complétude)
        exclusions_bonus = 0.2 if factors.kg_relevant_exclusions > 0 else 0.0
        
        return nodes_score + guarantees_score + exclusions_bonus
    
    def _calculate_data_quality_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur la qualité des données (absence de gaps).
        
        - Pas de gaps = 1.0
        - Chaque gap = -0.15
        - Minimum = 0.3
        """
        if not factors.has_gaps_in_relevant_docs:
            return 1.0
        
        penalty = factors.gaps_count_in_relevant * 0.15
        return max(0.3, 1.0 - penalty)
    
    def _calculate_user_match_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur la correspondance avec le contexte utilisateur.
        
        - Couverture du contexte (0-1)
        - Bonus si produit correspond
        - Bonus si type de couverture correspond
        """
        base_score = factors.user_context_coverage * 0.6
        
        product_bonus = 0.2 if factors.product_match else 0.0
        coverage_bonus = 0.2 if factors.coverage_type_match else 0.0
        
        return base_score + product_bonus + coverage_bonus
    
    def _calculate_decision_tree_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur l'arbre de décision.
        
        - Chemin trouvé = 0.7 de base
        - Bonus selon la profondeur (plus profond = plus précis)
        """
        if not factors.decision_tree_path_found:
            return 0.2  # Score minimal si pas de chemin
        
        base = 0.7
        # Bonus de profondeur (max +0.3 pour profondeur >= 3)
        depth_bonus = min(factors.decision_tree_depth / 10, 0.3)
        
        return base + depth_bonus
    
    def _calculate_question_score(self, factors: CertitudeFactors) -> float:
        """
        Score basé sur la pertinence de la question.
        
        - Mots-clés reconnus
        - Complexité de la question
        """
        if not factors.question_has_keywords:
            return 0.3
        
        # Score de base si mots-clés
        base = 0.7
        
        # Ajustement selon complexité (questions simples = plus de certitude)
        complexity_adjustment = {1: 0.3, 2: 0.15, 3: 0.0}
        bonus = complexity_adjustment.get(factors.question_complexity, 0.0)
        
        return base + bonus
    
    def _determine_level(self, score: float) -> CertitudeLevel:
        """Détermine le niveau de certitude selon le score."""
        if score >= self.THRESHOLDS[CertitudeLevel.HIGH]:
            return CertitudeLevel.HIGH
        elif score >= self.THRESHOLDS[CertitudeLevel.MEDIUM]:
            return CertitudeLevel.MEDIUM
        elif score >= self.THRESHOLDS[CertitudeLevel.LOW]:
            return CertitudeLevel.LOW
        else:
            return CertitudeLevel.UNKNOWN
    
    def _generate_explanation(
        self,
        factors: CertitudeFactors,
        breakdown: dict[str, float],
        score: float
    ) -> str:
        """Génère une explication textuelle du score."""
        explanations = []
        
        if breakdown["sources"] < 0.5:
            explanations.append("Peu de sources documentaires trouvées.")
        elif breakdown["sources"] >= 0.8:
            explanations.append(f"{factors.sources_count} sources trouvées avec extraits.")
        
        if breakdown["kg_coverage"] < 0.5:
            explanations.append("Couverture limitée dans le Knowledge Graph.")
        
        if breakdown["data_quality"] < 0.7:
            explanations.append(f"{factors.gaps_count_in_relevant} manques d'information dans les documents pertinents.")
        
        if not factors.product_match:
            explanations.append("Le produit spécifique n'a pas été identifié.")
        
        if not factors.decision_tree_path_found:
            explanations.append("Aucun chemin trouvé dans l'arbre de décision.")
        
        if not explanations:
            explanations.append("Tous les critères de confiance sont satisfaits.")
        
        return " ".join(explanations)


# Instance globale
certitude_calculator = CertitudeCalculator()
