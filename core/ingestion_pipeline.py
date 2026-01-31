"""
Pipeline d'ingestion des contrats d'assurance.

Ce module orchestre le flux complet:
1. Upload/réception du document
2. OCR / Extraction texte
3. Extraction intelligente (LLM)
4. Validation humaine
5. Génération des règles
6. Indexation dans le Knowledge Graph
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional, Protocol
from uuid import uuid4

from .models import (
    ClauseType,
    ConfidenceLevel,
    Contract,
    DecisionRule,
    DocumentType,
    Exclusion,
    ExtractedClause,
    Guarantee,
    PricingRule,
    ProcessingStatus,
    SourceDocument,
    ValidationTask,
)

logger = logging.getLogger(__name__)


# =============================================================================
# INTERFACES / PROTOCOLS
# =============================================================================

class OCRProvider(Protocol):
    """Interface pour les providers OCR"""
    def extract_text(self, file_path: str) -> tuple[str, dict[str, Any]]:
        """Extrait le texte d'un fichier. Retourne (texte, metadata)."""
        ...


class LLMProvider(Protocol):
    """Interface pour les providers LLM"""
    def extract_clauses(self, text: str, doc_type: DocumentType) -> list[dict[str, Any]]:
        """Extrait les clauses structurées d'un texte."""
        ...
    
    def generate_rules(self, clause: ExtractedClause) -> list[dict[str, Any]]:
        """Génère des règles de décision à partir d'une clause."""
        ...


class StorageProvider(Protocol):
    """Interface pour le stockage"""
    def save_document(self, doc: SourceDocument) -> str:
        ...
    
    def save_clause(self, clause: ExtractedClause) -> str:
        ...
    
    def get_document(self, doc_id: str) -> Optional[SourceDocument]:
        ...


# =============================================================================
# PIPELINE STEPS
# =============================================================================

@dataclass
class PipelineContext:
    """Contexte partagé entre les étapes du pipeline"""
    doc_id: str
    file_path: str
    doc_type: DocumentType
    product_name: str = ""
    product_code: str = ""
    insurer: str = ""
    
    # Données accumulées
    raw_text: str = ""
    extracted_clauses: list[ExtractedClause] = None
    guarantees: list[Guarantee] = None
    exclusions: list[Exclusion] = None
    pricing_rules: list[PricingRule] = None
    decision_rules: list[DecisionRule] = None
    
    # État
    status: ProcessingStatus = ProcessingStatus.PENDING
    errors: list[str] = None
    warnings: list[str] = None
    metadata: dict[str, Any] = None
    
    def __post_init__(self):
        self.extracted_clauses = self.extracted_clauses or []
        self.guarantees = self.guarantees or []
        self.exclusions = self.exclusions or []
        self.pricing_rules = self.pricing_rules or []
        self.decision_rules = self.decision_rules or []
        self.errors = self.errors or []
        self.warnings = self.warnings or []
        self.metadata = self.metadata or {}


class PipelineStep(ABC):
    """Étape abstraite du pipeline"""
    
    @property
    @abstractmethod
    def name(self) -> str:
        pass
    
    @abstractmethod
    def execute(self, context: PipelineContext) -> PipelineContext:
        pass
    
    def validate(self, context: PipelineContext) -> bool:
        """Vérifie que le contexte est valide pour cette étape."""
        return True


# =============================================================================
# STEP 1: OCR / TEXT EXTRACTION
# =============================================================================

class TextExtractionStep(PipelineStep):
    """Étape d'extraction de texte (OCR pour images, parsing pour PDF)"""
    
    name = "text_extraction"
    
    def __init__(self, ocr_provider: Optional[OCRProvider] = None):
        self.ocr_provider = ocr_provider
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        logger.info(f"[{self.name}] Processing: {context.file_path}")
        
        file_path = Path(context.file_path)
        
        if not file_path.exists():
            context.errors.append(f"File not found: {context.file_path}")
            context.status = ProcessingStatus.ERROR
            return context
        
        # Détection du type de fichier et extraction
        suffix = file_path.suffix.lower()
        
        try:
            if suffix == ".txt":
                context.raw_text = file_path.read_text(encoding="utf-8")
            elif suffix == ".pdf":
                context.raw_text = self._extract_pdf(file_path)
            elif suffix in [".png", ".jpg", ".jpeg", ".tiff"]:
                if self.ocr_provider:
                    context.raw_text, meta = self.ocr_provider.extract_text(str(file_path))
                    context.metadata.update(meta)
                else:
                    context.errors.append("OCR provider required for image files")
                    context.status = ProcessingStatus.ERROR
                    return context
            elif suffix == ".json":
                # JSON pré-parsé (ex: sortie d'un autre système)
                data = json.loads(file_path.read_text(encoding="utf-8"))
                context.raw_text = data.get("text", "")
                context.metadata["pre_parsed"] = data
            else:
                context.errors.append(f"Unsupported file type: {suffix}")
                context.status = ProcessingStatus.ERROR
                return context
            
            context.status = ProcessingStatus.OCR_DONE
            context.metadata["text_length"] = len(context.raw_text)
            context.metadata["extraction_method"] = suffix
            logger.info(f"[{self.name}] Extracted {len(context.raw_text)} chars")
            
        except Exception as e:
            context.errors.append(f"Extraction error: {str(e)}")
            context.status = ProcessingStatus.ERROR
            logger.error(f"[{self.name}] Error: {e}")
        
        return context
    
    def _extract_pdf(self, path: Path) -> str:
        """Extraction texte depuis PDF via pypdf"""
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            parts = []
            for i, page in enumerate(reader.pages, start=1):
                text = page.extract_text() or ""
                parts.append(f"\n\n--- PAGE {i} ---\n{text}")
            return "".join(parts).strip()
        except ImportError:
            raise ImportError("pypdf is required for PDF extraction. Install with: pip install pypdf")


# =============================================================================
# STEP 2: LLM CLAUSE EXTRACTION
# =============================================================================

class LLMExtractionStep(PipelineStep):
    """Extraction intelligente des clauses via LLM"""
    
    name = "llm_extraction"
    
    def __init__(self, llm_provider: Optional[LLMProvider] = None):
        self.llm_provider = llm_provider
    
    def validate(self, context: PipelineContext) -> bool:
        return bool(context.raw_text) and context.status == ProcessingStatus.OCR_DONE
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        logger.info(f"[{self.name}] Extracting clauses from document")
        
        if not self.validate(context):
            context.errors.append("Invalid context for LLM extraction")
            return context
        
        try:
            if self.llm_provider:
                # Utilisation du provider LLM configuré
                raw_clauses = self.llm_provider.extract_clauses(
                    context.raw_text, 
                    context.doc_type
                )
            else:
                # Fallback: extraction heuristique simple
                raw_clauses = self._heuristic_extraction(context)
            
            # Conversion en objets ExtractedClause
            for raw in raw_clauses:
                clause = ExtractedClause(
                    doc_id=context.doc_id,
                    clause_type=ClauseType(raw.get("type", "other")),
                    title=raw.get("title", ""),
                    content=raw.get("content", ""),
                    structured_data=raw.get("structured_data", {}),
                    page_number=raw.get("page_number"),
                    section_ref=raw.get("section_ref", ""),
                    confidence=raw.get("confidence", 0.5),
                    confidence_level=self._confidence_level(raw.get("confidence", 0.5)),
                    extraction_model=raw.get("model", "heuristic"),
                )
                context.extracted_clauses.append(clause)
                
                # Catégorisation: garanties, exclusions, pricing
                self._categorize_clause(context, clause)
            
            context.status = ProcessingStatus.EXTRACTED
            context.metadata["clauses_count"] = len(context.extracted_clauses)
            logger.info(f"[{self.name}] Extracted {len(context.extracted_clauses)} clauses")
            
        except Exception as e:
            context.errors.append(f"LLM extraction error: {str(e)}")
            context.status = ProcessingStatus.ERROR
            logger.error(f"[{self.name}] Error: {e}")
        
        return context
    
    def _confidence_level(self, score: float) -> ConfidenceLevel:
        if score >= 0.9:
            return ConfidenceLevel.HIGH
        elif score >= 0.7:
            return ConfidenceLevel.MEDIUM
        return ConfidenceLevel.LOW
    
    def _categorize_clause(self, context: PipelineContext, clause: ExtractedClause) -> None:
        """Convertit une clause extraite en entités métier (Guarantee, Exclusion, etc.)"""
        
        if clause.clause_type == ClauseType.GUARANTEE:
            g = Guarantee(
                doc_id=context.doc_id,
                clause_id=clause.clause_id,
                name=clause.title,
                description=clause.content,
                coverage_amount=clause.structured_data.get("coverage_amount"),
                coverage_type=clause.structured_data.get("coverage_type", ""),
                conditions=clause.structured_data.get("conditions", []),
            )
            context.guarantees.append(g)
            
        elif clause.clause_type == ClauseType.EXCLUSION:
            e = Exclusion(
                doc_id=context.doc_id,
                clause_id=clause.clause_id,
                description=clause.content,
                category=clause.structured_data.get("category", ""),
                conditions=clause.structured_data.get("conditions", []),
            )
            context.exclusions.append(e)
    
    def _heuristic_extraction(self, context: PipelineContext) -> list[dict[str, Any]]:
        """Extraction heuristique basique (fallback sans LLM)"""
        import re
        
        clauses = []
        text = context.raw_text
        
        # Patterns de base pour détecter des clauses
        patterns = {
            "guarantee": [
                r"(?:garantie|couverture|prise en charge)[:\s]+([^\n]+)",
                r"(?:remboursement|indemnisation)[:\s]+([^\n]+)",
            ],
            "exclusion": [
                r"(?:exclusion|non couvert|exclu)[:\s]+([^\n]+)",
                r"(?:ne sont pas couverts?|n'est pas pris en charge)[:\s]*([^\n]+)",
            ],
            "franchise": [
                r"(?:franchise)[:\s]+([^\n]+)",
            ],
            "condition": [
                r"(?:condition|sous réserve)[:\s]+([^\n]+)",
            ],
        }
        
        for clause_type, regex_list in patterns.items():
            for regex in regex_list:
                for match in re.finditer(regex, text, re.IGNORECASE):
                    clauses.append({
                        "type": clause_type,
                        "title": f"Clause {clause_type}",
                        "content": match.group(1).strip(),
                        "confidence": 0.5,
                        "model": "heuristic_regex",
                    })
        
        return clauses


# =============================================================================
# STEP 3: VALIDATION HUMAINE
# =============================================================================

class HumanValidationStep(PipelineStep):
    """Gestion de la validation humaine"""
    
    name = "human_validation"
    
    def __init__(
        self,
        require_validation: bool = True,
        validation_threshold: float = 0.9,
        callback: Optional[Callable[[ValidationTask], None]] = None,
    ):
        self.require_validation = require_validation
        self.validation_threshold = validation_threshold
        self.callback = callback  # Pour notifier d'une tâche de validation
    
    def validate(self, context: PipelineContext) -> bool:
        return context.status == ProcessingStatus.EXTRACTED
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        logger.info(f"[{self.name}] Processing validation requirements")
        
        if not self.require_validation:
            # Auto-validation pour les clauses haute confiance
            for clause in context.extracted_clauses:
                if clause.confidence >= self.validation_threshold:
                    clause.validated = True
            context.status = ProcessingStatus.VALIDATED
            return context
        
        # Création des tâches de validation pour clauses basse confiance
        validation_tasks = []
        auto_validated = 0
        
        for clause in context.extracted_clauses:
            if clause.confidence >= self.validation_threshold:
                clause.validated = True
                auto_validated += 1
            else:
                task = ValidationTask(
                    entity_type="clause",
                    entity_id=clause.clause_id,
                    priority=1 if clause.confidence < 0.5 else 0,
                    original_data=asdict(clause),
                )
                validation_tasks.append(task)
                if self.callback:
                    self.callback(task)
        
        context.metadata["validation_tasks"] = len(validation_tasks)
        context.metadata["auto_validated"] = auto_validated
        
        # Si toutes les clauses sont validées automatiquement
        if not validation_tasks:
            context.status = ProcessingStatus.VALIDATED
        else:
            context.warnings.append(
                f"{len(validation_tasks)} clauses require human validation"
            )
        
        logger.info(
            f"[{self.name}] Auto-validated: {auto_validated}, "
            f"Pending: {len(validation_tasks)}"
        )
        
        return context


# =============================================================================
# STEP 4: RULE GENERATION
# =============================================================================

class RuleGenerationStep(PipelineStep):
    """Génération des règles de décision à partir des clauses validées"""
    
    name = "rule_generation"
    
    def __init__(self, llm_provider: Optional[LLMProvider] = None):
        self.llm_provider = llm_provider
    
    def validate(self, context: PipelineContext) -> bool:
        # On peut générer des règles même si toutes les clauses ne sont pas validées
        return context.status in [ProcessingStatus.EXTRACTED, ProcessingStatus.VALIDATED]
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        logger.info(f"[{self.name}] Generating decision rules")
        
        # Filtrer les clauses validées (ou toutes si validation désactivée)
        clauses_to_process = [
            c for c in context.extracted_clauses 
            if c.validated or c.confidence >= 0.7
        ]
        
        for clause in clauses_to_process:
            rules = self._generate_rules_for_clause(clause, context)
            context.decision_rules.extend(rules)
        
        context.metadata["rules_count"] = len(context.decision_rules)
        logger.info(f"[{self.name}] Generated {len(context.decision_rules)} rules")
        
        return context
    
    def _generate_rules_for_clause(
        self, 
        clause: ExtractedClause,
        context: PipelineContext,
    ) -> list[DecisionRule]:
        """Génère des règles de décision pour une clause"""
        
        rules = []
        
        if self.llm_provider:
            # Utilisation du LLM pour générer des règles structurées
            raw_rules = self.llm_provider.generate_rules(clause)
            for raw in raw_rules:
                rule = DecisionRule(
                    name=raw.get("name", f"Rule from {clause.clause_id}"),
                    description=raw.get("description", ""),
                    contract_id=context.product_code,
                    guarantee_id=raw.get("guarantee_id"),
                    conditions=raw.get("conditions", {}),
                    outcome=raw.get("outcome", "unknown"),
                    coverage_details=raw.get("coverage_details", {}),
                    source_clause_id=clause.clause_id,
                    source_text=clause.content,
                )
                rules.append(rule)
        else:
            # Génération heuristique basique
            rules.extend(self._heuristic_rule_generation(clause, context))
        
        return rules
    
    def _heuristic_rule_generation(
        self,
        clause: ExtractedClause,
        context: PipelineContext,
    ) -> list[DecisionRule]:
        """Génération heuristique de règles (sans LLM)"""
        
        rules = []
        
        if clause.clause_type == ClauseType.GUARANTEE:
            rule = DecisionRule(
                name=f"Guarantee: {clause.title}",
                description=f"Coverage rule from clause: {clause.section_ref}",
                contract_id=context.product_code,
                conditions={"guarantee_name": clause.title.lower()},
                outcome="covered",
                coverage_details=clause.structured_data,
                source_clause_id=clause.clause_id,
                source_text=clause.content,
            )
            rules.append(rule)
            
        elif clause.clause_type == ClauseType.EXCLUSION:
            rule = DecisionRule(
                name=f"Exclusion: {clause.title}",
                description=f"Exclusion rule from clause: {clause.section_ref}",
                contract_id=context.product_code,
                conditions={"exclusion_trigger": clause.structured_data.get("category", "")},
                outcome="not_covered",
                source_clause_id=clause.clause_id,
                source_text=clause.content,
            )
            rules.append(rule)
        
        return rules


# =============================================================================
# STEP 5: KNOWLEDGE GRAPH INDEXING
# =============================================================================

class KnowledgeGraphIndexingStep(PipelineStep):
    """Indexation dans le Knowledge Graph"""
    
    name = "kg_indexing"
    
    def __init__(self, knowledge_graph=None):
        self.knowledge_graph = knowledge_graph
    
    def execute(self, context: PipelineContext) -> PipelineContext:
        logger.info(f"[{self.name}] Indexing into Knowledge Graph")
        
        if not self.knowledge_graph:
            context.warnings.append("No Knowledge Graph configured, skipping indexing")
            return context
        
        try:
            # Création du contrat principal
            contract = Contract(
                product_name=context.product_name,
                product_code=context.product_code,
                insurer=context.insurer,
                source_docs=[context.doc_id],
                guarantees=[g.guarantee_id for g in context.guarantees],
            )
            
            # Indexation
            self.knowledge_graph.add_contract(contract)
            
            for guarantee in context.guarantees:
                self.knowledge_graph.add_guarantee(guarantee)
                self.knowledge_graph.link_contract_guarantee(
                    contract.contract_id, 
                    guarantee.guarantee_id
                )
            
            for exclusion in context.exclusions:
                self.knowledge_graph.add_exclusion(exclusion)
                self.knowledge_graph.link_contract_exclusion(
                    contract.contract_id,
                    exclusion.exclusion_id
                )
            
            for rule in context.decision_rules:
                self.knowledge_graph.add_rule(rule)
            
            context.status = ProcessingStatus.INDEXED
            context.metadata["contract_id"] = contract.contract_id
            
        except Exception as e:
            context.errors.append(f"Knowledge Graph indexing error: {str(e)}")
            logger.error(f"[{self.name}] Error: {e}")
        
        return context


# =============================================================================
# MAIN PIPELINE
# =============================================================================

class ContractIngestionPipeline:
    """
    Pipeline complet d'ingestion des contrats.
    
    Exemple d'utilisation:
    
    ```python
    pipeline = ContractIngestionPipeline()
    pipeline.add_step(TextExtractionStep())
    pipeline.add_step(LLMExtractionStep(llm_provider=my_llm))
    pipeline.add_step(HumanValidationStep(require_validation=False))
    pipeline.add_step(RuleGenerationStep())
    pipeline.add_step(KnowledgeGraphIndexingStep(kg=my_graph))
    
    result = pipeline.run(
        file_path="contrat.pdf",
        doc_type=DocumentType.CONDITIONS_GENERALES,
        product_name="Santé+ CCN52",
    )
    ```
    """
    
    def __init__(self, name: str = "default"):
        self.name = name
        self.steps: list[PipelineStep] = []
        self.hooks: dict[str, list[Callable]] = {
            "before_step": [],
            "after_step": [],
            "on_error": [],
            "on_complete": [],
        }
    
    def add_step(self, step: PipelineStep) -> "ContractIngestionPipeline":
        self.steps.append(step)
        return self
    
    def add_hook(self, event: str, callback: Callable) -> "ContractIngestionPipeline":
        if event in self.hooks:
            self.hooks[event].append(callback)
        return self
    
    def run(
        self,
        file_path: str,
        doc_type: DocumentType,
        product_name: str = "",
        product_code: str = "",
        insurer: str = "",
        **kwargs,
    ) -> PipelineContext:
        """Exécute le pipeline complet"""
        
        context = PipelineContext(
            doc_id=str(uuid4()),
            file_path=file_path,
            doc_type=doc_type,
            product_name=product_name,
            product_code=product_code,
            insurer=insurer,
        )
        context.metadata.update(kwargs)
        
        logger.info(f"[Pipeline:{self.name}] Starting ingestion for: {file_path}")
        
        for step in self.steps:
            # Before hooks
            for hook in self.hooks["before_step"]:
                hook(step, context)
            
            try:
                logger.info(f"[Pipeline:{self.name}] Executing step: {step.name}")
                context = step.execute(context)
                
                # After hooks
                for hook in self.hooks["after_step"]:
                    hook(step, context)
                
                # Stop on error
                if context.status == ProcessingStatus.ERROR:
                    logger.error(f"[Pipeline:{self.name}] Error in step {step.name}")
                    for hook in self.hooks["on_error"]:
                        hook(step, context)
                    break
                    
            except Exception as e:
                context.errors.append(f"Step {step.name} failed: {str(e)}")
                context.status = ProcessingStatus.ERROR
                logger.error(f"[Pipeline:{self.name}] Exception in {step.name}: {e}")
                for hook in self.hooks["on_error"]:
                    hook(step, context, e)
                break
        
        # Completion hooks
        for hook in self.hooks["on_complete"]:
            hook(context)
        
        logger.info(
            f"[Pipeline:{self.name}] Completed with status: {context.status.value}"
        )
        
        return context


# =============================================================================
# FACTORY FUNCTIONS
# =============================================================================

def create_default_pipeline(
    llm_provider: Optional[LLMProvider] = None,
    knowledge_graph=None,
    require_validation: bool = False,
) -> ContractIngestionPipeline:
    """
    Crée un pipeline d'ingestion avec configuration par défaut.
    
    Args:
        llm_provider: Provider LLM pour extraction intelligente
        knowledge_graph: Instance du Knowledge Graph
        require_validation: Si True, requiert validation humaine pour clauses basse confiance
    """
    pipeline = ContractIngestionPipeline("default_ingestion")
    
    pipeline.add_step(TextExtractionStep())
    pipeline.add_step(LLMExtractionStep(llm_provider=llm_provider))
    pipeline.add_step(HumanValidationStep(require_validation=require_validation))
    pipeline.add_step(RuleGenerationStep(llm_provider=llm_provider))
    
    if knowledge_graph:
        pipeline.add_step(KnowledgeGraphIndexingStep(knowledge_graph=knowledge_graph))
    
    return pipeline


def create_fast_pipeline() -> ContractIngestionPipeline:
    """Pipeline rapide sans LLM ni validation (pour tests/démo)"""
    pipeline = ContractIngestionPipeline("fast_ingestion")
    
    pipeline.add_step(TextExtractionStep())
    pipeline.add_step(LLMExtractionStep())  # Heuristic fallback
    pipeline.add_step(HumanValidationStep(require_validation=False, validation_threshold=0.0))
    pipeline.add_step(RuleGenerationStep())
    
    return pipeline
