"""
Stage d'extraction OCR - Extraction du texte des documents PDF.

Ce module gère:
- L'extraction de texte via pypdf (natif)
- L'OCR via pytesseract pour les images/scans
- La détection automatique du type de contenu
- La structuration basique du texte extrait
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
)


@dataclass
class ExtractionConfig:
    """Configuration pour l'extraction"""
    use_ocr: bool = True            # Utiliser OCR si texte vide
    ocr_language: str = "fra"       # Langue pour Tesseract
    min_text_length: int = 100      # Longueur min pour considérer extraction réussie
    detect_tables: bool = True       # Détecter les tableaux
    detect_sections: bool = True     # Détecter les sections/titres


@dataclass
class ExtractionMetadata:
    """Métadonnées de l'extraction"""
    total_pages: int = 0
    pages_with_text: int = 0
    pages_needing_ocr: int = 0
    extraction_method: str = ""     # "native", "ocr", "mixed"
    detected_language: str = ""
    has_tables: bool = False
    sections_found: list[str] = None
    processing_time_ms: int = 0


class OCRExtractionStage:
    """
    Stage d'extraction de texte depuis des documents PDF.
    
    Fonctionnalités:
    - Extraction native du texte PDF
    - Fallback OCR pour les pages images
    - Détection de la structure (sections, tableaux)
    - Calcul du hash pour déduplication
    """
    
    def __init__(self, config: Optional[ExtractionConfig] = None):
        self.config = config or ExtractionConfig()
        self._pypdf_available = False
        self._tesseract_available = False
        self._check_dependencies()
    
    def _check_dependencies(self) -> None:
        """Vérifie les dépendances disponibles"""
        try:
            import pypdf
            self._pypdf_available = True
        except ImportError:
            pass
        
        try:
            import pytesseract
            self._tesseract_available = True
        except ImportError:
            pass
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Exécute l'extraction sur un document.
        
        Args:
            document: Le document à traiter
            
        Returns:
            Le document avec le texte extrait
        """
        start_time = datetime.now()
        
        document.advance_stage(ProcessingStage.OCR_EXTRACTION, "Début extraction")
        document.state = DocumentState.PROCESSING
        
        try:
            file_path = Path(document.file_path)
            
            # Vérifier que le fichier existe
            if not file_path.exists():
                raise FileNotFoundError(f"Fichier non trouvé: {file_path}")
            
            # Calculer le hash du fichier
            document.file_hash = self._compute_file_hash(file_path)
            
            # Extraire le texte selon le type de fichier
            suffix = file_path.suffix.lower()
            
            if suffix == ".pdf":
                text, metadata = self._extract_from_pdf(file_path)
            elif suffix == ".txt":
                text, metadata = self._extract_from_txt(file_path)
            elif suffix in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
                text, metadata = self._extract_from_image(file_path)
            else:
                raise ValueError(f"Type de fichier non supporté: {suffix}")
            
            # Post-traitement du texte
            text = self._clean_text(text)
            
            # Détecter les sections si configuré
            if self.config.detect_sections:
                sections = self._detect_sections(text)
                if metadata.sections_found is None:
                    metadata.sections_found = sections
            
            # Vérifier la qualité de l'extraction
            if len(text) < self.config.min_text_length:
                document.log_error(
                    ProcessingStage.OCR_EXTRACTION,
                    "Texte extrait trop court",
                    {"length": len(text), "min_required": self.config.min_text_length}
                )
            
            # Stocker les résultats
            document.raw_text = text
            
            # Calculer le temps de traitement
            processing_time = (datetime.now() - start_time).total_seconds() * 1000
            metadata.processing_time_ms = int(processing_time)
            
            # Avancer à l'étape suivante
            document.advance_stage(
                ProcessingStage.AI_ANALYSIS,
                f"Extraction terminée: {len(text)} caractères, {metadata.total_pages} pages"
            )
            
            return document
            
        except Exception as e:
            document.log_error(
                ProcessingStage.OCR_EXTRACTION,
                str(e),
                {"file_path": document.file_path}
            )
            raise
    
    def _compute_file_hash(self, file_path: Path) -> str:
        """Calcule le hash SHA256 du fichier"""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256.update(chunk)
        return sha256.hexdigest()
    
    def _extract_from_pdf(self, file_path: Path) -> tuple[str, ExtractionMetadata]:
        """Extrait le texte d'un PDF"""
        metadata = ExtractionMetadata()
        
        if not self._pypdf_available:
            raise ImportError("pypdf n'est pas installé. Installez-le avec: pip install pypdf")
        
        from pypdf import PdfReader
        
        reader = PdfReader(str(file_path))
        metadata.total_pages = len(reader.pages)
        
        all_text = []
        pages_with_text = 0
        pages_needing_ocr = 0
        
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            
            if len(page_text.strip()) > 20:
                all_text.append(f"=== PAGE {i+1} ===\n{page_text}")
                pages_with_text += 1
            elif self.config.use_ocr and self._tesseract_available:
                # Page semble être une image, tenter OCR
                ocr_text = self._ocr_pdf_page(file_path, i)
                if ocr_text:
                    all_text.append(f"=== PAGE {i+1} (OCR) ===\n{ocr_text}")
                    pages_needing_ocr += 1
        
        metadata.pages_with_text = pages_with_text
        metadata.pages_needing_ocr = pages_needing_ocr
        
        if pages_needing_ocr > 0 and pages_with_text > 0:
            metadata.extraction_method = "mixed"
        elif pages_needing_ocr > 0:
            metadata.extraction_method = "ocr"
        else:
            metadata.extraction_method = "native"
        
        return "\n\n".join(all_text), metadata
    
    def _ocr_pdf_page(self, file_path: Path, page_num: int) -> str:
        """Effectue l'OCR sur une page PDF spécifique"""
        try:
            import pytesseract
            from pdf2image import convert_from_path
            
            images = convert_from_path(
                str(file_path),
                first_page=page_num + 1,
                last_page=page_num + 1
            )
            
            if images:
                return pytesseract.image_to_string(
                    images[0],
                    lang=self.config.ocr_language
                )
        except Exception:
            pass
        
        return ""
    
    def _extract_from_txt(self, file_path: Path) -> tuple[str, ExtractionMetadata]:
        """Extrait le texte d'un fichier texte"""
        metadata = ExtractionMetadata()
        metadata.extraction_method = "native"
        metadata.total_pages = 1
        metadata.pages_with_text = 1
        
        # Essayer différents encodages
        encodings = ["utf-8", "latin-1", "cp1252"]
        text = ""
        
        for encoding in encodings:
            try:
                with open(file_path, "r", encoding=encoding) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue
        
        return text, metadata
    
    def _extract_from_image(self, file_path: Path) -> tuple[str, ExtractionMetadata]:
        """Extrait le texte d'une image via OCR"""
        metadata = ExtractionMetadata()
        metadata.extraction_method = "ocr"
        metadata.total_pages = 1
        metadata.pages_needing_ocr = 1
        
        if not self._tesseract_available:
            raise ImportError(
                "pytesseract n'est pas installé. "
                "Installez-le avec: pip install pytesseract"
            )
        
        import pytesseract
        from PIL import Image
        
        image = Image.open(file_path)
        text = pytesseract.image_to_string(image, lang=self.config.ocr_language)
        
        metadata.pages_with_text = 1 if text.strip() else 0
        
        return text, metadata
    
    def _clean_text(self, text: str) -> str:
        """Nettoie le texte extrait"""
        # Supprimer les caractères de contrôle sauf newline/tab
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
        
        # Normaliser les espaces multiples
        text = re.sub(r' +', ' ', text)
        
        # Normaliser les sauts de ligne multiples
        text = re.sub(r'\n{3,}', '\n\n', text)
        
        # Supprimer les espaces en fin de ligne
        text = re.sub(r' +\n', '\n', text)
        
        return text.strip()
    
    def _detect_sections(self, text: str) -> list[str]:
        """Détecte les sections/titres dans le texte"""
        sections = []
        
        # Pattern pour les titres numérotés (1., 1.1, Article 1, etc.)
        patterns = [
            r'^(?:Article|ARTICLE)\s+\d+',
            r'^\d+\.[\d.]*\s+[A-ZÉÈÀÙ]',
            r'^[IVXLC]+\.\s+[A-ZÉÈÀÙ]',
            r'^[A-ZÉÈÀÙ][A-ZÉÈÀÙ\s]{2,}$',  # Titres en majuscules
        ]
        
        for line in text.split('\n'):
            line = line.strip()
            for pattern in patterns:
                if re.match(pattern, line):
                    sections.append(line[:100])  # Limiter la longueur
                    break
        
        return sections[:50]  # Limiter le nombre de sections


def extract_document(
    file_path: str,
    config: Optional[ExtractionConfig] = None
) -> PipelineDocument:
    """
    Fonction utilitaire pour extraire un document.
    
    Args:
        file_path: Chemin vers le fichier
        config: Configuration d'extraction optionnelle
        
    Returns:
        PipelineDocument avec le texte extrait
    """
    document = PipelineDocument(
        filename=Path(file_path).name,
        file_path=str(Path(file_path).absolute()),
    )
    
    stage = OCRExtractionStage(config)
    return stage.process(document)
