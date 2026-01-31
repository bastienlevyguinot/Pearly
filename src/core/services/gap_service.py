"""
Service de gestion des manques d'information
"""

from datetime import datetime
from typing import Optional

from src.infrastructure.database import db
from src.infrastructure.llm import gemini


class GapService:
    """Service de gestion des manques d'information"""
    
    def get_all_gaps(
        self,
        status: Optional[str] = None,
        document_id: Optional[str] = None
    ) -> list[dict]:
        """Liste tous les gaps"""
        return db.get_gaps(status=status, document_id=document_id)
    
    def get_pending_gaps(self) -> list[dict]:
        """Liste les gaps en attente"""
        return db.get_gaps(status="pending")
    
    def complete_gap(
        self,
        gap_id: str,
        value: str,
        completed_by: str = "user"
    ) -> dict:
        """Complète un gap avec une valeur"""
        return db.complete_gap(gap_id, value, completed_by)
    
    def ignore_gap(self, gap_id: str) -> dict:
        """Marque un gap comme ignoré"""
        return db.update_gap(gap_id, {"status": "ignored"})
    
    def regenerate_questions(self, gap_id: str) -> list[str]:
        """Régénère les questions suggérées pour un gap"""
        gaps = db.get_gaps()
        gap = next((g for g in gaps if g.get("id") == gap_id), None)
        
        if not gap:
            return []
        
        doc_id = gap.get("document_id")
        doc = db.get_document(doc_id) if doc_id else None
        doc_name = doc.get("filename", "Document") if doc else "Document"
        
        field_label = gap.get("field_label", gap.get("field_name", ""))
        questions = gemini.generate_gap_questions(doc_name, [field_label])
        
        # Mettre à jour en base
        db.update_gap(gap_id, {"suggested_questions": questions})
        
        return questions
    
    def get_summary(self) -> dict:
        """Résumé des gaps"""
        gaps = db.get_gaps()
        
        by_status = {}
        by_field = {}
        
        for gap in gaps:
            status = gap.get("status", "unknown")
            field = gap.get("field_name", "unknown")
            
            by_status[status] = by_status.get(status, 0) + 1
            by_field[field] = by_field.get(field, 0) + 1
        
        return {
            "total": len(gaps),
            "pending": by_status.get("pending", 0),
            "completed": by_status.get("completed", 0),
            "ignored": by_status.get("ignored", 0),
            "by_field": by_field,
        }


# Instance singleton
gap_service = GapService()
