"""
Service de gestion des documents pour l'API Assurance

Gère:
- Upload et ingestion de PDF
- Extraction de texte (Docling/PyPDF)
- Analyse LLM
- Mise à jour du Knowledge Graph
- Détection des manques
"""

import os
import hashlib
import shutil
from pathlib import Path
from datetime import datetime
from typing import Optional, BinaryIO
from uuid import uuid4

from src.config import settings
from src.core.domain import (
    Document,
    DocumentType,
    DocumentStatus,
    Guarantee,
    Exclusion,
    InformationGap,
    KGNode,
    KGEdge,
)
from src.infrastructure.database import db
from src.infrastructure.llm import gemini


class DocumentService:
    """Service de gestion des documents"""
    
    REQUIRED_FIELDS = {
        "produit": "Nom du produit",
        "type_document": "Type de document",
        "date_effet": "Date d'effet",
        "garanties": "Liste des garanties",
        "exclusions": "Exclusions",
        "cotisations": "Cotisations",
    }
    
    def __init__(self):
        self.storage_path = Path(settings.documents_storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)
    
    async def upload_document(
        self,
        file: BinaryIO,
        filename: str,
        document_type: Optional[DocumentType] = None,
    ) -> Document:
        """
        Upload et traite un document PDF
        
        1. Sauvegarde le fichier
        2. Extrait le texte
        3. Analyse avec LLM
        4. Détecte les manques
        5. Met à jour le KG
        """
        # 1. Générer ID et sauvegarder
        doc_id = str(uuid4())
        file_ext = Path(filename).suffix.lower()
        stored_filename = f"{doc_id}{file_ext}"
        file_path = self.storage_path / stored_filename
        
        with open(file_path, "wb") as f:
            content = file.read()
            f.write(content)
        
        file_size = len(content)
        
        # 2. Créer le document en base
        doc_data = {
            "id": doc_id,
            "filename": filename,
            "file_path": str(file_path),
            "file_size": file_size,
            "mime_type": "application/pdf" if file_ext == ".pdf" else "text/plain",
            "document_type": document_type.value if document_type else DocumentType.AUTRES.value,
            "status": DocumentStatus.PROCESSING.value,
            "insurer": "AGRICA",
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
        }
        
        db.create_document(doc_data)
        
        # 3. Extraire le texte
        try:
            extracted_text = await self._extract_text(file_path)
            
            # 4. Analyser avec LLM
            analysis = gemini.analyze_document(extracted_text, filename)
            
            # 5. Mettre à jour le document
            product_name = analysis.get("produit", "")
            detected_type = analysis.get("type_document", "")
            
            # Mapper le type détecté
            type_mapping = {
                "conditions_generales": DocumentType.CONDITIONS_GENERALES,
                "notice_information": DocumentType.NOTICE_INFORMATION,
                "tableau_garanties": DocumentType.TABLEAU_GARANTIES,
                "bareme_cotisations": DocumentType.BAREME_COTISATIONS,
                "reglement": DocumentType.REGLEMENT,
                "avenant": DocumentType.AVENANT,
            }
            final_type = type_mapping.get(detected_type, DocumentType.AUTRES)
            
            db.update_document(doc_id, {
                "status": DocumentStatus.EXTRACTED.value,
                "product_name": product_name,
                "document_type": final_type.value,
                "effective_date": analysis.get("date_effet"),
                "extracted_text": extracted_text[:50000],  # Limiter la taille
                "analysis": analysis,
                "processed_at": datetime.utcnow().isoformat(),
            })
            
            # 6. Créer les garanties
            await self._create_guarantees(doc_id, analysis.get("garanties", []))
            
            # 7. Créer les exclusions
            await self._create_exclusions(doc_id, analysis.get("exclusions", []))
            
            # 8. Détecter et créer les gaps
            await self._detect_gaps(doc_id, filename, analysis)
            
            # 9. Mettre à jour le Knowledge Graph
            await self._update_knowledge_graph(doc_id, analysis)
            
            # 10. Marquer comme validé
            db.update_document(doc_id, {"status": DocumentStatus.VALIDATED.value})
            
            return Document(
                id=doc_id,
                filename=filename,
                file_path=str(file_path),
                file_size=file_size,
                product_name=product_name,
                document_type=final_type,
                status=DocumentStatus.VALIDATED,
                analysis=analysis,
            )
            
        except Exception as e:
            db.update_document(doc_id, {
                "status": DocumentStatus.ERROR.value,
                "analysis": {"error": str(e)},
            })
            raise
    
    async def _extract_text(self, file_path: Path) -> str:
        """Extrait le texte d'un document"""
        if file_path.suffix.lower() == ".pdf":
            # Essayer Docling d'abord
            try:
                from docling.document_converter import DocumentConverter
                converter = DocumentConverter()
                result = converter.convert(str(file_path))
                return result.document.export_to_markdown()
            except ImportError:
                pass
            
            # Fallback PyPDF
            try:
                import pypdf
                reader = pypdf.PdfReader(str(file_path))
                text = ""
                for page in reader.pages:
                    text += page.extract_text() + "\n"
                return text
            except:
                pass
        
        # Fichier texte
        elif file_path.suffix.lower() in [".txt", ".md"]:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        
        return ""
    
    async def _create_guarantees(self, doc_id: str, garanties: list) -> None:
        """Crée les garanties en base"""
        if not garanties:
            return
        
        guarantees_data = []
        for g in garanties:
            if isinstance(g, dict):
                guarantees_data.append({
                    "id": str(uuid4()),
                    "document_id": doc_id,
                    "name": g.get("nom", ""),
                    "description": g.get("description", ""),
                    "coverage_type": g.get("type_couverture", "sante"),
                    "amount": g.get("taux_ou_montant"),
                    "conditions": g.get("conditions", []),
                })
        
        if guarantees_data:
            db.create_guarantees_batch(guarantees_data)
    
    async def _create_exclusions(self, doc_id: str, exclusions: list) -> None:
        """Crée les exclusions en base"""
        if not exclusions:
            return
        
        for exc in exclusions:
            if isinstance(exc, str) and exc:
                db.create_exclusion({
                    "id": str(uuid4()),
                    "document_id": doc_id,
                    "description": exc,
                    "category": "general",
                })
    
    async def _detect_gaps(self, doc_id: str, filename: str, analysis: dict) -> None:
        """Détecte les manques d'information"""
        missing_fields = []
        
        for field, label in self.REQUIRED_FIELDS.items():
            value = analysis.get(field)
            if not value or (isinstance(value, list) and len(value) == 0):
                missing_fields.append({"field": field, "label": label})
        
        if missing_fields:
            # Générer des questions via LLM
            field_labels = [m["label"] for m in missing_fields]
            questions = gemini.generate_gap_questions(filename, field_labels)
            
            for missing in missing_fields:
                db.create_gap({
                    "id": str(uuid4()),
                    "document_id": doc_id,
                    "field_name": missing["field"],
                    "field_label": missing["label"],
                    "suggested_questions": questions,
                    "status": "pending",
                    "created_at": datetime.utcnow().isoformat(),
                })
    
    async def _update_knowledge_graph(self, doc_id: str, analysis: dict) -> None:
        """Met à jour le Knowledge Graph"""
        product_name = analysis.get("produit", "")
        if not product_name:
            return
        
        # Créer le nœud produit
        product_hash = hashlib.md5(product_name.encode()).hexdigest()[:8]
        product_node_id = f"product_{product_hash}"
        
        db.save_kg_node({
            "id": product_node_id,
            "type": "product",
            "label": product_name[:80],
            "properties": {
                "full_name": product_name,
                "document_id": doc_id,
                "document_type": analysis.get("type_document", ""),
                "effective_date": analysis.get("date_effet"),
            },
        })
        
        # Lier à AGRICA
        db.save_kg_edge({
            "id": f"agrica_{product_node_id}",
            "source": "agrica",
            "target": product_node_id,
            "type": "offers",
        })
        
        # Créer les nœuds garanties
        for g in analysis.get("garanties", []):
            if isinstance(g, dict) and g.get("nom"):
                g_name = g["nom"]
                g_hash = hashlib.md5(g_name.encode()).hexdigest()[:8]
                g_node_id = f"guarantee_{g_hash}"
                
                db.save_kg_node({
                    "id": g_node_id,
                    "type": "guarantee",
                    "label": g_name[:60],
                    "properties": {
                        "description": g.get("description", ""),
                        "amount": g.get("taux_ou_montant", ""),
                        "coverage_type": g.get("type_couverture", ""),
                    },
                })
                
                db.save_kg_edge({
                    "id": f"{product_node_id}_{g_node_id}",
                    "source": product_node_id,
                    "target": g_node_id,
                    "type": "includes",
                })
        
        # Créer les nœuds exclusions
        for i, exc in enumerate(analysis.get("exclusions", [])[:10]):
            if isinstance(exc, str) and exc:
                exc_hash = hashlib.md5(exc.encode()).hexdigest()[:8]
                exc_node_id = f"exclusion_{exc_hash}"
                
                db.save_kg_node({
                    "id": exc_node_id,
                    "type": "exclusion",
                    "label": exc[:50],
                    "properties": {"full_text": exc},
                })
                
                db.save_kg_edge({
                    "id": f"{product_node_id}_{exc_node_id}",
                    "source": product_node_id,
                    "target": exc_node_id,
                    "type": "excludes",
                })
    
    async def delete_document(self, doc_id: str) -> bool:
        """Supprime un document et ses données associées"""
        # Récupérer le document
        doc = db.get_document(doc_id)
        if not doc:
            return False
        
        # Supprimer le fichier physique
        file_path = doc.get("file_path")
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
        
        # Supprimer de la base (cascade)
        return db.delete_document(doc_id)
    
    async def update_document(self, doc_id: str, updates: dict) -> Optional[dict]:
        """Met à jour un document"""
        return db.update_document(doc_id, updates)
    
    def get_document(self, doc_id: str) -> Optional[dict]:
        """Récupère un document"""
        return db.get_document(doc_id)
    
    def get_documents(
        self,
        status: Optional[str] = None,
        document_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        """Liste les documents"""
        return db.get_documents(status, document_type, limit, offset)


# Instance singleton
document_service = DocumentService()
