"""
Orchestrateur de pipeline - Coordonne l'exécution complète du pipeline.

Ce module gère:
- L'exécution séquentielle des étapes
- La gestion des erreurs et reprises
- Le stockage persistant
- Le monitoring et logging
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable, Any

from .models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
    ValidationStatus,
)
# Import avec fallback: Docling (prioritaire) ou OCR legacy
try:
    from .stages.docling_extraction import DoclingExtractionStage, DoclingConfig
    USE_DOCLING = True
except ImportError:
    from .stages.ocr_extraction import OCRExtractionStage, ExtractionConfig
    USE_DOCLING = False
    
from .stages.ocr_extraction import OCRExtractionStage, ExtractionConfig  # Fallback
from .stages.ai_analysis import AIAnalysisStage, AIAnalysisConfig
from .stages.human_validation import HumanValidationStage, ValidationConfig
from .generators.decision_tree import DecisionTreeGenerator, TreeGeneratorConfig
from .generators.knowledge_graph import KnowledgeGraphGenerator, KGGeneratorConfig
from .coherence_checker import CoherenceChecker, CoherenceConfig


# Configurer le logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class PipelineConfig:
    """Configuration globale du pipeline"""
    # Chemins de stockage
    data_path: str = "./data"
    documents_path: str = "./data/documents"
    trees_path: str = "./data/decision_trees"
    kg_path: str = "./data/knowledge_graphs"
    reports_path: str = "./data/reports"
    
    # API Keys
    gemini_api_key: str = ""
    
    # Options
    skip_human_validation: bool = False  # Pour les tests/démos
    auto_process: bool = True            # Traiter automatiquement toutes les étapes
    save_intermediate: bool = True       # Sauvegarder après chaque étape
    
    # Callbacks
    on_stage_complete: Optional[Callable] = None
    on_error: Optional[Callable] = None
    on_validation_needed: Optional[Callable] = None


@dataclass
class PipelineRun:
    """Représente une exécution du pipeline"""
    run_id: str = ""
    document_id: str = ""
    started_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    current_stage: ProcessingStage = ProcessingStage.UPLOADED
    stages_completed: list[str] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    result: str = ""  # "success", "failed", "pending_validation"


class PipelineOrchestrator:
    """
    Orchestrateur principal du pipeline d'ingestion.
    
    Coordonne l'exécution de toutes les étapes:
    1. OCR/Extraction
    2. Analyse IA
    3. Validation humaine (optionnelle)
    4. Génération arbre de décision
    5. Génération Knowledge Graph
    6. Vérification cohérence
    7. Stockage final
    """
    
    def __init__(self, config: Optional[PipelineConfig] = None):
        self.config = config or PipelineConfig()
        self._setup_directories()
        self._init_stages()
        self._documents: dict[str, PipelineDocument] = {}
        self._runs: dict[str, PipelineRun] = {}
    
    def _setup_directories(self) -> None:
        """Crée les répertoires de stockage"""
        for path_attr in ["data_path", "documents_path", "trees_path", "kg_path", "reports_path"]:
            path = getattr(self.config, path_attr)
            Path(path).mkdir(parents=True, exist_ok=True)
    
    def _init_stages(self) -> None:
        """Initialise les stages du pipeline"""
        # OCR Extraction - Utiliser Docling si disponible
        if USE_DOCLING:
            logger.info("✅ Utilisation de Docling pour l'extraction avancée")
            self.ocr_stage = DoclingExtractionStage(DoclingConfig(
                use_ocr=True,
                detect_tables=True,
                export_format="markdown",
                fallback_to_legacy=True,
            ))
        else:
            logger.info("⚠️ Fallback sur extraction OCR legacy (pypdf/tesseract)")
            self.ocr_stage = OCRExtractionStage(ExtractionConfig())
        
        # AI Analysis
        self.ai_stage = AIAnalysisStage(AIAnalysisConfig(
            provider="gemini" if self.config.gemini_api_key else "mock",
            api_key=self.config.gemini_api_key,
        ))
        
        # Human Validation
        self.validation_stage = HumanValidationStage(ValidationConfig(
            storage_path=f"{self.config.data_path}/pending_reviews",
        ))
        
        # Decision Tree Generator (sans IA pour être plus rapide et fiable)
        self.tree_generator = DecisionTreeGenerator(TreeGeneratorConfig(
            output_path=self.config.trees_path,
            ai_api_key="",  # Désactivé pour la rapidité
            use_ai_enhancement=False,  # Génération basée sur les règles extraites
        ))
        
        # Knowledge Graph Generator (sans IA pour être plus rapide)
        self.kg_generator = KnowledgeGraphGenerator(KGGeneratorConfig(
            output_path=self.config.kg_path,
            ai_api_key="",  # Désactivé pour la rapidité
            use_ai_enrichment=False,  # Génération basée sur les extractions
        ))
        
        # Coherence Checker (sans IA pour être plus rapide)
        self.coherence_checker = CoherenceChecker(CoherenceConfig(
            output_path=self.config.reports_path,
            ai_api_key="",  # Désactivé pour la rapidité
            use_ai_verification=False,  # Vérification basique
        ))
    
    def ingest(self, file_path: str, auto_process: bool = None) -> PipelineDocument:
        """
        Point d'entrée principal - ingère un nouveau document.
        
        Args:
            file_path: Chemin vers le fichier à ingérer
            auto_process: Traiter automatiquement (override config)
            
        Returns:
            Le document avec son état actuel
        """
        if auto_process is None:
            auto_process = self.config.auto_process
        
        # Créer le document
        document = PipelineDocument(
            filename=Path(file_path).name,
            file_path=str(Path(file_path).absolute()),
            uploaded_at=datetime.now(),
        )
        
        # Créer le run
        run = PipelineRun(
            run_id=f"run_{document.doc_id}",
            document_id=document.doc_id,
        )
        
        self._documents[document.doc_id] = document
        self._runs[run.run_id] = run
        
        logger.info(f"📄 Document créé: {document.doc_id} ({document.filename})")
        
        if auto_process:
            return self.process(document)
        
        return document
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Exécute le pipeline complet sur un document.
        
        Args:
            document: Le document à traiter
            
        Returns:
            Le document traité
        """
        run = self._get_or_create_run(document)
        
        try:
            # Étape 1: Extraction OCR
            if document.current_stage in [ProcessingStage.UPLOADED, ProcessingStage.OCR_EXTRACTION]:
                logger.info("🔍 Étape 1: Extraction OCR")
                document = self.ocr_stage.process(document)
                self._on_stage_complete(document, run, ProcessingStage.OCR_EXTRACTION)
            
            # Étape 2: Analyse IA
            if document.current_stage == ProcessingStage.AI_ANALYSIS:
                logger.info("🤖 Étape 2: Analyse IA")
                document = self.ai_stage.process(document)
                self._on_stage_complete(document, run, ProcessingStage.AI_ANALYSIS)
            
            # Étape 3: Attente complétion (si nécessaire)
            if document.current_stage == ProcessingStage.PENDING_COMPLETION:
                logger.info("⏳ En attente de complétion par l'assureur")
                if self.config.on_validation_needed:
                    self.config.on_validation_needed(document, "completion")
                # On s'arrête ici - la complétion doit être faite manuellement
                # Sauf si skip_human_validation est activé (mode démo)
                if not self.config.skip_human_validation:
                    run.result = "pending_validation"
                    return document
                else:
                    # Mode démo: on passe à la validation quand même
                    logger.info("   ⚠️  Mode démo: passage forcé malgré les manques")
                    document.advance_stage(ProcessingStage.HUMAN_VALIDATION, "Mode démo activé")
            
            # Étape 4: Validation humaine
            if document.current_stage == ProcessingStage.HUMAN_VALIDATION:
                logger.info("👤 Étape 4: Validation humaine")
                if self.config.skip_human_validation:
                    # Auto-approuver pour les tests
                    document.advance_stage(ProcessingStage.TREE_GENERATION, "Auto-approved")
                    document.validation_status = ValidationStatus.APPROVED
                else:
                    document = self.validation_stage.process(document)
                    if document.validation_status != ValidationStatus.APPROVED:
                        run.result = "pending_validation"
                        return document
                self._on_stage_complete(document, run, ProcessingStage.HUMAN_VALIDATION)
            
            # Étape 5: Génération arbre de décision
            if document.current_stage == ProcessingStage.TREE_GENERATION:
                logger.info("🌳 Étape 5: Génération arbre de décision")
                try:
                    document = self.tree_generator.process(document)
                    self._on_stage_complete(document, run, ProcessingStage.TREE_GENERATION)
                except Exception as e:
                    logger.warning(f"⚠️ Génération arbre échouée, poursuite: {e}")
                    document.advance_stage(ProcessingStage.KG_GENERATION, "Arbre ignoré (erreur)")
            
            # Étape 6: Génération Knowledge Graph
            if document.current_stage == ProcessingStage.KG_GENERATION:
                logger.info("🕸️ Étape 6: Génération Knowledge Graph")
                try:
                    document = self.kg_generator.process(document)
                    self._on_stage_complete(document, run, ProcessingStage.KG_GENERATION)
                except Exception as e:
                    logger.warning(f"⚠️ Génération KG échouée, poursuite: {e}")
                    document.advance_stage(ProcessingStage.COHERENCE_CHECK, "KG ignoré (erreur)")
            
            # Étape 7: Vérification cohérence
            if document.current_stage == ProcessingStage.COHERENCE_CHECK:
                logger.info("✅ Étape 7: Vérification cohérence")
                try:
                    document = self.coherence_checker.process(document)
                    self._on_stage_complete(document, run, ProcessingStage.COHERENCE_CHECK)
                except Exception as e:
                    logger.warning(f"⚠️ Vérification cohérence échouée, poursuite: {e}")
                    document.advance_stage(ProcessingStage.COMPLETED, "Cohérence ignorée (erreur)")
            
            # Finalisation
            if document.current_stage == ProcessingStage.COMPLETED:
                logger.info("🎉 Pipeline terminé avec succès!")
                run.completed_at = datetime.now()
                run.result = "success"
                self._save_document(document)
            
            return document
            
        except Exception as e:
            logger.error(f"❌ Erreur: {e}")
            run.errors.append({
                "stage": document.current_stage.value,
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
            })
            run.result = "failed"
            
            if self.config.on_error:
                self.config.on_error(document, e)
            
            raise
    
    def _get_or_create_run(self, document: PipelineDocument) -> PipelineRun:
        """Récupère ou crée un run pour un document"""
        run_id = f"run_{document.doc_id}"
        if run_id not in self._runs:
            self._runs[run_id] = PipelineRun(
                run_id=run_id,
                document_id=document.doc_id,
            )
        return self._runs[run_id]
    
    def _on_stage_complete(
        self,
        document: PipelineDocument,
        run: PipelineRun,
        stage: ProcessingStage,
    ) -> None:
        """Callback après chaque étape"""
        run.stages_completed.append(stage.value)
        run.current_stage = document.current_stage
        
        if self.config.save_intermediate:
            self._save_document(document)
        
        if self.config.on_stage_complete:
            self.config.on_stage_complete(document, stage)
    
    def _save_document(self, document: PipelineDocument) -> str:
        """Sauvegarde l'état du document"""
        path = Path(self.config.documents_path) / f"{document.doc_id}.json"
        
        # Convertir en dict sérialisable
        data = {
            "doc_id": document.doc_id,
            "filename": document.filename,
            "file_path": document.file_path,
            "file_hash": document.file_hash,
            "state": document.state.value,
            "current_stage": document.current_stage.value,
            "validation_status": document.validation_status.value,
            "uploaded_at": document.uploaded_at.isoformat(),
            "last_updated": document.last_updated.isoformat(),
            "stage_history": document.stage_history,
            "error_log": document.error_log,
            "decision_tree_path": document.decision_tree_path,
            "knowledge_graph_path": document.knowledge_graph_path,
            "raw_text_length": len(document.raw_text or ""),
        }
        
        # Ajouter les résultats d'extraction si présents
        if document.extraction_result:
            data["extraction"] = {
                "product_name": document.extraction_result.product_name,
                "product_code": document.extraction_result.product_code,
                "insurer": document.extraction_result.insurer,
                "confidence": document.extraction_result.extraction_confidence,
                "extracted_count": len(document.extraction_result.extracted_info),
                "missing_count": len(document.extraction_result.missing_info),
            }
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        return str(path)
    
    def load_document(self, doc_id: str) -> Optional[PipelineDocument]:
        """Charge un document sauvegardé"""
        path = Path(self.config.documents_path) / f"{doc_id}.json"
        
        if not path.exists():
            return None
        
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        document = PipelineDocument(
            doc_id=data["doc_id"],
            filename=data["filename"],
            file_path=data["file_path"],
            file_hash=data.get("file_hash", ""),
            state=DocumentState(data["state"]),
            current_stage=ProcessingStage(data["current_stage"]),
            validation_status=ValidationStatus(data["validation_status"]),
            stage_history=data.get("stage_history", []),
            error_log=data.get("error_log", []),
            decision_tree_path=data.get("decision_tree_path"),
            knowledge_graph_path=data.get("knowledge_graph_path"),
        )
        
        self._documents[doc_id] = document
        return document
    
    def resume(self, doc_id: str) -> PipelineDocument:
        """Reprend le traitement d'un document"""
        document = self.load_document(doc_id)
        if not document:
            raise ValueError(f"Document non trouvé: {doc_id}")
        
        logger.info(f"🔄 Reprise du traitement: {doc_id} (étape: {document.current_stage.value})")
        return self.process(document)
    
    def get_status(self, doc_id: str) -> dict:
        """Retourne le statut d'un document"""
        document = self._documents.get(doc_id)
        if not document:
            document = self.load_document(doc_id)
        
        if not document:
            return {"error": "Document non trouvé"}
        
        run = self._runs.get(f"run_{doc_id}")
        
        return {
            "doc_id": doc_id,
            "filename": document.filename,
            "state": document.state.value,
            "current_stage": document.current_stage.value,
            "validation_status": document.validation_status.value,
            "stages_completed": run.stages_completed if run else [],
            "result": run.result if run else "unknown",
            "decision_tree_path": document.decision_tree_path,
            "knowledge_graph_path": document.knowledge_graph_path,
        }
    
    def list_documents(self, state: Optional[DocumentState] = None) -> list[dict]:
        """Liste tous les documents"""
        documents = []
        
        for path in Path(self.config.documents_path).glob("*.json"):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            if state and data.get("state") != state.value:
                continue
            
            documents.append({
                "doc_id": data["doc_id"],
                "filename": data["filename"],
                "state": data["state"],
                "current_stage": data["current_stage"],
                "last_updated": data["last_updated"],
            })
        
        return sorted(documents, key=lambda x: x["last_updated"], reverse=True)
    
    def add_document_to_existing_kg(
        self,
        document: PipelineDocument,
        existing_kg_path: str,
    ) -> dict:
        """
        Ajoute un document à un Knowledge Graph existant avec vérification de cohérence.
        
        Args:
            document: Le document à ajouter
            existing_kg_path: Chemin vers le KG existant
            
        Returns:
            Résultat de l'opération avec éventuels conflits
        """
        # Vérifier la cohérence avant ajout
        check_result = self.coherence_checker.check_new_document(document, existing_kg_path)
        
        if not check_result.get("can_add_safely"):
            logger.warning("⚠️ Des conflits ont été détectés")
            return {
                "success": False,
                "reason": "Conflits détectés",
                "conflicts": check_result.get("issues", []),
                "action_required": "Résoudre les conflits avant ajout",
            }
        
        # Mettre à jour le KG generator pour fusionner
        self.kg_generator.config.merge_with_existing = True
        self.kg_generator.config.existing_kg_path = existing_kg_path
        
        # Régénérer le KG avec fusion
        document = self.kg_generator.process(document)
        
        return {
            "success": True,
            "new_kg_path": document.knowledge_graph_path,
            "issues_found": check_result.get("issues", []),
            "updates_applied": check_result.get("updates_needed", []),
        }


def create_pipeline(
    gemini_api_key: str = "",
    data_path: str = "./data",
    skip_validation: bool = False,
) -> PipelineOrchestrator:
    """
    Factory pour créer un pipeline configuré.
    
    Args:
        gemini_api_key: Clé API Gemini
        data_path: Chemin de stockage
        skip_validation: Passer la validation humaine
        
    Returns:
        Pipeline configuré
    """
    config = PipelineConfig(
        gemini_api_key=gemini_api_key,
        data_path=data_path,
        documents_path=f"{data_path}/documents",
        trees_path=f"{data_path}/decision_trees",
        kg_path=f"{data_path}/knowledge_graphs",
        reports_path=f"{data_path}/reports",
        skip_human_validation=skip_validation,
    )
    
    return PipelineOrchestrator(config)
