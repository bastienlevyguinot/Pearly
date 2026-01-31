"""
Service de pipeline orchestrant toutes les étapes de traitement des documents.

Pipeline complet:
1. Upload du document
2. OCR / Extraction de texte
3. Extraction IA des garanties
4. Validation humaine (si nécessaire)
5. Construction du Knowledge Graph
6. Construction de l'arbre de décision
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum

from src.infrastructure.database.supabase_client import db
from src.core.services.ocr_service import ocr_service
from src.core.services.ai_extraction_service import ai_extraction_service
from src.core.services.kg_builder_service import KnowledgeGraphBuilder
from src.core.services.decision_tree_service import DecisionTreeBuilder


class PipelineStage(str, Enum):
    """Étapes du pipeline"""
    UPLOAD = "upload"
    OCR = "ocr"
    AI_EXTRACTION = "ai_extraction"
    HUMAN_REVIEW = "human_review"
    KG_BUILD = "kg_build"
    DECISION_TREE = "decision_tree"
    COMPLETED = "completed"


@dataclass
class PipelineConfig:
    """Configuration du pipeline"""
    auto_approve_confidence: float = 0.85  # Seuil de confiance pour validation auto
    skip_human_review: bool = False  # Sauter la validation humaine
    rebuild_kg_on_validation: bool = True  # Reconstruire le KG après validation
    rebuild_tree_on_kg_change: bool = True  # Reconstruire l'arbre après modif KG


class PipelineService:
    """Service orchestrant le pipeline de traitement"""
    
    def __init__(self, config: Optional[PipelineConfig] = None):
        self.config = config or PipelineConfig()
    
    async def process_document_full(
        self,
        file_content: bytes,
        file_name: str,
        organization_id: str,
        user_id: str,
        metadata: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Traitement complet d'un document à travers tout le pipeline.
        Retourne le statut et les informations pour la review humaine si nécessaire.
        """
        job_id = None
        document_id = None
        
        try:
            # Créer un job de pipeline
            job = db.create_pipeline_job(
                organization_id=organization_id,
                job_type="full_processing",
                input_data={"file_name": file_name, "metadata": metadata or {}},
                created_by=user_id
            )
            job_id = job["id"]
            
            # ÉTAPE 1: Upload et création du document
            db.update_pipeline_job(job_id, "processing", 10, current_stage="upload")
            
            doc = db.create_document(
                organization_id=organization_id,
                file_name=file_name,
                file_type=self._get_file_type(file_name),
                file_size=len(file_content),
                uploaded_by=user_id
            )
            document_id = doc["id"]
            
            # Stocker le fichier (TODO: storage Supabase)
            # Pour l'instant, on stocke le contenu extrait
            
            # ÉTAPE 2: OCR
            db.update_pipeline_job(job_id, "processing", 30, current_stage="ocr")
            
            ocr_result = await ocr_service.process_document_bytes(
                file_content=file_content,
                file_name=file_name,
                document_id=document_id
            )
            
            if not ocr_result["success"]:
                db.update_pipeline_job(job_id, "failed", 30, error=ocr_result.get("error"))
                return {
                    "success": False,
                    "stage": "ocr",
                    "error": ocr_result.get("error"),
                    "job_id": job_id,
                    "document_id": document_id
                }
            
            # ÉTAPE 3: Extraction IA
            db.update_pipeline_job(job_id, "processing", 50, current_stage="ai_extraction")
            
            ai_result = await ai_extraction_service.process_document(document_id)
            
            if not ai_result["success"]:
                db.update_pipeline_job(job_id, "failed", 50, error=ai_result.get("error"))
                return {
                    "success": False,
                    "stage": "ai_extraction",
                    "error": ai_result.get("error"),
                    "job_id": job_id,
                    "document_id": document_id
                }
            
            # ÉTAPE 4: Vérifier si validation humaine nécessaire
            needs_review = ai_result.get("needs_human_review", False)
            confidence = ai_result.get("overall_confidence", 0)
            
            if needs_review and not self.config.skip_human_review:
                if confidence < self.config.auto_approve_confidence:
                    db.update_pipeline_job(job_id, "pending_review", 60, current_stage="human_review")
                    
                    # Récupérer les éléments à reviewer
                    pending_actions = db.get_pending_human_actions(organization_id)
                    gaps = db.get_pending_gaps(organization_id)
                    
                    return {
                        "success": True,
                        "stage": "human_review",
                        "status": "pending_review",
                        "job_id": job_id,
                        "document_id": document_id,
                        "confidence": confidence,
                        "guarantees_created": ai_result.get("guarantees_created", 0),
                        "gaps_detected": ai_result.get("gaps_detected", 0),
                        "pending_actions": pending_actions,
                        "information_gaps": gaps,
                        "message": "Le document nécessite une validation humaine avant de continuer."
                    }
            
            # ÉTAPE 5: Construction du KG
            db.update_pipeline_job(job_id, "processing", 80, current_stage="kg_build")
            
            kg_builder = KnowledgeGraphBuilder(organization_id)
            kg_result = await kg_builder.build_from_document(document_id)
            
            # ÉTAPE 6: Construction de l'arbre de décision
            db.update_pipeline_job(job_id, "processing", 95, current_stage="decision_tree")
            
            dt_builder = DecisionTreeBuilder(organization_id)
            dt_result = await dt_builder.build_from_knowledge_graph()
            
            # Terminé
            db.update_pipeline_job(job_id, "completed", 100)
            
            return {
                "success": True,
                "stage": "completed",
                "job_id": job_id,
                "document_id": document_id,
                "summary": {
                    "guarantees_created": ai_result.get("guarantees_created", 0),
                    "exclusions_created": ai_result.get("exclusions_created", 0),
                    "kg_nodes_created": kg_result.nodes_created,
                    "kg_edges_created": kg_result.edges_created,
                    "dt_nodes_created": dt_result.nodes_created,
                    "dt_depth": dt_result.depth,
                    "overall_confidence": confidence
                }
            }
            
        except Exception as e:
            if job_id:
                db.update_pipeline_job(job_id, "failed", error=str(e))
            return {
                "success": False,
                "stage": "unknown",
                "error": str(e),
                "job_id": job_id,
                "document_id": document_id
            }
    
    async def continue_after_validation(
        self,
        document_id: str,
        organization_id: str,
        user_id: str
    ) -> Dict[str, Any]:
        """
        Continue le pipeline après validation humaine.
        """
        try:
            # Vérifier que le document est en attente de validation
            doc = db.get_document(document_id)
            if not doc:
                return {"success": False, "error": "Document not found"}
            
            if doc.get("pipeline_status") != "human_review":
                return {"success": False, "error": "Document not in human_review status"}
            
            # Marquer comme validé
            db.update_document_pipeline_status(document_id, "validated", validated_by=user_id)
            
            # Créer un job pour la suite
            job = db.create_pipeline_job(
                organization_id=organization_id,
                job_type="post_validation",
                input_data={"document_id": document_id},
                created_by=user_id
            )
            job_id = job["id"]
            
            # Construction du KG
            db.update_pipeline_job(job_id, "processing", 50, current_stage="kg_build")
            
            kg_builder = KnowledgeGraphBuilder(organization_id)
            kg_result = await kg_builder.build_from_document(document_id)
            
            # Construction de l'arbre
            db.update_pipeline_job(job_id, "processing", 90, current_stage="decision_tree")
            
            dt_builder = DecisionTreeBuilder(organization_id)
            dt_result = await dt_builder.build_from_knowledge_graph()
            
            # Terminé
            db.update_pipeline_job(job_id, "completed", 100)
            
            return {
                "success": True,
                "stage": "completed",
                "job_id": job_id,
                "document_id": document_id,
                "summary": {
                    "kg_nodes_created": kg_result.nodes_created,
                    "kg_edges_created": kg_result.edges_created,
                    "dt_nodes_created": dt_result.nodes_created,
                    "dt_depth": dt_result.depth
                }
            }
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    async def validate_guarantee(
        self,
        guarantee_id: str,
        validated_by: str,
        corrections: Optional[Dict] = None,
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """Valide ou corrige une garantie extraite"""
        try:
            if corrections:
                db.update_guarantee(guarantee_id, **corrections)
            
            db.validate_guarantee(
                guarantee_id=guarantee_id,
                validated_by=validated_by,
                validation_notes=notes
            )
            
            return {"success": True, "guarantee_id": guarantee_id}
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    async def complete_information_gap(
        self,
        gap_id: str,
        provided_value: str,
        completed_by: str,
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """Complète une information manquante"""
        try:
            db.complete_gap(
                gap_id=gap_id,
                provided_value=provided_value,
                completed_by=completed_by,
                notes=notes
            )
            
            return {"success": True, "gap_id": gap_id}
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    async def get_human_review_items(
        self,
        organization_id: str,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Récupère tous les éléments en attente de review humaine"""
        pending_actions = db.get_pending_human_actions(organization_id)
        gaps = db.get_pending_gaps(organization_id)
        
        if document_id:
            # Filtrer par document
            pending_actions = [a for a in pending_actions if a.get("document_id") == document_id]
            gaps = [g for g in gaps if g.get("document_id") == document_id]
        
        # Récupérer les garanties non validées
        guarantees_to_review = []
        for action in pending_actions:
            if action.get("item_type") == "guarantee":
                guarantee = db.get_guarantee(action.get("item_id"))
                if guarantee:
                    guarantees_to_review.append(guarantee)
        
        return {
            "pending_actions": pending_actions,
            "information_gaps": gaps,
            "guarantees_to_review": guarantees_to_review,
            "total_pending": len(pending_actions) + len(gaps)
        }
    
    async def get_pipeline_status(self, job_id: str) -> Dict[str, Any]:
        """Récupère le statut d'un job de pipeline"""
        jobs = db.get_pending_jobs(limit=1000)  # Hack pour récupérer tous les jobs
        
        for job in jobs:
            if job.get("id") == job_id:
                return {
                    "job_id": job_id,
                    "status": job.get("status"),
                    "progress": job.get("progress_percentage"),
                    "current_stage": job.get("current_stage"),
                    "error": job.get("error_message"),
                    "started_at": job.get("started_at"),
                    "completed_at": job.get("completed_at")
                }
        
        # Chercher directement
        result = db.supabase.table("pipeline_jobs").select("*").eq("id", job_id).execute()
        if result.data:
            job = result.data[0]
            return {
                "job_id": job_id,
                "status": job.get("status"),
                "progress": job.get("progress_percentage"),
                "current_stage": job.get("current_stage"),
                "error": job.get("error_message"),
                "started_at": job.get("started_at"),
                "completed_at": job.get("completed_at")
            }
        
        return {"error": "Job not found"}
    
    def _get_file_type(self, file_name: str) -> str:
        """Détermine le type de fichier"""
        ext = file_name.lower().split(".")[-1]
        type_map = {
            "pdf": "application/pdf",
            "txt": "text/plain",
            "json": "application/json",
            "doc": "application/msword",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        }
        return type_map.get(ext, "application/octet-stream")
    
    async def rebuild_knowledge_structures(
        self,
        organization_id: str,
        rebuild_kg: bool = True,
        rebuild_tree: bool = True
    ) -> Dict[str, Any]:
        """
        Reconstruit le KG et/ou l'arbre de décision à partir des documents validés.
        Utile après des corrections manuelles.
        """
        results = {}
        
        if rebuild_kg:
            # Récupérer tous les documents validés
            docs_result = db.supabase.table("documents").select("id").eq(
                "organization_id", organization_id
            ).in_("pipeline_status", ["validated", "completed"]).execute()
            
            kg_builder = KnowledgeGraphBuilder(organization_id)
            total_nodes = 0
            total_edges = 0
            
            for doc in docs_result.data:
                result = await kg_builder.build_from_document(doc["id"])
                total_nodes += result.nodes_created
                total_edges += result.edges_created
            
            results["kg"] = {
                "documents_processed": len(docs_result.data),
                "nodes_created": total_nodes,
                "edges_created": total_edges
            }
        
        if rebuild_tree:
            dt_builder = DecisionTreeBuilder(organization_id)
            dt_result = await dt_builder.build_from_knowledge_graph()
            
            results["decision_tree"] = {
                "nodes_created": dt_result.nodes_created,
                "depth": dt_result.depth,
                "errors": dt_result.errors
            }
        
        return {
            "success": True,
            "results": results
        }


# Instance singleton
pipeline_service = PipelineService()
