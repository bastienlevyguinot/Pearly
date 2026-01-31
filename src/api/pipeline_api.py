"""
API REST pour le pipeline de traitement des documents.

Endpoints:
- POST /api/pipeline/upload - Upload et traitement d'un document
- GET /api/pipeline/status/{job_id} - Statut d'un job
- GET /api/pipeline/human-review - Éléments en attente de review
- POST /api/pipeline/validate-guarantee - Valider une garantie
- POST /api/pipeline/complete-gap - Compléter une information manquante
- POST /api/pipeline/continue - Continuer après validation
- POST /api/pipeline/rebuild - Reconstruire le KG et l'arbre
- GET /api/kg/export - Exporter le Knowledge Graph
- GET /api/dt/navigate - Naviguer dans l'arbre de décision
"""

import os
from typing import Optional, List
from fastapi import FastAPI, HTTPException, UploadFile, File, Form, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from datetime import datetime

from src.core.services.pipeline_service import pipeline_service
from src.core.services.kg_builder_service import KnowledgeGraphBuilder
from src.core.services.decision_tree_service import DecisionTreeBuilder
from src.infrastructure.database.supabase_client import db


# Application FastAPI
app = FastAPI(
    title="AGRICA Pipeline API",
    description="API pour le traitement intelligent des documents d'assurance",
    version="2.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============ MODÈLES PYDANTIC ============

class UploadResponse(BaseModel):
    success: bool
    stage: str
    job_id: Optional[str] = None
    document_id: Optional[str] = None
    status: Optional[str] = None
    confidence: Optional[float] = None
    message: Optional[str] = None
    error: Optional[str] = None
    pending_actions: Optional[List[dict]] = None
    information_gaps: Optional[List[dict]] = None
    summary: Optional[dict] = None


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    progress: Optional[int] = None
    current_stage: Optional[str] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class ValidateGuaranteeRequest(BaseModel):
    guarantee_id: str
    corrections: Optional[dict] = None
    notes: Optional[str] = None


class CompleteGapRequest(BaseModel):
    gap_id: str
    provided_value: str
    notes: Optional[str] = None


class ContinueRequest(BaseModel):
    document_id: str


class RebuildRequest(BaseModel):
    rebuild_kg: bool = True
    rebuild_tree: bool = True


class HumanReviewResponse(BaseModel):
    pending_actions: List[dict]
    information_gaps: List[dict]
    guarantees_to_review: List[dict]
    total_pending: int


class NavigateRequest(BaseModel):
    node_label: str = "root"


class KGExportResponse(BaseModel):
    organization_id: str
    exported_at: str
    nodes: List[dict]
    edges: List[dict]
    statistics: dict


# ============ DÉPENDANCES ============

async def get_current_user():
    """
    TODO: Implémenter l'authentification JWT réelle.
    Pour l'instant, retourne un utilisateur de test.
    """
    return {
        "id": "00000000-0000-0000-0000-000000000002",  # admin de test
        "organization_id": "00000000-0000-0000-0000-000000000001",
        "role": "admin"
    }


# ============ ENDPOINTS PIPELINE ============

@app.post("/api/pipeline/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    product_name: Optional[str] = Form(None),
    product_code: Optional[str] = Form(None),
    document_type: Optional[str] = Form(None),
    current_user: dict = Depends(get_current_user)
):
    """
    Upload et traitement complet d'un document.
    
    Le pipeline:
    1. OCR / Extraction de texte
    2. Extraction IA des garanties
    3. Détection des informations manquantes
    4. Retour des éléments à valider si nécessaire
    """
    content = await file.read()
    
    metadata = {
        "product_name": product_name,
        "product_code": product_code,
        "document_type": document_type
    }
    
    result = await pipeline_service.process_document_full(
        file_content=content,
        file_name=file.filename,
        organization_id=current_user["organization_id"],
        user_id=current_user["id"],
        metadata=metadata
    )
    
    return UploadResponse(**result)


@app.get("/api/pipeline/status/{job_id}", response_model=JobStatusResponse)
async def get_job_status(
    job_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Récupère le statut d'un job de pipeline."""
    result = await pipeline_service.get_pipeline_status(job_id)
    
    if "error" in result and result["error"] == "Job not found":
        raise HTTPException(status_code=404, detail="Job not found")
    
    return JobStatusResponse(**result)


@app.get("/api/pipeline/human-review", response_model=HumanReviewResponse)
async def get_human_review_items(
    document_id: Optional[str] = Query(None),
    current_user: dict = Depends(get_current_user)
):
    """Récupère les éléments en attente de validation humaine."""
    result = await pipeline_service.get_human_review_items(
        organization_id=current_user["organization_id"],
        document_id=document_id
    )
    return HumanReviewResponse(**result)


@app.post("/api/pipeline/validate-guarantee")
async def validate_guarantee(
    request: ValidateGuaranteeRequest,
    current_user: dict = Depends(get_current_user)
):
    """Valide ou corrige une garantie extraite."""
    result = await pipeline_service.validate_guarantee(
        guarantee_id=request.guarantee_id,
        validated_by=current_user["id"],
        corrections=request.corrections,
        notes=request.notes
    )
    
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result.get("error"))
    
    return result


@app.post("/api/pipeline/complete-gap")
async def complete_information_gap(
    request: CompleteGapRequest,
    current_user: dict = Depends(get_current_user)
):
    """Complète une information manquante."""
    result = await pipeline_service.complete_information_gap(
        gap_id=request.gap_id,
        provided_value=request.provided_value,
        completed_by=current_user["id"],
        notes=request.notes
    )
    
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result.get("error"))
    
    return result


@app.post("/api/pipeline/continue")
async def continue_after_validation(
    request: ContinueRequest,
    current_user: dict = Depends(get_current_user)
):
    """Continue le pipeline après validation humaine."""
    result = await pipeline_service.continue_after_validation(
        document_id=request.document_id,
        organization_id=current_user["organization_id"],
        user_id=current_user["id"]
    )
    
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result.get("error"))
    
    return result


@app.post("/api/pipeline/rebuild")
async def rebuild_knowledge_structures(
    request: RebuildRequest,
    current_user: dict = Depends(get_current_user)
):
    """Reconstruit le Knowledge Graph et/ou l'arbre de décision."""
    result = await pipeline_service.rebuild_knowledge_structures(
        organization_id=current_user["organization_id"],
        rebuild_kg=request.rebuild_kg,
        rebuild_tree=request.rebuild_tree
    )
    return result


# ============ ENDPOINTS KNOWLEDGE GRAPH ============

@app.get("/api/kg/export")
async def export_knowledge_graph(
    current_user: dict = Depends(get_current_user)
):
    """Exporte le Knowledge Graph complet."""
    builder = KnowledgeGraphBuilder(current_user["organization_id"])
    return builder.export_to_json()


@app.get("/api/kg/nodes")
async def get_kg_nodes(
    node_type: Optional[str] = Query(None),
    name: Optional[str] = Query(None),
    current_user: dict = Depends(get_current_user)
):
    """Récupère les nœuds du Knowledge Graph."""
    nodes = db.get_kg_nodes(
        organization_id=current_user["organization_id"],
        node_type=node_type,
        name=name
    )
    return {"nodes": nodes, "total": len(nodes)}


@app.get("/api/kg/guarantee/{guarantee_name}")
async def get_guarantee_subgraph(
    guarantee_name: str,
    current_user: dict = Depends(get_current_user)
):
    """Récupère le sous-graphe d'une garantie."""
    builder = KnowledgeGraphBuilder(current_user["organization_id"])
    return await builder.get_guarantee_subgraph(guarantee_name)


@app.get("/api/kg/statistics")
async def get_kg_statistics(
    current_user: dict = Depends(get_current_user)
):
    """Récupère les statistiques du Knowledge Graph."""
    return db.get_kg_statistics(current_user["organization_id"])


# ============ ENDPOINTS ARBRE DE DÉCISION ============

@app.get("/api/dt/navigate")
async def navigate_decision_tree(
    node_label: str = Query("root"),
    current_user: dict = Depends(get_current_user)
):
    """Navigue dans l'arbre de décision."""
    builder = DecisionTreeBuilder(current_user["organization_id"])
    return await builder.navigate(node_label)


@app.get("/api/dt/export")
async def export_decision_tree(
    current_user: dict = Depends(get_current_user)
):
    """Exporte l'arbre de décision complet."""
    builder = DecisionTreeBuilder(current_user["organization_id"])
    return builder.export_tree()


# ============ ENDPOINTS DOCUMENTS ============

@app.get("/api/documents")
async def list_documents(
    status: Optional[str] = Query(None),
    limit: int = Query(50),
    offset: int = Query(0),
    current_user: dict = Depends(get_current_user)
):
    """Liste les documents de l'organisation."""
    query = db.supabase.table("documents").select("*").eq(
        "organization_id", current_user["organization_id"]
    )
    
    if status:
        query = query.eq("pipeline_status", status)
    
    result = query.range(offset, offset + limit - 1).order("created_at", desc=True).execute()
    
    return {
        "documents": result.data,
        "total": len(result.data),
        "limit": limit,
        "offset": offset
    }


@app.get("/api/documents/{document_id}")
async def get_document(
    document_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Récupère les détails d'un document."""
    doc = db.get_document(document_id)
    
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    
    if doc.get("organization_id") != current_user["organization_id"]:
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Récupérer les garanties et exclusions associées
    guarantees = db.get_guarantees_by_document(document_id)
    exclusions = db.get_exclusions_by_document(document_id)
    gaps = db.supabase.table("information_gaps").select("*").eq(
        "document_id", document_id
    ).execute().data
    
    return {
        "document": doc,
        "guarantees": guarantees,
        "exclusions": exclusions,
        "information_gaps": gaps
    }


@app.get("/api/documents/{document_id}/guarantees")
async def get_document_guarantees(
    document_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Récupère les garanties d'un document."""
    guarantees = db.get_guarantees_by_document(document_id)
    return {"guarantees": guarantees, "total": len(guarantees)}


# ============ ENDPOINTS STATISTIQUES ============

@app.get("/api/statistics/pipeline")
async def get_pipeline_statistics(
    current_user: dict = Depends(get_current_user)
):
    """Récupère les statistiques du pipeline."""
    return db.get_pipeline_statistics(current_user["organization_id"])


@app.get("/api/statistics/overview")
async def get_overview_statistics(
    current_user: dict = Depends(get_current_user)
):
    """Récupère une vue d'ensemble des statistiques."""
    pipeline_stats = db.get_pipeline_statistics(current_user["organization_id"])
    kg_stats = db.get_kg_statistics(current_user["organization_id"])
    pending = db.get_pending_human_actions(current_user["organization_id"])
    gaps = db.get_pending_gaps(current_user["organization_id"])
    
    return {
        "pipeline": pipeline_stats,
        "knowledge_graph": kg_stats,
        "pending_actions": len(pending),
        "information_gaps": len(gaps),
        "timestamp": datetime.now().isoformat()
    }


# ============ HEALTH CHECK ============

@app.get("/health")
async def health_check():
    """Vérifie que l'API est opérationnelle."""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


@app.get("/")
async def root():
    """Page d'accueil de l'API."""
    return {
        "name": "AGRICA Pipeline API",
        "version": "2.0.0",
        "docs": "/docs",
        "health": "/health"
    }


# ============ LANCEMENT ============

def start_server(host: str = "0.0.0.0", port: int = 8000):
    """Lance le serveur FastAPI."""
    import uvicorn
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    start_server()
