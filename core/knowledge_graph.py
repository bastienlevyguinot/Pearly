"""
Knowledge Graph pour les contrats d'assurance.

Ce module gère:
- Stockage des contrats, garanties, exclusions, règles
- Relations entre entités
- Requêtes et traversées
- Mapping sémantique
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

import networkx as nx

from .models import (
    Contract,
    CoverageDecision,
    DecisionRule,
    Exclusion,
    Guarantee,
    PricingRule,
    RiskCategory,
    SemanticConcept,
)

logger = logging.getLogger(__name__)


# =============================================================================
# RELATION TYPES
# =============================================================================

class RelationType:
    """Types de relations dans le Knowledge Graph"""
    
    # Contract relations
    HAS_GUARANTEE = "HAS_GUARANTEE"
    HAS_EXCLUSION = "HAS_EXCLUSION"
    HAS_PRICING = "HAS_PRICING"
    HAS_RULE = "HAS_RULE"
    UPGRADES_TO = "UPGRADES_TO"  # Socle -> Intermédiaire -> Supérieur
    
    # Guarantee relations
    COVERS_RISK = "COVERS_RISK"
    EXCLUDED_BY = "EXCLUDED_BY"
    REQUIRES_CONDITION = "REQUIRES_CONDITION"
    
    # Semantic relations
    SYNONYM_OF = "SYNONYM_OF"
    RELATED_TO = "RELATED_TO"
    PARENT_OF = "PARENT_OF"
    MAPS_TO = "MAPS_TO"


# =============================================================================
# KNOWLEDGE GRAPH
# =============================================================================

class ContractKnowledgeGraph:
    """
    Knowledge Graph pour les contrats d'assurance.
    
    Utilise NetworkX comme backend pour le MVP.
    Peut être remplacé par Neo4j/PostgreSQL pour la production.
    """
    
    def __init__(self):
        self.G = nx.DiGraph()
        
        # Index pour accès rapide
        self._contracts: dict[str, Contract] = {}
        self._guarantees: dict[str, Guarantee] = {}
        self._exclusions: dict[str, Exclusion] = {}
        self._rules: dict[str, DecisionRule] = {}
        self._risk_categories: dict[str, RiskCategory] = {}
        self._semantic_concepts: dict[str, SemanticConcept] = {}
        self._pricing_rules: dict[str, PricingRule] = {}
        
        # Table de mapping sémantique (synonymes -> concept canonique)
        self._synonym_index: dict[str, str] = {}
    
    # =========================================================================
    # CRUD Operations - Contracts
    # =========================================================================
    
    def add_contract(self, contract: Contract) -> str:
        """Ajoute un contrat au graphe"""
        self._contracts[contract.contract_id] = contract
        self.G.add_node(
            contract.contract_id,
            kind="contract",
            data=asdict(contract),
        )
        logger.debug(f"Added contract: {contract.contract_id}")
        return contract.contract_id
    
    def get_contract(self, contract_id: str) -> Optional[Contract]:
        """Récupère un contrat par ID"""
        return self._contracts.get(contract_id)
    
    def find_contracts(
        self,
        product_name: Optional[str] = None,
        insurer: Optional[str] = None,
        tier: Optional[str] = None,
    ) -> list[Contract]:
        """Recherche des contrats par critères"""
        results = []
        for contract in self._contracts.values():
            if product_name and product_name.lower() not in contract.product_name.lower():
                continue
            if insurer and insurer.lower() not in contract.insurer.lower():
                continue
            if tier and tier.lower() != contract.tier.lower():
                continue
            results.append(contract)
        return results
    
    # =========================================================================
    # CRUD Operations - Guarantees
    # =========================================================================
    
    def add_guarantee(self, guarantee: Guarantee) -> str:
        """Ajoute une garantie au graphe"""
        self._guarantees[guarantee.guarantee_id] = guarantee
        self.G.add_node(
            guarantee.guarantee_id,
            kind="guarantee",
            data=asdict(guarantee),
        )
        logger.debug(f"Added guarantee: {guarantee.guarantee_id}")
        return guarantee.guarantee_id
    
    def get_guarantee(self, guarantee_id: str) -> Optional[Guarantee]:
        return self._guarantees.get(guarantee_id)
    
    def find_guarantees(
        self,
        name: Optional[str] = None,
        category: Optional[str] = None,
    ) -> list[Guarantee]:
        """Recherche des garanties par critères"""
        results = []
        for g in self._guarantees.values():
            if name and name.lower() not in g.name.lower():
                continue
            if category and category.lower() not in g.category.lower():
                continue
            results.append(g)
        return results
    
    def link_contract_guarantee(
        self,
        contract_id: str,
        guarantee_id: str,
        coverage_details: Optional[dict[str, Any]] = None,
    ) -> None:
        """Crée une relation Contract -> Guarantee"""
        attrs = {"rel": RelationType.HAS_GUARANTEE}
        if coverage_details:
            attrs["coverage"] = coverage_details
        self.G.add_edge(contract_id, guarantee_id, **attrs)
    
    # =========================================================================
    # CRUD Operations - Exclusions
    # =========================================================================
    
    def add_exclusion(self, exclusion: Exclusion) -> str:
        """Ajoute une exclusion au graphe"""
        self._exclusions[exclusion.exclusion_id] = exclusion
        self.G.add_node(
            exclusion.exclusion_id,
            kind="exclusion",
            data=asdict(exclusion),
        )
        return exclusion.exclusion_id
    
    def link_contract_exclusion(self, contract_id: str, exclusion_id: str) -> None:
        """Crée une relation Contract -> Exclusion"""
        self.G.add_edge(contract_id, exclusion_id, rel=RelationType.HAS_EXCLUSION)
    
    def link_guarantee_exclusion(self, guarantee_id: str, exclusion_id: str) -> None:
        """Crée une relation Guarantee -> Exclusion (exclusion spécifique)"""
        self.G.add_edge(guarantee_id, exclusion_id, rel=RelationType.EXCLUDED_BY)
    
    # =========================================================================
    # CRUD Operations - Rules
    # =========================================================================
    
    def add_rule(self, rule: DecisionRule) -> str:
        """Ajoute une règle de décision au graphe"""
        self._rules[rule.rule_id] = rule
        self.G.add_node(
            rule.rule_id,
            kind="rule",
            data=asdict(rule),
        )
        
        # Lier la règle au contrat si spécifié
        if rule.contract_id and rule.contract_id in self._contracts:
            self.G.add_edge(rule.contract_id, rule.rule_id, rel=RelationType.HAS_RULE)
        
        return rule.rule_id
    
    def get_rules_for_contract(self, contract_id: str) -> list[DecisionRule]:
        """Récupère toutes les règles d'un contrat"""
        rules = []
        for neighbor in self.G.neighbors(contract_id):
            node_data = self.G.nodes.get(neighbor, {})
            if node_data.get("kind") == "rule":
                rule_id = neighbor
                if rule_id in self._rules:
                    rules.append(self._rules[rule_id])
        return rules
    
    def get_all_rules(self) -> list[DecisionRule]:
        """Récupère toutes les règles actives"""
        return [r for r in self._rules.values() if r.active]
    
    # =========================================================================
    # CRUD Operations - Pricing
    # =========================================================================
    
    def add_pricing_rule(self, pricing: PricingRule) -> str:
        """Ajoute une règle tarifaire"""
        self._pricing_rules[pricing.rule_id] = pricing
        self.G.add_node(
            pricing.rule_id,
            kind="pricing",
            data=asdict(pricing),
        )
        return pricing.rule_id
    
    # =========================================================================
    # CRUD Operations - Semantic Concepts
    # =========================================================================
    
    def add_semantic_concept(self, concept: SemanticConcept) -> str:
        """Ajoute un concept sémantique pour le mapping"""
        self._semantic_concepts[concept.concept_id] = concept
        self.G.add_node(
            concept.concept_id,
            kind="concept",
            data=asdict(concept),
        )
        
        # Indexer les synonymes
        for synonym in concept.synonyms:
            self._synonym_index[synonym.lower()] = concept.concept_id
        self._synonym_index[concept.canonical_name.lower()] = concept.concept_id
        
        return concept.concept_id
    
    def add_risk_category(self, category: RiskCategory) -> str:
        """Ajoute une catégorie de risque"""
        self._risk_categories[category.category_id] = category
        self.G.add_node(
            category.category_id,
            kind="risk_category",
            data=asdict(category),
        )
        
        # Indexer les synonymes
        for synonym in category.synonyms:
            self._synonym_index[synonym.lower()] = category.category_id
        self._synonym_index[category.name.lower()] = category.category_id
        
        return category.category_id
    
    # =========================================================================
    # Query Operations
    # =========================================================================
    
    def map_term_to_concept(self, term: str) -> Optional[str]:
        """Mappe un terme utilisateur vers un concept/catégorie canonique"""
        return self._synonym_index.get(term.lower())
    
    def get_guarantees_for_contract(self, contract_id: str) -> list[Guarantee]:
        """Récupère les garanties d'un contrat"""
        guarantees = []
        for neighbor in self.G.neighbors(contract_id):
            edge_data = self.G.edges.get((contract_id, neighbor), {})
            if edge_data.get("rel") == RelationType.HAS_GUARANTEE:
                if neighbor in self._guarantees:
                    guarantees.append(self._guarantees[neighbor])
        return guarantees
    
    def get_exclusions_for_contract(self, contract_id: str) -> list[Exclusion]:
        """Récupère les exclusions d'un contrat"""
        exclusions = []
        for neighbor in self.G.neighbors(contract_id):
            edge_data = self.G.edges.get((contract_id, neighbor), {})
            if edge_data.get("rel") == RelationType.HAS_EXCLUSION:
                if neighbor in self._exclusions:
                    exclusions.append(self._exclusions[neighbor])
        return exclusions
    
    def find_covering_contracts(self, risk_type: str) -> list[tuple[Contract, Guarantee]]:
        """
        Trouve les contrats qui couvrent un type de risque donné.
        
        Returns:
            Liste de tuples (Contract, Guarantee) où la garantie couvre le risque.
        """
        results = []
        
        # Mapper le terme vers un concept si possible
        concept_id = self.map_term_to_concept(risk_type)
        search_terms = [risk_type.lower()]
        
        if concept_id and concept_id in self._semantic_concepts:
            concept = self._semantic_concepts[concept_id]
            search_terms.extend([s.lower() for s in concept.synonyms])
            search_terms.append(concept.canonical_name.lower())
        
        for contract in self._contracts.values():
            for guarantee in self.get_guarantees_for_contract(contract.contract_id):
                # Vérifier si la garantie couvre le risque
                if any(term in guarantee.name.lower() for term in search_terms):
                    results.append((contract, guarantee))
                elif any(term in guarantee.category.lower() for term in search_terms):
                    results.append((contract, guarantee))
        
        return results
    
    def check_exclusions(
        self,
        contract_id: str,
        risk_type: str,
        cause: str,
    ) -> list[Exclusion]:
        """
        Vérifie si des exclusions s'appliquent pour un sinistre donné.
        
        Returns:
            Liste des exclusions qui s'appliquent.
        """
        applicable = []
        
        for exclusion in self.get_exclusions_for_contract(contract_id):
            # Vérification simple: le risque ou la cause correspond à l'exclusion
            if risk_type.lower() in exclusion.description.lower():
                applicable.append(exclusion)
            elif cause.lower() in exclusion.description.lower():
                applicable.append(exclusion)
            elif exclusion.category and cause.lower() in exclusion.category.lower():
                applicable.append(exclusion)
        
        return applicable
    
    # =========================================================================
    # Contract Traversal (pour recommendation)
    # =========================================================================
    
    def get_contract_upgrade_path(self, contract_id: str) -> list[Contract]:
        """
        Retourne le chemin de montée en gamme à partir d'un contrat.
        Ex: Socle -> Intermédiaire -> Supérieur
        """
        path = [self._contracts[contract_id]] if contract_id in self._contracts else []
        current = contract_id
        
        while True:
            next_tier = None
            for neighbor in self.G.neighbors(current):
                edge_data = self.G.edges.get((current, neighbor), {})
                if edge_data.get("rel") == RelationType.UPGRADES_TO:
                    next_tier = neighbor
                    break
            
            if next_tier and next_tier in self._contracts:
                path.append(self._contracts[next_tier])
                current = next_tier
            else:
                break
        
        return path
    
    def link_contract_upgrade(self, from_contract_id: str, to_contract_id: str) -> None:
        """Crée une relation de montée en gamme entre contrats"""
        self.G.add_edge(from_contract_id, to_contract_id, rel=RelationType.UPGRADES_TO)
    
    # =========================================================================
    # Persistence
    # =========================================================================
    
    def save_to_json(self, path: str) -> None:
        """Sauvegarde le graphe en JSON"""
        data = {
            "contracts": {k: asdict(v) for k, v in self._contracts.items()},
            "guarantees": {k: asdict(v) for k, v in self._guarantees.items()},
            "exclusions": {k: asdict(v) for k, v in self._exclusions.items()},
            "rules": {k: asdict(v) for k, v in self._rules.items()},
            "risk_categories": {k: asdict(v) for k, v in self._risk_categories.items()},
            "semantic_concepts": {k: asdict(v) for k, v in self._semantic_concepts.items()},
            "pricing_rules": {k: asdict(v) for k, v in self._pricing_rules.items()},
            "edges": [
                {"source": u, "target": v, **d}
                for u, v, d in self.G.edges(data=True)
            ],
        }
        
        Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        logger.info(f"Knowledge graph saved to: {path}")
    
    def load_from_json(self, path: str) -> None:
        """Charge le graphe depuis JSON"""
        data = json.loads(Path(path).read_text())
        
        # Reconstruire les objets
        for cid, cdata in data.get("contracts", {}).items():
            self._contracts[cid] = Contract(**cdata)
            self.G.add_node(cid, kind="contract", data=cdata)
        
        for gid, gdata in data.get("guarantees", {}).items():
            self._guarantees[gid] = Guarantee(**gdata)
            self.G.add_node(gid, kind="guarantee", data=gdata)
        
        for eid, edata in data.get("exclusions", {}).items():
            self._exclusions[eid] = Exclusion(**edata)
            self.G.add_node(eid, kind="exclusion", data=edata)
        
        for rid, rdata in data.get("rules", {}).items():
            # Conversion des enums
            rdata["outcome"] = CoverageDecision(rdata["outcome"]) if rdata.get("outcome") else CoverageDecision.UNKNOWN
            self._rules[rid] = DecisionRule(**rdata)
            self.G.add_node(rid, kind="rule", data=rdata)
        
        for cid, cdata in data.get("risk_categories", {}).items():
            self._risk_categories[cid] = RiskCategory(**cdata)
            self.G.add_node(cid, kind="risk_category", data=cdata)
            # Indexer synonymes
            for syn in cdata.get("synonyms", []):
                self._synonym_index[syn.lower()] = cid
        
        for cid, cdata in data.get("semantic_concepts", {}).items():
            self._semantic_concepts[cid] = SemanticConcept(**cdata)
            self.G.add_node(cid, kind="concept", data=cdata)
            for syn in cdata.get("synonyms", []):
                self._synonym_index[syn.lower()] = cid
        
        for pid, pdata in data.get("pricing_rules", {}).items():
            self._pricing_rules[pid] = PricingRule(**pdata)
            self.G.add_node(pid, kind="pricing", data=pdata)
        
        # Reconstruire les edges
        for edge in data.get("edges", []):
            source = edge.pop("source")
            target = edge.pop("target")
            self.G.add_edge(source, target, **edge)
        
        logger.info(f"Knowledge graph loaded from: {path}")
    
    # =========================================================================
    # Stats & Debug
    # =========================================================================
    
    def get_stats(self) -> dict[str, int]:
        """Retourne les statistiques du graphe"""
        return {
            "contracts": len(self._contracts),
            "guarantees": len(self._guarantees),
            "exclusions": len(self._exclusions),
            "rules": len(self._rules),
            "risk_categories": len(self._risk_categories),
            "semantic_concepts": len(self._semantic_concepts),
            "pricing_rules": len(self._pricing_rules),
            "nodes": self.G.number_of_nodes(),
            "edges": self.G.number_of_edges(),
        }


# =============================================================================
# SEMANTIC ONTOLOGY BUILDER
# =============================================================================

def build_insurance_ontology(kg: ContractKnowledgeGraph) -> None:
    """
    Construit une ontologie de base pour l'assurance.
    Cette ontologie permet le mapping sémantique langage naturel -> termes techniques.
    """
    
    # Catégories de risques - Santé
    health_risks = [
        RiskCategory(
            category_id="risk_hospitalisation",
            name="Hospitalisation",
            synonyms=["hôpital", "clinique", "séjour hospitalier", "opération", "chirurgie"],
            description="Frais liés à un séjour en établissement de santé",
        ),
        RiskCategory(
            category_id="risk_consultations",
            name="Consultations médicales",
            synonyms=["médecin", "docteur", "consultation", "visite médicale", "généraliste", "spécialiste"],
            description="Frais de consultations chez un professionnel de santé",
        ),
        RiskCategory(
            category_id="risk_dentaire",
            name="Soins dentaires",
            synonyms=["dentiste", "dent", "prothèse dentaire", "orthodontie", "implant"],
            description="Frais dentaires et prothèses",
        ),
        RiskCategory(
            category_id="risk_optique",
            name="Optique",
            synonyms=["lunettes", "verres", "monture", "lentilles", "ophtalmologue", "ophtalmo"],
            description="Frais d'optique (lunettes, lentilles)",
        ),
        RiskCategory(
            category_id="risk_pharmacie",
            name="Pharmacie",
            synonyms=["médicaments", "pharmacie", "ordonnance"],
            description="Frais de médicaments",
        ),
    ]
    
    # Catégories de risques - Prévoyance
    prevoyance_risks = [
        RiskCategory(
            category_id="risk_deces",
            name="Décès",
            synonyms=["mort", "décédé", "capital décès"],
            description="Garantie en cas de décès de l'assuré",
        ),
        RiskCategory(
            category_id="risk_incapacite",
            name="Incapacité de travail",
            synonyms=["arrêt maladie", "arrêt de travail", "ITT", "incapacité temporaire"],
            description="Indemnisation en cas d'incapacité de travailler",
        ),
        RiskCategory(
            category_id="risk_invalidite",
            name="Invalidité",
            synonyms=["invalide", "handicap", "IPP", "invalidité permanente"],
            description="Rente en cas d'invalidité",
        ),
    ]
    
    # Concepts sémantiques pour les causes
    causes = [
        SemanticConcept(
            concept_id="cause_maladie",
            canonical_name="Maladie",
            synonyms=["malade", "pathologie", "affection", "infection"],
            category="cause",
        ),
        SemanticConcept(
            concept_id="cause_accident",
            canonical_name="Accident",
            synonyms=["blessure", "traumatisme", "chute", "accident domestique", "accident de la route"],
            category="cause",
        ),
        SemanticConcept(
            concept_id="cause_maternite",
            canonical_name="Maternité",
            synonyms=["grossesse", "accouchement", "enceinte"],
            category="cause",
        ),
    ]
    
    # Ajouter au graphe
    for risk in health_risks + prevoyance_risks:
        kg.add_risk_category(risk)
    
    for concept in causes:
        kg.add_semantic_concept(concept)
    
    logger.info("Insurance ontology built successfully")
