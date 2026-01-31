"""
Stage d'extraction Docling - Extraction avancée de documents avec Docling.

Ce module utilise Docling (IBM) pour une extraction de haute qualité:
- Extraction native de PDF avec structure préservée
- OCR avancé intégré (RapidOCR, macOS Vision, etc.)
- Détection de tableaux et figures
- Export structuré en Markdown
- Compatible avec l'analyse IA Gemini
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Any

from ..models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
)

logger = logging.getLogger(__name__)


@dataclass
class DoclingConfig:
    """Configuration pour l'extraction Docling"""
    use_ocr: bool = True                    # Activer OCR si nécessaire
    ocr_engine: str = "auto"                # "auto", "rapidocr", "ocrmac", "tesseract"
    detect_tables: bool = True              # Détecter et structurer les tableaux
    detect_pictures: bool = True            # Détecter les images/figures
    export_format: str = "markdown"         # "markdown", "text", "json"
    min_text_length: int = 100              # Longueur min pour extraction réussie
    images_scale: float = 1.5               # Échelle pour rendu images (OCR)
    max_pages: int = 100                    # Limite de pages
    fallback_to_legacy: bool = True         # Fallback sur pypdf si Docling échoue


@dataclass 
class DoclingExtractionMetadata:
    """Métadonnées enrichies de l'extraction Docling"""
    total_pages: int = 0
    pages_with_text: int = 0
    pages_needing_ocr: int = 0
    extraction_method: str = ""             # "docling", "docling+ocr", "legacy"
    detected_language: str = ""
    tables_count: int = 0
    figures_count: int = 0
    sections_count: int = 0
    sections_found: list[str] = field(default_factory=list)
    processing_time_ms: int = 0
    docling_version: str = ""
    export_format: str = "markdown"


class DoclingExtractionStage:
    """
    Stage d'extraction utilisant Docling pour une extraction de haute qualité.
    
    Fonctionnalités:
    - Conversion PDF → DoclingDocument → Markdown/Text
    - OCR intégré avec plusieurs backends (RapidOCR, macOS Vision)
    - Détection automatique de tableaux
    - Structure préservée (sections, titres, listes)
    - Export optimisé pour analyse IA
    """
    
    def __init__(self, config: Optional[DoclingConfig] = None):
        self.config = config or DoclingConfig()
        self._docling_available = False
        self._pypdf_available = False
        self._check_dependencies()
    
    def _check_dependencies(self) -> None:
        """Vérifie les dépendances disponibles"""
        try:
            from docling.document_converter import DocumentConverter
            self._docling_available = True
            logger.info("✅ Docling disponible pour extraction avancée")
        except ImportError:
            logger.warning("⚠️ Docling non disponible, fallback sur pypdf")
        
        try:
            import pypdf
            self._pypdf_available = True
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
        
        document.advance_stage(ProcessingStage.OCR_EXTRACTION, "Début extraction Docling")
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
            elif suffix in [".docx"]:
                text, metadata = self._extract_from_docx(file_path)
            elif suffix in [".png", ".jpg", ".jpeg", ".tiff", ".bmp"]:
                text, metadata = self._extract_from_image(file_path)
            else:
                raise ValueError(f"Type de fichier non supporté: {suffix}")
            
            # Post-traitement du texte
            text = self._clean_text(text)
            
            # Détecter les sections
            if metadata.sections_count == 0:
                sections = self._detect_sections(text)
                metadata.sections_found = sections
                metadata.sections_count = len(sections)
            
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
            
            # Log des statistiques
            logger.info(
                f"📄 Extraction: {len(text)} chars, {metadata.total_pages} pages, "
                f"{metadata.tables_count} tableaux, méthode: {metadata.extraction_method}"
            )
            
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
    
    def _extract_from_pdf(self, file_path: Path) -> tuple[str, DoclingExtractionMetadata]:
        """Extrait le texte d'un PDF avec Docling"""
        metadata = DoclingExtractionMetadata()
        
        # Essayer Docling d'abord
        if self._docling_available:
            try:
                return self._extract_with_docling(file_path, metadata)
            except Exception as e:
                logger.warning(f"⚠️ Docling échoué: {e}, fallback sur pypdf")
                if not self.config.fallback_to_legacy:
                    raise
        
        # Fallback sur pypdf
        if self._pypdf_available:
            return self._extract_with_pypdf(file_path, metadata)
        
        raise ImportError("Aucun extracteur PDF disponible (docling ou pypdf)")
    
    def _extract_with_docling(
        self, 
        file_path: Path, 
        metadata: DoclingExtractionMetadata
    ) -> tuple[str, DoclingExtractionMetadata]:
        """Extraction avec Docling"""
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        
        # Configuration du pipeline Docling
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = self.config.use_ocr
        pipeline_options.do_table_structure = self.config.detect_tables
        pipeline_options.images_scale = self.config.images_scale
        
        # Créer le convertisseur
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )
        
        # Convertir le document
        result = converter.convert(str(file_path))
        doc = result.document
        
        # Extraire les métadonnées
        metadata.total_pages = len(doc.pages) if hasattr(doc, 'pages') else 1
        metadata.extraction_method = "docling"
        
        # Compter les tableaux
        if hasattr(doc, 'tables'):
            metadata.tables_count = len(doc.tables)
        
        # Compter les figures
        if hasattr(doc, 'pictures'):
            metadata.figures_count = len(doc.pictures)
        
        # Exporter selon le format configuré
        if self.config.export_format == "markdown":
            text = doc.export_to_markdown()
            metadata.export_format = "markdown"
        else:
            # Export texte simple
            text = doc.export_to_text() if hasattr(doc, 'export_to_text') else doc.export_to_markdown()
            metadata.export_format = "text"
        
        # Extraire les sections depuis le document Docling
        if hasattr(doc, 'iterate_items'):
            sections = []
            for item, level in doc.iterate_items():
                if hasattr(item, 'label') and 'heading' in str(item.label).lower():
                    if hasattr(item, 'text'):
                        sections.append(item.text[:100])
            metadata.sections_found = sections[:50]
            metadata.sections_count = len(sections)
        
        metadata.pages_with_text = metadata.total_pages
        
        try:
            import docling
            metadata.docling_version = getattr(docling, '__version__', 'unknown')
        except:
            pass
        
        return text, metadata
    
    def _extract_with_pypdf(
        self, 
        file_path: Path, 
        metadata: DoclingExtractionMetadata
    ) -> tuple[str, DoclingExtractionMetadata]:
        """Fallback: extraction avec pypdf"""
        from pypdf import PdfReader
        
        reader = PdfReader(str(file_path))
        metadata.total_pages = len(reader.pages)
        metadata.extraction_method = "legacy_pypdf"
        
        all_text = []
        pages_with_text = 0
        
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            
            if len(page_text.strip()) > 20:
                all_text.append(f"## Page {i+1}\n\n{page_text}")
                pages_with_text += 1
        
        metadata.pages_with_text = pages_with_text
        metadata.export_format = "markdown"
        
        return "\n\n".join(all_text), metadata
    
    def _extract_from_txt(self, file_path: Path) -> tuple[str, DoclingExtractionMetadata]:
        """Extrait le texte d'un fichier texte"""
        metadata = DoclingExtractionMetadata()
        metadata.extraction_method = "native"
        metadata.total_pages = 1
        metadata.pages_with_text = 1
        metadata.export_format = "text"
        
        # Essayer différents encodages
        encodings = ["utf-8", "latin-1", "cp1252", "iso-8859-1"]
        text = ""
        
        for encoding in encodings:
            try:
                with open(file_path, "r", encoding=encoding) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue
        
        return text, metadata
    
    def _extract_from_docx(self, file_path: Path) -> tuple[str, DoclingExtractionMetadata]:
        """Extrait le texte d'un fichier Word avec Docling"""
        metadata = DoclingExtractionMetadata()
        
        if self._docling_available:
            try:
                from docling.document_converter import DocumentConverter
                
                converter = DocumentConverter()
                result = converter.convert(str(file_path))
                doc = result.document
                
                metadata.extraction_method = "docling"
                metadata.total_pages = 1
                metadata.pages_with_text = 1
                
                text = doc.export_to_markdown()
                return text, metadata
            except Exception as e:
                logger.warning(f"Docling échoué pour DOCX: {e}")
        
        # Fallback simple
        try:
            from docx import Document
            doc = Document(str(file_path))
            text = "\n\n".join([p.text for p in doc.paragraphs if p.text.strip()])
            metadata.extraction_method = "python-docx"
            metadata.total_pages = 1
            metadata.pages_with_text = 1
            return text, metadata
        except ImportError:
            raise ImportError("python-docx requis pour les fichiers .docx")
    
    def _extract_from_image(self, file_path: Path) -> tuple[str, DoclingExtractionMetadata]:
        """Extrait le texte d'une image avec Docling ou OCR"""
        metadata = DoclingExtractionMetadata()
        metadata.total_pages = 1
        metadata.pages_needing_ocr = 1
        metadata.export_format = "text"
        
        if self._docling_available:
            try:
                from docling.document_converter import DocumentConverter
                from docling.datamodel.base_models import InputFormat
                from docling.datamodel.pipeline_options import PdfPipelineOptions
                
                pipeline_options = PdfPipelineOptions()
                pipeline_options.do_ocr = True
                pipeline_options.images_scale = self.config.images_scale
                
                converter = DocumentConverter(
                    allowed_formats=[InputFormat.IMAGE]
                )
                
                result = converter.convert(str(file_path))
                text = result.document.export_to_markdown()
                
                metadata.extraction_method = "docling_ocr"
                metadata.pages_with_text = 1 if text.strip() else 0
                
                return text, metadata
            except Exception as e:
                logger.warning(f"Docling OCR échoué: {e}")
        
        # Fallback sur pytesseract
        try:
            import pytesseract
            from PIL import Image
            
            image = Image.open(file_path)
            text = pytesseract.image_to_string(image, lang="fra")
            
            metadata.extraction_method = "tesseract"
            metadata.pages_with_text = 1 if text.strip() else 0
            
            return text, metadata
        except ImportError:
            raise ImportError("pytesseract ou Docling requis pour les images")
    
    def _clean_text(self, text: str) -> str:
        """Nettoie le texte extrait"""
        # Supprimer les caractères de contrôle sauf newline/tab
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
        
        # Normaliser les espaces multiples
        text = re.sub(r' +', ' ', text)
        
        # Normaliser les sauts de ligne multiples
        text = re.sub(r'\n{4,}', '\n\n\n', text)
        
        # Supprimer les espaces en fin de ligne
        text = re.sub(r' +\n', '\n', text)
        
        return text.strip()
    
    def _detect_sections(self, text: str) -> list[str]:
        """Détecte les sections/titres dans le texte"""
        sections = []
        
        # Patterns pour les titres (Markdown + formats standards)
        patterns = [
            r'^#+\s+(.+)$',                      # Titres Markdown
            r'^(?:Article|ARTICLE)\s+\d+',       # Articles numérotés
            r'^\d+\.[\d.]*\s+[A-ZÉÈÀÙ]',         # Sections numérotées
            r'^[IVXLC]+\.\s+[A-ZÉÈÀÙ]',          # Numérotation romaine
            r'^[A-ZÉÈÀÙ][A-ZÉÈÀÙ\s]{5,}$',       # Titres en majuscules
            r'^\*\*[A-ZÉÈÀÙ]',                   # Gras Markdown en majuscules
        ]
        
        for line in text.split('\n'):
            line = line.strip()
            if not line:
                continue
            for pattern in patterns:
                if re.match(pattern, line):
                    # Nettoyer le titre
                    title = re.sub(r'^#+\s*', '', line)
                    title = re.sub(r'^\*+\s*', '', title)
                    title = title.rstrip('*').strip()
                    if title and len(title) > 3:
                        sections.append(title[:100])
                    break
        
        return sections[:50]


# Factory function pour créer le bon extracteur
def create_extraction_stage(
    use_docling: bool = True,
    config: Optional[DoclingConfig] = None
) -> DoclingExtractionStage:
    """
    Crée un stage d'extraction.
    
    Args:
        use_docling: Utiliser Docling (recommandé)
        config: Configuration optionnelle
        
    Returns:
        Stage d'extraction configuré
    """
    return DoclingExtractionStage(config)
