"""
Service OCR - Extraction de texte depuis PDF

Utilise:
- pypdf pour l'extraction native
- pytesseract pour l'OCR des images
- pdf2image pour la conversion PDF -> images
"""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Tuple
import io

from src.infrastructure.database.supabase_client import db


@dataclass
class OCRConfig:
    """Configuration OCR"""
    use_ocr_fallback: bool = True
    ocr_language: str = "fra"
    min_text_length: int = 50
    dpi: int = 300


@dataclass
class PageExtraction:
    """Résultat d'extraction pour une page"""
    page_number: int
    text: str
    method: str  # "native" ou "ocr"
    confidence: float = 1.0
    has_tables: bool = False
    has_images: bool = False


@dataclass
class OCRResult:
    """Résultat complet d'extraction OCR"""
    success: bool
    full_text: str
    pages: List[PageExtraction]
    total_pages: int
    pages_with_text: int
    pages_needing_ocr: int
    extraction_method: str  # "native", "ocr", "mixed"
    file_hash: str
    processing_time_ms: int
    error: Optional[str] = None
    
    @property
    def average_confidence(self) -> float:
        """Calcule la confidence moyenne des pages"""
        if not self.pages:
            return 0.0
        return sum(p.confidence for p in self.pages) / len(self.pages)
    
    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "total_pages": self.total_pages,
            "pages_with_text": self.pages_with_text,
            "pages_needing_ocr": self.pages_needing_ocr,
            "extraction_method": self.extraction_method,
            "file_hash": self.file_hash,
            "processing_time_ms": self.processing_time_ms,
            "error": self.error,
            "text_length": len(self.full_text),
            "average_confidence": self.average_confidence
        }


class OCRService:
    """Service d'extraction OCR"""
    
    def __init__(self, config: Optional[OCRConfig] = None):
        self.config = config or OCRConfig()
        self._check_dependencies()
    
    def _check_dependencies(self):
        """Vérifie les dépendances disponibles"""
        self._pypdf_available = False
        self._tesseract_available = False
        self._pdf2image_available = False
        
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
        
        try:
            import pdf2image
            self._pdf2image_available = True
        except ImportError:
            pass
    
    async def extract_from_file(self, file_path: str) -> OCRResult:
        """Extrait le texte d'un fichier PDF"""
        start_time = datetime.now()
        
        path = Path(file_path)
        if not path.exists():
            return OCRResult(
                success=False,
                full_text="",
                pages=[],
                total_pages=0,
                pages_with_text=0,
                pages_needing_ocr=0,
                extraction_method="none",
                file_hash="",
                processing_time_ms=0,
                error=f"File not found: {file_path}"
            )
        
        # Lire le fichier
        with open(path, "rb") as f:
            content = f.read()
        
        return await self.extract_from_bytes(content, path.suffix.lower())
    
    async def extract_from_bytes(self, content: bytes, file_type: str = ".pdf") -> OCRResult:
        """Extrait le texte depuis des bytes"""
        start_time = datetime.now()
        
        try:
            if file_type in [".pdf", "pdf"]:
                result = await self._extract_from_pdf(content)
            elif file_type in [".txt", "txt"]:
                result = self._extract_from_txt(content)
            else:
                return OCRResult(
                    success=False,
                    full_text="",
                    pages=[],
                    total_pages=0,
                    pages_with_text=0,
                    pages_needing_ocr=0,
                    extraction_method="none",
                    file_hash="",
                    processing_time_ms=0,
                    error=f"Unsupported file type: {file_type}"
                )
            
            # Calcul du temps
            processing_time = int((datetime.now() - start_time).total_seconds() * 1000)
            result.processing_time_ms = processing_time
            
            return result
            
        except Exception as e:
            return OCRResult(
                success=False,
                full_text="",
                pages=[],
                total_pages=0,
                pages_with_text=0,
                pages_needing_ocr=0,
                extraction_method="none",
                file_hash="",
                processing_time_ms=int((datetime.now() - start_time).total_seconds() * 1000),
                error=str(e)
            )
    
    async def _extract_from_pdf(self, content: bytes) -> OCRResult:
        """Extraction depuis PDF"""
        if not self._pypdf_available:
            return OCRResult(
                success=False,
                full_text="",
                pages=[],
                total_pages=0,
                pages_with_text=0,
                pages_needing_ocr=0,
                extraction_method="none",
                file_hash="",
                processing_time_ms=0,
                error="pypdf not installed"
            )
        
        import pypdf
        
        pages: List[PageExtraction] = []
        pages_needing_ocr = 0
        
        reader = pypdf.PdfReader(io.BytesIO(content))
        total_pages = len(reader.pages)
        
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            text = self._clean_text(text)
            
            # Vérifier si on a assez de texte
            if len(text) < self.config.min_text_length:
                # Tenter OCR si disponible
                if self.config.use_ocr_fallback and self._tesseract_available and self._pdf2image_available:
                    ocr_text = await self._ocr_page(content, i)
                    if ocr_text:
                        pages.append(PageExtraction(
                            page_number=i + 1,
                            text=ocr_text,
                            method="ocr",
                            confidence=0.85
                        ))
                        pages_needing_ocr += 1
                        continue
                
                # Garder le texte natif même si court
                pages.append(PageExtraction(
                    page_number=i + 1,
                    text=text,
                    method="native",
                    confidence=1.0 if len(text) > 0 else 0.0
                ))
            else:
                pages.append(PageExtraction(
                    page_number=i + 1,
                    text=text,
                    method="native",
                    confidence=1.0
                ))
        
        # Assembler le texte complet
        full_text = "\n\n".join(
            f"--- Page {p.page_number} ---\n{p.text}" 
            for p in pages if p.text
        )
        
        # Déterminer la méthode
        if pages_needing_ocr == 0:
            method = "native"
        elif pages_needing_ocr == total_pages:
            method = "ocr"
        else:
            method = "mixed"
        
        return OCRResult(
            success=True,
            full_text=full_text,
            pages=pages,
            total_pages=total_pages,
            pages_with_text=sum(1 for p in pages if p.text),
            pages_needing_ocr=pages_needing_ocr,
            extraction_method=method,
            file_hash=hashlib.sha256(full_text.encode()).hexdigest(),
            processing_time_ms=0
        )
    
    async def _ocr_page(self, pdf_content: bytes, page_number: int) -> Optional[str]:
        """OCR une page spécifique"""
        try:
            from pdf2image import convert_from_bytes
            import pytesseract
            
            images = convert_from_bytes(
                pdf_content,
                first_page=page_number + 1,
                last_page=page_number + 1,
                dpi=self.config.dpi
            )
            
            if images:
                text = pytesseract.image_to_string(
                    images[0],
                    lang=self.config.ocr_language
                )
                return self._clean_text(text)
            
            return None
        except Exception:
            return None
    
    def _extract_from_txt(self, content: bytes) -> OCRResult:
        """Extraction depuis fichier texte"""
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        
        text = self._clean_text(text)
        
        return OCRResult(
            success=True,
            full_text=text,
            pages=[PageExtraction(
                page_number=1,
                text=text,
                method="native",
                confidence=1.0
            )],
            total_pages=1,
            pages_with_text=1,
            pages_needing_ocr=0,
            extraction_method="native",
            file_hash=hashlib.sha256(text.encode()).hexdigest(),
            processing_time_ms=0
        )
    
    def _clean_text(self, text: str) -> str:
        """Nettoie le texte extrait"""
        # Normaliser les espaces
        text = re.sub(r'\s+', ' ', text)
        # Normaliser les lignes
        text = re.sub(r'\n\s*\n', '\n\n', text)
        # Supprimer les caractères de contrôle
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', text)
        return text.strip()
    
    async def process_document(self, document_id: str) -> dict:
        """
        Traite un document complet:
        1. Récupère le document depuis Supabase
        2. Extrait le texte
        3. Met à jour le document avec les résultats
        """
        # Récupérer le document
        doc = db.get_document(document_id)
        if not doc:
            return {"success": False, "error": "Document not found"}
        
        # Mettre à jour le statut
        db.update_document_pipeline_status(document_id, "ocr_processing")
        
        try:
            # Extraire le texte
            if doc.get("file_path"):
                result = await self.extract_from_file(doc["file_path"])
            elif doc.get("file_url"):
                # TODO: Télécharger depuis Supabase Storage
                return {"success": False, "error": "Storage download not implemented"}
            else:
                return {"success": False, "error": "No file path or URL"}
            
            if not result.success:
                db.update_document_pipeline_status(document_id, "error", result.error)
                return {"success": False, "error": result.error}
            
            # Mettre à jour le document
            pages_data = [
                {
                    "page_number": p.page_number,
                    "text": p.text,
                    "method": p.method,
                    "confidence": p.confidence
                }
                for p in result.pages
            ]
            
            db.update_document_ocr(
                doc_id=document_id,
                extracted_text=result.full_text,
                text_pages=pages_data,
                metadata=result.to_dict()
            )
            
            return {
                "success": True,
                "document_id": document_id,
                "result": result.to_dict()
            }
            
        except Exception as e:
            db.update_document_pipeline_status(document_id, "error", str(e))
            return {"success": False, "error": str(e)}
    
    async def process_document_bytes(
        self,
        file_content: bytes,
        file_name: str,
        document_id: Optional[str] = None
    ) -> dict:
        """
        Traite un document depuis ses bytes.
        Utilisé par le pipeline API.
        """
        # Déterminer le type de fichier
        ext = Path(file_name).suffix.lower()
        
        try:
            result = await self.extract_from_bytes(file_content, ext)
            
            if not result.success:
                return {"success": False, "error": result.error}
            
            # Si document_id fourni, mettre à jour Supabase
            if document_id:
                pages_data = [
                    {
                        "page_number": p.page_number,
                        "text": p.text,
                        "method": p.method,
                        "confidence": p.confidence
                    }
                    for p in result.pages
                ]
                
                db.update_document_ocr(
                    doc_id=document_id,
                    extracted_text=result.full_text,
                    text_pages=pages_data,
                    metadata=result.to_dict()
                )
                db.update_document_pipeline_status(document_id, "ocr_completed")
            
            return {
                "success": True,
                "document_id": document_id,
                "result": result.to_dict(),
                "text": result.full_text
            }
            
        except Exception as e:
            if document_id:
                db.update_document_pipeline_status(document_id, "error", str(e))
            return {"success": False, "error": str(e)}


# Instance singleton
ocr_service = OCRService()
