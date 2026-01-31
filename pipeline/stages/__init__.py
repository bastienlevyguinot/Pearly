"""
Stages du pipeline d'ingestion.

Chaque stage est une étape du pipeline qui peut être exécutée indépendamment.
"""

from .ocr_extraction import OCRExtractionStage
from .ai_analysis import AIAnalysisStage
from .human_validation import HumanValidationStage

# Docling extraction (optionnel, préféré si disponible)
try:
    from .docling_extraction import DoclingExtractionStage, DoclingConfig
    DOCLING_AVAILABLE = True
except ImportError:
    DOCLING_AVAILABLE = False
    DoclingExtractionStage = None
    DoclingConfig = None

__all__ = [
    "OCRExtractionStage",
    "AIAnalysisStage", 
    "HumanValidationStage",
    "DoclingExtractionStage",
    "DoclingConfig",
    "DOCLING_AVAILABLE",
]