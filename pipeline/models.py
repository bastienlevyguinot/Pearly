"""
Modèles de données pour le pipeline d'ingestion.

Définit les structures de données pour:
- États et étapes du pipeline
- Documents en traitement
- Résultats d'extraction
- Tâches de validation
- Arbres de décision
- Knowledge Graph
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4


# =============================================================================
# ENUMS - États et étapes
# =============================================================================

class ProcessingStage(str, Enum):
    """Étapes du pipeline d'ingestion"""
    UPLOADED = "uploaded"                    # Document uploadé
    OCR_EXTRACTION = "ocr_extraction"        # Extraction OCR en cours
    AI_ANALYSIS = "ai_analysis"              # Analyse IA en cours
    PENDING_COMPLETION = "pending_completion" # Attente complétion assureur
    HUMAN_VALIDATION = "human_validation"    # Validation humaine en cours
    TREE_GENERATION = "tree_generation"      # Génération arbre de décision
    KG_GENERATION = "kg_generation"          # Génération Knowledge Graph
    COHERENCE_CHECK = "coherence_check"      # Vérification cohérence
    COMPLETED = "completed"                  # Traitement terminé
    ERROR = "error"                          # Erreur


class ValidationStatus(str, Enum):
    """Statuts de validation"""
    PENDING = "pending"           # En attente de review
    IN_REVIEW = "in_review"       # En cours de review
    APPROVED = "approved"         # Approuvé
    REJECTED = "rejected"         # Rejeté
    NEEDS_CHANGES = "needs_changes"  # Modifications requises


class DocumentState(str, Enum):
    """État global du document"""
    DRAFT = "draft"
    PROCESSING = "processing"
    REVIEW_REQUIRED = "review_required"
    VALIDATED = "validated"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class InformationType(str, Enum):
    """Types d'informations extraites"""
    GUARANTEE = "guarantee"
    EXCLUSION = "exclusion"
    CONDITION = "condition"
    FRANCHISE = "franchise"
    PLAFOND = "plafond"
    TARIF = "tarif"
    DELAI = "delai"
    PROCEDURE = "procedure"
    DEFINITION = "definition"


class MissingInfoSeverity(str, Enum):
    """Sévérité des informations manquantes"""
    CRITICAL = "critical"    # Bloquant - doit être complété
    HIGH = "high"           # Important mais pas bloquant
    MEDIUM = "medium"       # Utile à compléter
    LOW = "low"             # Nice to have


# =============================================================================
# MODÈLES - Documents et Extraction
# =============================================================================

@dataclass
class MissingInformation:
    """Information manquante détectée par l'IA"""
    info_id: str = field(default_factory=lambda: str(uuid4()))
    info_type: InformationType = InformationType.GUARANTEE
    description: str = ""
    context: str = ""           # Contexte où l'info devrait apparaître
    severity: MissingInfoSeverity = MissingInfoSeverity.MEDIUM
    suggested_question: str = ""  # Question à poser à l'assureur
    resolved: bool = False
    resolved_value: Optional[str] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None


@dataclass
class ExtractedInformation:
    """Information extraite du document"""
    info_id: str = field(default_factory=lambda: str(uuid4()))
    info_type: InformationType = InformationType.GUARANTEE
    title: str = ""
    content: str = ""
    structured_data: dict[str, Any] = field(default_factory=dict)
    source_page: int = 0
    source_section: str = ""
    confidence: float = 0.0
    needs_validation: bool = False
    validated: bool = False
    validated_by: Optional[str] = None
    corrections: list[dict] = field(default_factory=list)


@dataclass
class ExtractionResult:
    """Résultat complet de l'extraction"""
    extraction_id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    extracted_at: datetime = field(default_factory=datetime.now)
    
    # Métadonnées du document
    product_name: str = ""
    product_code: str = ""
    insurer: str = ""
    document_type: str = ""
    effective_date: Optional[str] = None
    
    # Informations extraites
    extracted_info: list[ExtractedInformation] = field(default_factory=list)
    missing_info: list[MissingInformation] = field(default_factory=list)
    
    # Statistiques
    total_pages: int = 0
    extraction_confidence: float = 0.0
    ai_model_used: str = ""
    processing_time_seconds: float = 0.0


@dataclass
class PipelineDocument:
    """Document en cours de traitement dans le pipeline"""
    doc_id: str = field(default_factory=lambda: str(uuid4()))
    filename: str = ""
    file_path: str = ""
    file_hash: str = ""         # Pour détecter les doublons
    
    # États
    state: DocumentState = DocumentState.DRAFT
    current_stage: ProcessingStage = ProcessingStage.UPLOADED
    validation_status: ValidationStatus = ValidationStatus.PENDING
    
    # Métadonnées
    uploaded_at: datetime = field(default_factory=datetime.now)
    uploaded_by: str = ""
    last_updated: datetime = field(default_factory=datetime.now)
    
    # Résultats
    raw_text: str = ""
    extraction_result: Optional[ExtractionResult] = None
    
    # Historique
    stage_history: list[dict] = field(default_factory=list)
    error_log: list[dict] = field(default_factory=list)
    
    # Références aux outputs
    decision_tree_path: Optional[str] = None
    knowledge_graph_path: Optional[str] = None
    
    def advance_stage(self, new_stage: ProcessingStage, notes: str = "") -> None:
        """Avance le document à une nouvelle étape"""
        self.stage_history.append({
            "from_stage": self.current_stage.value,
            "to_stage": new_stage.value,
            "timestamp": datetime.now().isoformat(),
            "notes": notes,
        })
        self.current_stage = new_stage
        self.last_updated = datetime.now()
    
    def log_error(self, stage: ProcessingStage, error: str, details: dict = None) -> None:
        """Enregistre une erreur"""
        self.error_log.append({
            "stage": stage.value,
            "error": error,
            "details": details or {},
            "timestamp": datetime.now().isoformat(),
        })
        self.state = DocumentState.PROCESSING
        self.current_stage = ProcessingStage.ERROR


# =============================================================================
# MODÈLES - Validation humaine
# =============================================================================

@dataclass
class ValidationComment:
    """Commentaire de validation"""
    comment_id: str = field(default_factory=lambda: str(uuid4()))
    author: str = ""
    content: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    target_info_id: Optional[str] = None  # Si commentaire sur une info spécifique


@dataclass
class ValidationTask:
    """Tâche de validation humaine"""
    task_id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    
    # Type de validation
    task_type: str = ""  # "extraction_review", "missing_info", "tree_validation", "kg_validation"
    
    # Contenu à valider
    items_to_validate: list[str] = field(default_factory=list)  # IDs des items
    
    # État
    status: ValidationStatus = ValidationStatus.PENDING
    priority: int = 0  # Plus haut = plus prioritaire
    
    # Assignation
    assigned_to: Optional[str] = None
    assigned_at: Optional[datetime] = None
    
    # Résultat
    completed_at: Optional[datetime] = None
    completed_by: Optional[str] = None
    comments: list[ValidationComment] = field(default_factory=list)
    corrections_made: list[dict] = field(default_factory=list)
    
    # Dates
    created_at: datetime = field(default_factory=datetime.now)
    deadline: Optional[datetime] = None


# =============================================================================
# MODÈLES - Arbre de décision
# =============================================================================

@dataclass
class DecisionNode:
    """Nœud dans l'arbre de décision"""
    node_id: str = field(default_factory=lambda: str(uuid4()))
    node_type: str = ""  # "condition", "action", "result"
    
    # Pour les nœuds de condition
    condition_field: str = ""
    condition_operator: str = ""  # "eq", "in", "contains", "gt", "lt"
    condition_value: Any = None
    
    # Pour les nœuds de résultat
    result_decision: str = ""  # "covered", "not_covered", "partial", "conditional"
    result_amount: str = ""
    result_conditions: list[str] = field(default_factory=list)
    
    # Navigation
    children: list[str] = field(default_factory=list)  # IDs des nœuds enfants
    parent_id: Optional[str] = None
    
    # Métadonnées
    source_clause_id: str = ""
    description: str = ""
    confidence: float = 0.0


@dataclass
class DecisionTree:
    """Arbre de décision complet"""
    tree_id: str = field(default_factory=lambda: str(uuid4()))
    name: str = ""
    description: str = ""
    
    # Identification
    product_code: str = ""
    guarantee_type: str = ""  # "sante", "prevoyance", "auto", etc.
    version: str = "1.0.0"
    
    # Structure
    root_node_id: str = ""
    nodes: dict[str, DecisionNode] = field(default_factory=dict)
    
    # Métadonnées
    created_at: datetime = field(default_factory=datetime.now)
    created_from_doc_id: str = ""
    last_modified: datetime = field(default_factory=datetime.now)
    validated: bool = False
    validated_by: Optional[str] = None
    
    def add_node(self, node: DecisionNode) -> None:
        """Ajoute un nœud à l'arbre"""
        self.nodes[node.node_id] = node
        if not self.root_node_id:
            self.root_node_id = node.node_id
    
    def to_opa_rego(self) -> str:
        """Exporte l'arbre en format OPA Rego"""
        lines = [
            f"# Decision Tree: {self.name}",
            f"# Version: {self.version}",
            f"# Generated: {datetime.now().isoformat()}",
            "",
            f"package insurance.{self.product_code.lower().replace('-', '_')}",
            "",
            "default decision = \"unknown\"",
            "",
        ]
        
        # Générer les règles Rego depuis les nœuds
        for node_id, node in self.nodes.items():
            if node.node_type == "result":
                rule = self._node_to_rego_rule(node)
                lines.append(rule)
        
        return "\n".join(lines)
    
    def _node_to_rego_rule(self, node: DecisionNode) -> str:
        """Convertit un nœud en règle Rego"""
        # Construire les conditions en remontant dans l'arbre
        conditions = []
        current = node
        while current.parent_id:
            parent = self.nodes.get(current.parent_id)
            if parent and parent.node_type == "condition":
                cond = self._condition_to_rego(parent)
                if cond:
                    conditions.append(cond)
            current = parent if parent else None
        
        conditions_str = "\n    ".join(reversed(conditions))
        
        return f"""
decision = "{node.result_decision}" {{
    {conditions_str}
}}
"""
    
    def _condition_to_rego(self, node: DecisionNode) -> str:
        """Convertit une condition en syntaxe Rego"""
        field = node.condition_field
        op = node.condition_operator
        value = node.condition_value
        
        if op == "eq":
            return f'input.{field} == "{value}"'
        elif op == "in":
            values_str = ", ".join(f'"{v}"' for v in value)
            return f'input.{field} in [{values_str}]'
        elif op == "contains":
            return f'contains(input.{field}, "{value}")'
        elif op == "gt":
            return f'input.{field} > {value}'
        elif op == "lt":
            return f'input.{field} < {value}'
        return ""
    
    def to_json(self) -> dict:
        """Exporte l'arbre en JSON"""
        return {
            "tree_id": self.tree_id,
            "name": self.name,
            "description": self.description,
            "product_code": self.product_code,
            "guarantee_type": self.guarantee_type,
            "version": self.version,
            "root_node_id": self.root_node_id,
            "nodes": {k: asdict(v) for k, v in self.nodes.items()},
            "created_at": self.created_at.isoformat(),
            "validated": self.validated,
        }
    
    def save(self, path: str) -> None:
        """Sauvegarde l'arbre dans un fichier"""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, indent=2, ensure_ascii=False)
    
    @classmethod
    def load(cls, path: str) -> "DecisionTree":
        """Charge un arbre depuis un fichier"""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        tree = cls(
            tree_id=data["tree_id"],
            name=data["name"],
            description=data["description"],
            product_code=data["product_code"],
            guarantee_type=data["guarantee_type"],
            version=data["version"],
            root_node_id=data["root_node_id"],
            validated=data.get("validated", False),
        )
        
        for node_id, node_data in data.get("nodes", {}).items():
            tree.nodes[node_id] = DecisionNode(**node_data)
        
        return tree


# =============================================================================
# MODÈLES - Cohérence et conflits
# =============================================================================

@dataclass
class CoherenceIssue:
    """Problème de cohérence détecté"""
    issue_id: str = field(default_factory=lambda: str(uuid4()))
    issue_type: str = ""  # "conflict", "inconsistency", "missing_link", "duplicate"
    severity: str = ""    # "critical", "warning", "info"
    description: str = ""
    
    # Éléments concernés
    affected_tree_nodes: list[str] = field(default_factory=list)
    affected_kg_nodes: list[str] = field(default_factory=list)
    affected_documents: list[str] = field(default_factory=list)
    
    # Suggestion de résolution
    suggested_resolution: str = ""
    auto_resolvable: bool = False
    
    # État
    resolved: bool = False
    resolved_by: Optional[str] = None
    resolution_notes: str = ""


@dataclass
class CoherenceReport:
    """Rapport de vérification de cohérence"""
    report_id: str = field(default_factory=lambda: str(uuid4()))
    generated_at: datetime = field(default_factory=datetime.now)
    
    # Éléments vérifiés
    documents_checked: list[str] = field(default_factory=list)
    trees_checked: list[str] = field(default_factory=list)
    kg_version: str = ""
    
    # Résultats
    issues: list[CoherenceIssue] = field(default_factory=list)
    
    # Statistiques
    total_checks: int = 0
    passed_checks: int = 0
    failed_checks: int = 0
    
    @property
    def is_coherent(self) -> bool:
        """Retourne True si aucun problème critique"""
        return not any(i.severity == "critical" and not i.resolved for i in self.issues)
    
    def to_json(self) -> dict:
        """Export en JSON"""
        return {
            "report_id": self.report_id,
            "generated_at": self.generated_at.isoformat(),
            "documents_checked": self.documents_checked,
            "trees_checked": self.trees_checked,
            "kg_version": self.kg_version,
            "issues": [asdict(i) for i in self.issues],
            "total_checks": self.total_checks,
            "passed_checks": self.passed_checks,
            "failed_checks": self.failed_checks,
            "is_coherent": self.is_coherent,
        }
