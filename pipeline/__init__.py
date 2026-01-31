"""
Pipeline d'ingestion de contrats d'assurance.

Architecture modulaire avec:
- Extraction OCR
- Analyse IA et détection des manques
- Validation humaine
- Génération d'arbre de décision (format OPA/Rego)
- Génération de Knowledge Graph
- Vérification de cohérence IA
"""

from .orchestrator import PipelineOrchestrator, PipelineConfig, create_pipeline
from .models import (
    DocumentState,
    ProcessingStage,
    ValidationStatus,
    PipelineDocument,
    ExtractionResult,
    ValidationTask,
    DecisionTree,
    DecisionNode,
    CoherenceReport,
    CoherenceIssue,
)
from .stages.ocr_extraction import OCRExtractionStage, ExtractionConfig
from .stages.ai_analysis import AIAnalysisStage, AIAnalysisConfig
from .stages.human_validation import HumanValidationStage, ValidationConfig, InteractiveReviewer
from .generators.decision_tree import DecisionTreeGenerator, TreeGeneratorConfig
from .generators.knowledge_graph import KnowledgeGraphGenerator, KGGeneratorConfig
from .coherence_checker import CoherenceChecker, CoherenceConfig

__all__ = [
    # Orchestrateur
    "PipelineOrchestrator",
    "PipelineConfig",
    "create_pipeline",
    
    # Modèles
    "DocumentState",
    "ProcessingStage",
    "ValidationStatus",
    "PipelineDocument",
    "ExtractionResult",
    "ValidationTask",
    "DecisionTree",
    "DecisionNode",
    "CoherenceReport",
    "CoherenceIssue",
    
    # Stages
    "OCRExtractionStage",
    "ExtractionConfig",
    "AIAnalysisStage",
    "AIAnalysisConfig",
    "HumanValidationStage",
    "ValidationConfig",
    "InteractiveReviewer",
    
    # Générateurs
    "DecisionTreeGenerator",
    "TreeGeneratorConfig",
    "KnowledgeGraphGenerator",
    "KGGeneratorConfig",
    
    # Cohérence
    "CoherenceChecker",
    "CoherenceConfig",
]
