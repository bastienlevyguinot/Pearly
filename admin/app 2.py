"""
AGRICA Admin Platform - Backend API
====================================
Plateforme d'administration pour gérer:
- Organisations
- Utilisateurs
- Sessions de chat (test assuré)
- Suivi des sessions (vue assureur)
- Pipelines de traitement

Usage:
    uvicorn admin.app:app --reload --port 8000
"""

import os
import sys
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel, Field

# Ajouter le dossier parent au path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

# =============================================================================
# CONFIGURATION
# =============================================================================

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("SUPABASE_URL et SUPABASE_KEY requis dans .env")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# =============================================================================
# APP
# =============================================================================

app = FastAPI(
    title="AGRICA Admin Platform",
    description="Plateforme d'administration du Conseiller Virtuel AGRICA",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Servir les fichiers statiques
static_path = Path(__file__).parent / "static"
static_path.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")


# =============================================================================
# MODELS
# =============================================================================

class OrganizationCreate(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None
    primary_color: Optional[str] = "#2c5e1a"
    conventions_collectives: Optional[List[str]] = []

class OrganizationUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    primary_color: Optional[str] = None
    is_active: Optional[bool] = None

class UserCreate(BaseModel):
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    organization_id: str
    role: str = "assure"

class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None

class ChatMessage(BaseModel):
    session_id: Optional[str] = None
    node_id: str
    option_selected: Optional[str] = None

class SessionFeedback(BaseModel):
    session_id: str
    feedback: str  # "positive", "negative", "neutral"
    comment: Optional[str] = None


# =============================================================================
# DECISION TREE DATA (fallback si pas en DB)
# =============================================================================

# Import depuis le fichier de visualisation
from tests.test_kg_dt_visualization import DT_TREE


# =============================================================================
# ROUTES - DASHBOARD
# =============================================================================

@app.get("/", response_class=HTMLResponse)
async def root():
    """Page d'accueil - redirige vers le dashboard"""
    return FileResponse(Path(__file__).parent / "templates" / "index.html")


@app.get("/visualization.html", response_class=HTMLResponse)
async def visualization():
    """Page de visualisation KG/DT"""
    viz_path = Path(__file__).parent.parent / "visualization.html"
    if viz_path.exists():
        return FileResponse(viz_path)
    raise HTTPException(status_code=404, detail="visualization.html non trouvé")


@app.get("/api/dashboard/stats")
async def get_dashboard_stats():
    """Statistiques globales pour le dashboard"""
    try:
        # Compter les organisations
        orgs = supabase.table("organizations").select("id", count="exact").execute()
        
        # Compter les utilisateurs
        users = supabase.table("users").select("id", count="exact").execute()
        
        # Compter les documents
        docs = supabase.table("documents").select("id", count="exact").execute()
        
        # Compter les sessions
        sessions = supabase.table("conversation_sessions").select("id", count="exact").execute()
        
        # KG stats
        try:
            kg_nodes = supabase.table("kg_nodes").select("id", count="exact").execute()
            kg_edges = supabase.table("kg_edges").select("id", count="exact").execute()
            kg_count = {"nodes": kg_nodes.count or 0, "edges": kg_edges.count or 0}
        except:
            kg_count = {"nodes": 0, "edges": 0}
        
        # DT stats
        try:
            dt_nodes = supabase.table("decision_tree_nodes").select("id", count="exact").execute()
            dt_count = dt_nodes.count or 0
        except:
            dt_count = len(DT_TREE)
        
        return {
            "organizations": orgs.count or len(orgs.data),
            "users": users.count or len(users.data),
            "documents": docs.count or len(docs.data),
            "sessions": sessions.count or len(sessions.data),
            "knowledge_graph": kg_count,
            "decision_tree_nodes": dt_count,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
    except Exception as e:
        return {
            "organizations": 0,
            "users": 0,
            "documents": 0,
            "sessions": 0,
            "knowledge_graph": {"nodes": 0, "edges": 0},
            "decision_tree_nodes": len(DT_TREE),
            "error": str(e)
        }


# =============================================================================
# ROUTES - ORGANISATIONS
# =============================================================================

@app.get("/api/organizations")
async def list_organizations():
    """Liste toutes les organisations"""
    try:
        result = supabase.table("organizations").select("*").order("name").execute()
        return {"organizations": result.data, "total": len(result.data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/organizations/{org_id}")
async def get_organization(org_id: str):
    """Détails d'une organisation"""
    try:
        result = supabase.table("organizations").select("*").eq("id", org_id).single().execute()
        
        # Stats de l'organisation
        users = supabase.table("users").select("id", count="exact").eq("organization_id", org_id).execute()
        docs = supabase.table("documents").select("id", count="exact").eq("organization_id", org_id).execute()
        sessions = supabase.table("conversation_sessions").select("id", count="exact").eq("organization_id", org_id).execute()
        
        return {
            **result.data,
            "stats": {
                "users": users.count or 0,
                "documents": docs.count or 0,
                "sessions": sessions.count or 0
            }
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Organisation non trouvée: {e}")


@app.post("/api/organizations")
async def create_organization(org: OrganizationCreate):
    """Créer une nouvelle organisation"""
    try:
        data = {
            "name": org.name,
            "slug": org.slug,
            "description": org.description,
            "primary_color": org.primary_color,
            "conventions_collectives": org.conventions_collectives,
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("organizations").insert(data).execute()
        return {"organization": result.data[0], "message": "Organisation créée"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/organizations/{org_id}")
async def update_organization(org_id: str, org: OrganizationUpdate):
    """Mettre à jour une organisation"""
    try:
        data = {k: v for k, v in org.dict().items() if v is not None}
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        
        result = supabase.table("organizations").update(data).eq("id", org_id).execute()
        return {"organization": result.data[0], "message": "Organisation mise à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/organizations/{org_id}")
async def delete_organization(org_id: str):
    """Supprimer une organisation (soft delete)"""
    try:
        data = {"is_active": False, "updated_at": datetime.now(timezone.utc).isoformat()}
        supabase.table("organizations").update(data).eq("id", org_id).execute()
        return {"message": "Organisation désactivée"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# ROUTES - UTILISATEURS
# =============================================================================

@app.get("/api/users")
async def list_users(organization_id: Optional[str] = None):
    """Liste les utilisateurs"""
    try:
        query = supabase.table("users").select("*, organizations(name, slug)")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        result = query.order("created_at", desc=True).execute()
        return {"users": result.data, "total": len(result.data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/users/{user_id}")
async def get_user(user_id: str):
    """Détails d'un utilisateur"""
    try:
        result = supabase.table("users").select("*, organizations(name, slug)").eq("id", user_id).single().execute()
        
        # Sessions de l'utilisateur
        sessions = supabase.table("conversation_sessions").select("*").eq("user_id", user_id).order("started_at", desc=True).limit(10).execute()
        
        return {
            **result.data,
            "recent_sessions": sessions.data
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Utilisateur non trouvé: {e}")


@app.post("/api/users")
async def create_user(user: UserCreate):
    """Créer un nouvel utilisateur"""
    try:
        data = {
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "display_name": f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email,
            "organization_id": user.organization_id,
            "role": user.role,
            "hashed_password": "demo_password_hash",  # En prod: hash réel
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("users").insert(data).execute()
        return {"user": result.data[0], "message": "Utilisateur créé"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/users/{user_id}")
async def update_user(user_id: str, user: UserUpdate):
    """Mettre à jour un utilisateur"""
    try:
        data = {k: v for k, v in user.dict().items() if v is not None}
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        
        result = supabase.table("users").update(data).eq("id", user_id).execute()
        return {"user": result.data[0], "message": "Utilisateur mis à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# ROUTES - CHAT (Test Assuré)
# =============================================================================

@app.post("/api/chat/start")
async def start_chat_session(organization_id: str, user_id: Optional[str] = None):
    """Démarrer une nouvelle session de chat"""
    try:
        session_data = {
            "id": str(uuid.uuid4()),
            "organization_id": organization_id,
            "user_id": user_id,
            "status": "active",
            "total_messages": 0,
            "decision_tree_path": ["root"],
            "started_at": datetime.now(timezone.utc).isoformat(),
            "last_activity_at": datetime.now(timezone.utc).isoformat()
        }
        
        result = supabase.table("conversation_sessions").insert(session_data).execute()
        
        # Retourner le nœud racine
        root_node = DT_TREE.get("root", {})
        
        return {
            "session": result.data[0],
            "current_node": root_node,
            "message": "Session démarrée"
        }
    except Exception as e:
        # Fallback sans DB
        return {
            "session": {"id": str(uuid.uuid4()), "organization_id": organization_id},
            "current_node": DT_TREE.get("root", {}),
            "message": "Session démarrée (mode local)"
        }


@app.post("/api/chat/message")
async def send_chat_message(message: ChatMessage):
    """Envoyer un message / naviguer dans l'arbre"""
    try:
        # Récupérer le nœud demandé
        node = DT_TREE.get(message.node_id)
        
        if not node:
            raise HTTPException(status_code=404, detail=f"Nœud non trouvé: {message.node_id}")
        
        # Logger dans la session si elle existe
        if message.session_id:
            try:
                # Mettre à jour la session
                supabase.table("conversation_sessions").update({
                    "last_activity_at": datetime.now(timezone.utc).isoformat(),
                    "total_messages": supabase.rpc("increment_messages", {"session_id": message.session_id}).execute()
                }).eq("id", message.session_id).execute()
                
                # Logger le message
                log_data = {
                    "session_id": message.session_id,
                    "log_type": "navigation",
                    "content": f"Navigation vers: {node.get('label', message.node_id)}",
                    "decision_tree_path": [message.node_id],
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
                supabase.table("session_logs").insert(log_data).execute()
            except:
                pass  # Continuer même si le logging échoue
        
        return {
            "current_node": node,
            "session_id": message.session_id
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/chat/tree")
async def get_decision_tree():
    """Récupérer l'arbre de décision complet"""
    return {"tree": DT_TREE, "total_nodes": len(DT_TREE)}


# =============================================================================
# ROUTES - SESSIONS (Vue Assureur)
# =============================================================================

@app.get("/api/sessions")
async def list_sessions(
    organization_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50
):
    """Liste les sessions de conversation"""
    try:
        query = supabase.table("conversation_sessions").select(
            "*, users(email, first_name, last_name), organizations(name)"
        )
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("status", status)
        
        result = query.order("started_at", desc=True).limit(limit).execute()
        
        return {"sessions": result.data, "total": len(result.data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    """Détails d'une session avec tous les logs"""
    try:
        # Session
        session = supabase.table("conversation_sessions").select(
            "*, users(email, first_name, last_name), organizations(name)"
        ).eq("id", session_id).single().execute()
        
        # Logs
        logs = supabase.table("session_logs").select("*").eq("session_id", session_id).order("timestamp").execute()
        
        return {
            "session": session.data,
            "logs": logs.data,
            "total_logs": len(logs.data)
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Session non trouvée: {e}")


@app.post("/api/sessions/{session_id}/feedback")
async def add_session_feedback(session_id: str, feedback: SessionFeedback):
    """Ajouter un feedback à une session"""
    try:
        data = {
            "user_feedback": feedback.feedback,
            "feedback_comment": feedback.comment,
            "feedback_at": datetime.now(timezone.utc).isoformat(),
            "status": "feedback_received"
        }
        
        result = supabase.table("conversation_sessions").update(data).eq("id", session_id).execute()
        return {"session": result.data[0], "message": "Feedback enregistré"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/sessions/stats")
async def get_sessions_stats(organization_id: Optional[str] = None):
    """Statistiques des sessions"""
    try:
        query = supabase.table("conversation_sessions").select("status, user_feedback")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        
        # Calculer les stats
        total = len(result.data)
        by_status = {}
        by_feedback = {}
        
        for s in result.data:
            status = s.get("status", "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            
            fb = s.get("user_feedback")
            if fb:
                by_feedback[fb] = by_feedback.get(fb, 0) + 1
        
        return {
            "total": total,
            "by_status": by_status,
            "by_feedback": by_feedback
        }
    except Exception as e:
        return {"total": 0, "by_status": {}, "by_feedback": {}, "error": str(e)}


# =============================================================================
# ROUTES - PIPELINES
# =============================================================================

@app.get("/api/pipelines")
async def list_pipelines(organization_id: Optional[str] = None, status: Optional[str] = None):
    """Liste les jobs de pipeline"""
    try:
        query = supabase.table("pipeline_jobs").select(
            "*, documents(filename), organizations(name)"
        )
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("status", status)
        
        result = query.order("created_at", desc=True).limit(50).execute()
        
        return {"pipelines": result.data, "total": len(result.data)}
    except Exception as e:
        return {"pipelines": [], "total": 0, "error": str(e)}


@app.get("/api/pipelines/stats")
async def get_pipeline_stats(organization_id: Optional[str] = None):
    """Statistiques des pipelines"""
    try:
        query = supabase.table("pipeline_jobs").select("status, job_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        
        by_status = {}
        by_type = {}
        
        for p in result.data:
            status = p.get("status", "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            
            jtype = p.get("job_type", "unknown")
            by_type[jtype] = by_type.get(jtype, 0) + 1
        
        return {
            "total": len(result.data),
            "by_status": by_status,
            "by_type": by_type
        }
    except Exception as e:
        return {"total": 0, "by_status": {}, "by_type": {}, "error": str(e)}


@app.get("/api/documents")
async def list_documents(organization_id: Optional[str] = None, status: Optional[str] = None):
    """Liste les documents"""
    try:
        query = supabase.table("documents").select("*, organizations(name)")
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("pipeline_status", status)
        
        result = query.order("created_at", desc=True).limit(100).execute()
        
        return {"documents": result.data, "total": len(result.data)}
    except Exception as e:
        return {"documents": [], "total": 0, "error": str(e)}


# =============================================================================
# ROUTES - KNOWLEDGE GRAPH
# =============================================================================

@app.get("/api/knowledge-graph")
async def get_knowledge_graph(organization_id: Optional[str] = None):
    """Récupérer le Knowledge Graph"""
    try:
        nodes_query = supabase.table("kg_nodes").select("*")
        edges_query = supabase.table("kg_edges").select("*")
        
        if organization_id:
            nodes_query = nodes_query.eq("organization_id", organization_id)
            edges_query = edges_query.eq("organization_id", organization_id)
        
        nodes = nodes_query.execute()
        edges = edges_query.execute()
        
        return {
            "nodes": nodes.data,
            "edges": edges.data,
            "stats": {
                "total_nodes": len(nodes.data),
                "total_edges": len(edges.data)
            }
        }
    except Exception as e:
        # Fallback avec données locales
        from tests.test_kg_dt_visualization import KG_NODES, KG_EDGES
        return {
            "nodes": KG_NODES,
            "edges": KG_EDGES,
            "stats": {
                "total_nodes": len(KG_NODES),
                "total_edges": len(KG_EDGES)
            },
            "source": "local"
        }


# =============================================================================
# HEALTH CHECK
# =============================================================================

@app.get("/api/health")
async def health_check():
    """Vérification de l'état du service"""
    try:
        # Test connexion Supabase
        supabase.table("organizations").select("id").limit(1).execute()
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {str(e)[:50]}"
    
    return {
        "status": "healthy",
        "database": db_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "version": "2.0.0"
    }


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
