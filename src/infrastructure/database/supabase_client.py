"""
Client Supabase v2 - Centralisation de toutes les opérations DB

Ce client gère:
- Documents et pipeline d'extraction
- Knowledge Graph (nœuds et relations)
- Arbre de décision
- Sessions et logs
- Feedback et escalations
- Pipeline jobs
"""

import hashlib
import json
from datetime import datetime
from typing import Optional, Any, List, Dict
from uuid import UUID

from supabase import create_client, Client

from src.config import settings


class SupabaseClient:
    """Client Supabase singleton pour toutes les opérations DB"""
    
    _instance: Optional["SupabaseClient"] = None
    _client: Optional[Client] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if self._client is None and settings.supabase_url and settings.supabase_key:
            self._client = create_client(
                settings.supabase_url,
                settings.supabase_key
            )
    
    @property
    def client(self) -> Client:
        if self._client is None:
            raise RuntimeError("Supabase client not initialized. Check SUPABASE_URL and SUPABASE_KEY.")
        return self._client
    
    def set_organization_context(self, org_id: str) -> None:
        """Configure le contexte RLS pour l'organisation"""
        self.client.postgrest.auth(f"app.current_org_id={org_id}")
    
    # =========================================================================
    # DOCUMENTS - Pipeline
    # =========================================================================
    
    def create_document(self, doc: dict) -> dict:
        """Crée un nouveau document pour le pipeline"""
        if "file_hash" not in doc and "extracted_text" in doc:
            doc["file_hash"] = hashlib.sha256(
                doc.get("extracted_text", "").encode()
            ).hexdigest()
        result = self.client.table("documents").insert(doc).execute()
        return result.data[0] if result.data else {}
    
    def get_document(self, doc_id: str) -> Optional[dict]:
        """Récupère un document par ID"""
        result = self.client.table("documents").select("*").eq("id", doc_id).execute()
        return result.data[0] if result.data else None
    
    def get_documents_by_status(
        self,
        status: str,
        organization_id: Optional[str] = None,
        limit: int = 100
    ) -> List[dict]:
        """Liste les documents par statut pipeline"""
        query = self.client.table("documents").select("*").eq("pipeline_status", status)
        if organization_id:
            query = query.eq("organization_id", organization_id)
        result = query.order("created_at", desc=True).limit(limit).execute()
        return result.data or []
    
    def update_document_pipeline_status(
        self,
        doc_id: str,
        status: str,
        error: Optional[str] = None
    ) -> dict:
        """Met à jour le statut pipeline d'un document"""
        updates = {
            "pipeline_status": status,
            "updated_at": datetime.utcnow().isoformat()
        }
        if status == "completed":
            updates["processed_at"] = datetime.utcnow().isoformat()
        if error:
            updates["pipeline_error"] = error
        result = self.client.table("documents").update(updates).eq("id", doc_id).execute()
        return result.data[0] if result.data else {}
    
    def update_document_ocr(
        self,
        doc_id: str,
        extracted_text: str,
        text_pages: List[dict],
        metadata: dict
    ) -> dict:
        """Met à jour le document avec les résultats OCR"""
        updates = {
            "extracted_text": extracted_text,
            "extracted_text_pages": text_pages,
            "ocr_metadata": metadata,
            "pipeline_status": "ocr_completed",
            "file_hash": hashlib.sha256(extracted_text.encode()).hexdigest(),
            "updated_at": datetime.utcnow().isoformat()
        }
        result = self.client.table("documents").update(updates).eq("id", doc_id).execute()
        return result.data[0] if result.data else {}
    
    def update_document_ai_extraction(
        self,
        doc_id: str,
        extraction: dict,
        confidence: float,
        model: str
    ) -> dict:
        """Met à jour le document avec les résultats d'analyse IA"""
        updates = {
            "ai_extraction": extraction,
            "ai_confidence": confidence,
            "ai_model_used": model,
            "pipeline_status": "ai_completed",
            "updated_at": datetime.utcnow().isoformat()
        }
        result = self.client.table("documents").update(updates).eq("id", doc_id).execute()
        return result.data[0] if result.data else {}
    
    def update_document_human_validation(
        self,
        doc_id: str,
        corrections: dict,
        validated_by: str,
        notes: Optional[str] = None
    ) -> dict:
        """Met à jour le document avec la validation humaine"""
        updates = {
            "human_corrections": corrections,
            "validated_by": validated_by,
            "validated_at": datetime.utcnow().isoformat(),
            "validation_notes": notes,
            "pipeline_status": "validated",
            "updated_at": datetime.utcnow().isoformat()
        }
        result = self.client.table("documents").update(updates).eq("id", doc_id).execute()
        return result.data[0] if result.data else {}
    
    def check_document_exists(self, file_hash: str) -> Optional[dict]:
        """Vérifie si un document existe déjà (déduplication)"""
        result = self.client.table("documents").select("id, filename, pipeline_status").eq("file_hash", file_hash).execute()
        return result.data[0] if result.data else None
    
    # =========================================================================
    # GUARANTEES
    # =========================================================================
    
    def create_guarantee(self, guarantee: dict) -> dict:
        """Crée une garantie"""
        result = self.client.table("guarantees").insert(guarantee).execute()
        return result.data[0] if result.data else {}
    
    def create_guarantees_batch(self, guarantees: List[dict]) -> List[dict]:
        """Crée plusieurs garanties"""
        if not guarantees:
            return []
        result = self.client.table("guarantees").insert(guarantees).execute()
        return result.data or []
    
    def get_guarantees_by_document(self, doc_id: str) -> List[dict]:
        """Récupère les garanties d'un document"""
        result = self.client.table("guarantees").select("*").eq("document_id", doc_id).execute()
        return result.data or []
    
    def get_guarantees_needing_review(self, organization_id: str) -> List[dict]:
        """Récupère les garanties nécessitant une review"""
        result = (
            self.client.table("guarantees")
            .select("*, documents(filename)")
            .eq("organization_id", organization_id)
            .eq("needs_review", True)
            .execute()
        )
        return result.data or []
    
    def validate_guarantee(
        self,
        guarantee_id: str,
        validated_by: str,
        updates: Optional[dict] = None
    ) -> dict:
        """Valide une garantie"""
        data = {
            "is_validated": True,
            "needs_review": False,
            "validated_by": validated_by,
            "validated_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }
        if updates:
            data.update(updates)
        result = self.client.table("guarantees").update(data).eq("id", guarantee_id).execute()
        return result.data[0] if result.data else {}
    
    # =========================================================================
    # EXCLUSIONS
    # =========================================================================
    
    def create_exclusion(self, exclusion: dict) -> dict:
        """Crée une exclusion"""
        result = self.client.table("exclusions").insert(exclusion).execute()
        return result.data[0] if result.data else {}
    
    def create_exclusions_batch(self, exclusions: List[dict]) -> List[dict]:
        """Crée plusieurs exclusions"""
        if not exclusions:
            return []
        result = self.client.table("exclusions").insert(exclusions).execute()
        return result.data or []
    
    def get_exclusions_by_document(self, doc_id: str) -> List[dict]:
        """Récupère les exclusions d'un document"""
        result = self.client.table("exclusions").select("*").eq("document_id", doc_id).execute()
        return result.data or []
    
    # =========================================================================
    # INFORMATION GAPS
    # =========================================================================
    
    def create_gap(self, gap: dict) -> dict:
        """Crée un gap d'information"""
        result = self.client.table("information_gaps").insert(gap).execute()
        return result.data[0] if result.data else {}
    
    def create_gaps_batch(self, gaps: List[dict]) -> List[dict]:
        """Crée plusieurs gaps"""
        if not gaps:
            return []
        result = self.client.table("information_gaps").insert(gaps).execute()
        return result.data or []
    
    def get_pending_gaps(
        self,
        organization_id: str,
        document_id: Optional[str] = None
    ) -> List[dict]:
        """Récupère les gaps en attente"""
        query = (
            self.client.table("information_gaps")
            .select("*, documents(filename), guarantees(name)")
            .eq("organization_id", organization_id)
            .eq("status", "pending")
        )
        if document_id:
            query = query.eq("document_id", document_id)
        result = query.order("severity").order("priority", desc=True).execute()
        return result.data or []
    
    def complete_gap(
        self,
        gap_id: str,
        value: str,
        completed_by: str,
        notes: Optional[str] = None
    ) -> dict:
        """Complète un gap"""
        updates = {
            "status": "completed",
            "completed_value": value,
            "completed_by": completed_by,
            "completed_at": datetime.utcnow().isoformat(),
            "completion_notes": notes,
            "updated_at": datetime.utcnow().isoformat()
        }
        result = self.client.table("information_gaps").update(updates).eq("id", gap_id).execute()
        return result.data[0] if result.data else {}
    
    # =========================================================================
    # KNOWLEDGE GRAPH - Nœuds
    # =========================================================================
    
    def create_kg_node(
        self,
        organization_id: str,
        name: str,
        node_type: str,
        properties: Optional[dict] = None,
        source_document_id: Optional[str] = None,
        source_guarantee_id: Optional[str] = None,
        description: Optional[str] = None
    ) -> dict:
        """Crée un nœud KG avec les paramètres nommés"""
        import hashlib
        # Générer un node_id unique basé sur le nom et le type
        node_id = hashlib.md5(f"{organization_id}:{node_type}:{name}".encode()).hexdigest()[:16]
        
        node = {
            "organization_id": organization_id,
            "node_id": node_id,
            "node_type": node_type,
            "label": name,
            "description": description or "",
            "properties": properties or {},
            "source_document_id": source_document_id,
            "source_guarantee_id": source_guarantee_id,
            "is_active": True
        }
        result = self.client.table("kg_nodes").upsert(
            node,
            on_conflict="organization_id,node_id"
        ).execute()
        return result.data[0] if result.data else {}
    
    def create_kg_nodes_batch(self, nodes: List[dict]) -> List[dict]:
        """Crée plusieurs nœuds KG"""
        if not nodes:
            return []
        result = self.client.table("kg_nodes").upsert(
            nodes,
            on_conflict="organization_id,node_id"
        ).execute()
        return result.data or []
    
    def get_kg_nodes(
        self,
        organization_id: str,
        node_type: Optional[str] = None,
        name: Optional[str] = None,
        limit: int = 10000
    ) -> List[dict]:
        """Récupère les nœuds KG (limite augmentée à 10000)"""
        query = self.client.table("kg_nodes").select("*").eq("organization_id", organization_id).eq("is_active", True)
        if node_type:
            query = query.eq("node_type", node_type)
        if name:
            query = query.eq("label", name)
        result = query.limit(limit).execute()
        # Ajouter "name" comme alias de "label" pour compatibilité
        nodes = result.data or []
        for n in nodes:
            n["name"] = n.get("label", "")
        return nodes
    
    def get_kg_node_by_id(self, organization_id: str, node_id: str) -> Optional[dict]:
        """Récupère un nœud KG par son ID"""
        result = (
            self.client.table("kg_nodes")
            .select("*")
            .eq("organization_id", organization_id)
            .eq("node_id", node_id)
            .execute()
        )
        return result.data[0] if result.data else None
    
    def update_kg_node(self, organization_id: str, node_id: str, updates: dict) -> dict:
        """Met à jour un nœud KG"""
        updates["updated_at"] = datetime.utcnow().isoformat()
        result = (
            self.client.table("kg_nodes")
            .update(updates)
            .eq("organization_id", organization_id)
            .eq("node_id", node_id)
            .execute()
        )
        return result.data[0] if result.data else {}
    
    def delete_kg_node(self, organization_id: str, node_id: str) -> bool:
        """Désactive un nœud KG (soft delete)"""
        result = (
            self.client.table("kg_nodes")
            .update({"is_active": False, "updated_at": datetime.utcnow().isoformat()})
            .eq("organization_id", organization_id)
            .eq("node_id", node_id)
            .execute()
        )
        return len(result.data) > 0 if result.data else False
    
    # =========================================================================
    # KNOWLEDGE GRAPH - Relations
    # =========================================================================
    
    def create_kg_edge(
        self,
        organization_id: str,
        source_node_id: str,
        target_node_id: str,
        edge_type: str,
        properties: Optional[dict] = None,
        weight: float = 1.0,
        source_document_id: Optional[str] = None
    ) -> dict:
        """Crée une relation KG avec paramètres nommés"""
        edge = {
            "organization_id": organization_id,
            "source_node_id": source_node_id,
            "target_node_id": target_node_id,
            "relation_type": edge_type,
            "properties": properties or {},
            "weight": weight,
            "source_document_id": source_document_id,
            "is_active": True
        }
        result = self.client.table("kg_edges").upsert(
            edge,
            on_conflict="organization_id,source_node_id,target_node_id,relation_type"
        ).execute()
        return result.data[0] if result.data else {}
    
    def create_kg_edges_batch(self, edges: List[dict]) -> List[dict]:
        """Crée plusieurs relations KG"""
        if not edges:
            return []
        result = self.client.table("kg_edges").upsert(
            edges,
            on_conflict="organization_id,source_node_id,target_node_id,relation_type"
        ).execute()
        return result.data or []
    
    def get_kg_edges(
        self,
        organization_id: str,
        source_node_id: Optional[str] = None,
        target_node_id: Optional[str] = None,
        relation_type: Optional[str] = None,
        limit: int = 10000
    ) -> List[dict]:
        """Récupère les relations KG (limite augmentée à 10000)"""
        query = self.client.table("kg_edges").select("*").eq("organization_id", organization_id).eq("is_active", True)
        if source_node_id:
            query = query.eq("source_node_id", source_node_id)
        if target_node_id:
            query = query.eq("target_node_id", target_node_id)
        if relation_type:
            query = query.eq("relation_type", relation_type)
        result = query.limit(limit).execute()
        return result.data or []
    
    def get_full_knowledge_graph(self, organization_id: str) -> dict:
        """Récupère le KG complet"""
        nodes = self.get_kg_nodes(organization_id)
        edges = self.get_kg_edges(organization_id)
        
        return {
            "nodes": nodes,
            "edges": edges,
            "metadata": {
                "total_nodes": len(nodes),
                "total_edges": len(edges),
                "node_types": list(set(n.get("node_type", "") for n in nodes)),
                "relation_types": list(set(e.get("relation_type", "") for e in edges)),
                "retrieved_at": datetime.utcnow().isoformat()
            }
        }
    
    def clear_knowledge_graph(self, organization_id: str) -> bool:
        """Supprime tout le KG d'une organisation (soft delete)"""
        now = datetime.utcnow().isoformat()
        self.client.table("kg_edges").update({"is_active": False}).eq("organization_id", organization_id).execute()
        self.client.table("kg_nodes").update({"is_active": False, "updated_at": now}).eq("organization_id", organization_id).execute()
        return True
    
    # =========================================================================
    # DECISION TREE
    # =========================================================================
    
    def create_dt_node(
        self,
        organization_id: str,
        node_id: str,
        node_type: str,
        label: str,
        parent_node_id: Optional[str] = None,
        description: Optional[str] = None,
        question_text: Optional[str] = None,
        answer_text: Optional[str] = None,
        options: Optional[List[dict]] = None,
        condition_field: Optional[str] = None,
        condition_operator: Optional[str] = None,
        condition_value: Optional[Any] = None,
        linked_guarantee_ids: Optional[List[str]] = None,
        linked_kg_nodes: Optional[List[str]] = None,
        sort_order: int = 0
    ) -> dict:
        """Crée un nœud d'arbre de décision avec paramètres nommés"""
        node = {
            "organization_id": organization_id,
            "node_id": node_id,
            "node_type": node_type,
            "label": label,
            "parent_node_id": parent_node_id,
            "description": description or question_text or "",
            "question_text": question_text,
            "answer_text": answer_text,
            "condition_field": condition_field,
            "condition_operator": condition_operator,
            "condition_value": condition_value,
            "linked_guarantee_ids": linked_guarantee_ids or [],
            "linked_kg_nodes": linked_kg_nodes or [],
            "sort_order": sort_order,
            "is_active": True
        }
        # Stocker les options dans answer_text ou description si présentes
        if options:
            node["description"] = json.dumps({"content": description or question_text, "options": options}, ensure_ascii=False)
        
        result = self.client.table("decision_tree_nodes").upsert(
            node,
            on_conflict="organization_id,node_id"
        ).execute()
        return result.data[0] if result.data else {}
    
    def create_dt_nodes_batch(self, nodes: List[dict]) -> List[dict]:
        """Crée plusieurs nœuds d'arbre de décision"""
        if not nodes:
            return []
        result = self.client.table("decision_tree_nodes").upsert(
            nodes,
            on_conflict="organization_id,node_id"
        ).execute()
        return result.data or []
    
    def get_decision_tree(
        self,
        organization_id: str,
        node_id: Optional[str] = None
    ) -> List[dict]:
        """Récupère l'arbre de décision complet ou un nœud spécifique"""
        query = (
            self.client.table("decision_tree_nodes")
            .select("*")
            .eq("organization_id", organization_id)
            .eq("is_active", True)
        )
        if node_id:
            query = query.eq("node_id", node_id)
        result = query.order("sort_order").execute()
        
        # Parser les options depuis description si présentes
        nodes = result.data or []
        for n in nodes:
            desc = n.get("description", "")
            if desc and desc.startswith("{"):
                try:
                    parsed = json.loads(desc)
                    if isinstance(parsed, dict) and "options" in parsed:
                        n["options"] = parsed["options"]
                        n["content"] = parsed.get("content", "")
                except:
                    n["options"] = []
                    n["content"] = desc
            else:
                n["options"] = []
                n["content"] = n.get("question_text") or desc
        return nodes
    
    def get_dt_children(self, organization_id: str, parent_node_id: Optional[str]) -> List[dict]:
        """Récupère les enfants d'un nœud de décision"""
        query = (
            self.client.table("decision_tree_nodes")
            .select("*")
            .eq("organization_id", organization_id)
            .eq("is_active", True)
        )
        if parent_node_id:
            query = query.eq("parent_node_id", parent_node_id)
        else:
            query = query.is_("parent_node_id", "null")
        result = query.order("sort_order").execute()
        return result.data or []
    
    def update_dt_node(self, organization_id: str, node_id: str, updates: dict) -> dict:
        """Met à jour un nœud de décision"""
        updates["updated_at"] = datetime.utcnow().isoformat()
        result = (
            self.client.table("decision_tree_nodes")
            .update(updates)
            .eq("organization_id", organization_id)
            .eq("node_id", node_id)
            .execute()
        )
        return result.data[0] if result.data else {}
    
    # =========================================================================
    # PIPELINE JOBS
    # =========================================================================
    
    def create_pipeline_job(
        self,
        organization_id: str,
        document_id: str,
        job_type: str,
        created_by: Optional[str] = None
    ) -> dict:
        """Crée un job de pipeline"""
        job = {
            "organization_id": organization_id,
            "document_id": document_id,
            "job_type": job_type,
            "status": "pending",
            "created_by": created_by
        }
        result = self.client.table("pipeline_jobs").insert(job).execute()
        return result.data[0] if result.data else {}
    
    def update_pipeline_job(
        self,
        job_id: str,
        status: str,
        current_stage: Optional[str] = None,
        progress: Optional[int] = None,
        result_data: Optional[dict] = None,
        error: Optional[str] = None
    ) -> dict:
        """Met à jour un job de pipeline"""
        updates = {
            "status": status,
            "updated_at": datetime.utcnow().isoformat()
        }
        if current_stage:
            updates["current_stage"] = current_stage
        if progress is not None:
            updates["progress_percent"] = progress
        if result_data:
            updates["result"] = result_data
        if error:
            updates["error_message"] = error
        if status == "running" and "started_at" not in updates:
            updates["started_at"] = datetime.utcnow().isoformat()
        if status in ["completed", "failed"]:
            updates["completed_at"] = datetime.utcnow().isoformat()
        
        result = self.client.table("pipeline_jobs").update(updates).eq("id", job_id).execute()
        return result.data[0] if result.data else {}
    
    def get_pipeline_job(self, job_id: str) -> Optional[dict]:
        """Récupère un job de pipeline"""
        result = self.client.table("pipeline_jobs").select("*, documents(filename)").eq("id", job_id).execute()
        return result.data[0] if result.data else None
    
    def get_pending_jobs(self, organization_id: Optional[str] = None) -> List[dict]:
        """Récupère les jobs en attente"""
        query = self.client.table("pipeline_jobs").select("*").eq("status", "pending")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        result = query.order("created_at").execute()
        return result.data or []
    
    # =========================================================================
    # SESSIONS & LOGS
    # =========================================================================
    
    def create_session(self, session: dict) -> dict:
        """Crée une session de conversation"""
        result = self.client.table("conversation_sessions").insert(session).execute()
        return result.data[0] if result.data else {}
    
    def get_session(self, session_id: str) -> Optional[dict]:
        """Récupère une session"""
        result = self.client.table("conversation_sessions").select("*").eq("id", session_id).execute()
        return result.data[0] if result.data else None
    
    def update_session(self, session_id: str, updates: dict) -> dict:
        """Met à jour une session"""
        result = self.client.table("conversation_sessions").update(updates).eq("id", session_id).execute()
        return result.data[0] if result.data else {}
    
    def create_log(self, log: dict) -> dict:
        """Crée un log de session"""
        result = self.client.table("session_logs").insert(log).execute()
        return result.data[0] if result.data else {}
    
    def get_session_logs(self, session_id: str) -> List[dict]:
        """Récupère les logs d'une session"""
        result = (
            self.client.table("session_logs")
            .select("*")
            .eq("session_id", session_id)
            .order("timestamp")
            .execute()
        )
        return result.data or []
    
    # =========================================================================
    # USERS & AUTH
    # =========================================================================
    
    def get_user_by_email(self, email: str) -> Optional[dict]:
        """Récupère un utilisateur par email"""
        result = self.client.table("users").select("*").eq("email", email).execute()
        return result.data[0] if result.data else None
    
    def get_user_by_id(self, user_id: str) -> Optional[dict]:
        """Récupère un utilisateur par ID"""
        result = self.client.table("users").select("*").eq("id", user_id).execute()
        return result.data[0] if result.data else None
    
    def create_user(self, user: dict) -> dict:
        """Crée un utilisateur"""
        result = self.client.table("users").insert(user).execute()
        return result.data[0] if result.data else {}
    
    def update_user(self, user_id: str, updates: dict) -> dict:
        """Met à jour un utilisateur"""
        updates["updated_at"] = datetime.utcnow().isoformat()
        result = self.client.table("users").update(updates).eq("id", user_id).execute()
        return result.data[0] if result.data else {}
    
    # =========================================================================
    # STATISTICS & ANALYTICS
    # =========================================================================
    
    def get_pipeline_statistics(self, organization_id: str) -> dict:
        """Récupère les statistiques du pipeline"""
        docs = (
            self.client.table("documents")
            .select("id, pipeline_status, completeness_score")
            .eq("organization_id", organization_id)
            .execute()
        )
        
        status_counts = {}
        total_completeness = 0
        for d in (docs.data or []):
            status = d.get("pipeline_status", "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
            total_completeness += d.get("completeness_score", 0)
        
        gaps = (
            self.client.table("information_gaps")
            .select("id, status, severity")
            .eq("organization_id", organization_id)
            .execute()
        )
        
        gaps_by_status = {}
        gaps_by_severity = {}
        for g in (gaps.data or []):
            status = g.get("status", "unknown")
            severity = g.get("severity", "unknown")
            gaps_by_status[status] = gaps_by_status.get(status, 0) + 1
            gaps_by_severity[severity] = gaps_by_severity.get(severity, 0) + 1
        
        return {
            "documents": {
                "total": len(docs.data or []),
                "by_status": status_counts,
                "avg_completeness": total_completeness / len(docs.data) if docs.data else 0
            },
            "information_gaps": {
                "total": len(gaps.data or []),
                "by_status": gaps_by_status,
                "by_severity": gaps_by_severity
            }
        }
    
    def get_kg_statistics(self, organization_id: str) -> dict:
        """Récupère les statistiques du Knowledge Graph"""
        nodes = self.client.table("kg_nodes").select("id, node_type").eq("organization_id", organization_id).eq("is_active", True).execute()
        edges = self.client.table("kg_edges").select("id, relation_type").eq("organization_id", organization_id).eq("is_active", True).execute()
        
        nodes_by_type = {}
        for n in (nodes.data or []):
            node_type = n.get("node_type", "unknown")
            nodes_by_type[node_type] = nodes_by_type.get(node_type, 0) + 1
        
        edges_by_type = {}
        for e in (edges.data or []):
            rel_type = e.get("relation_type", "unknown")
            edges_by_type[rel_type] = edges_by_type.get(rel_type, 0) + 1
        
        return {
            "nodes": {
                "total": len(nodes.data or []),
                "by_type": nodes_by_type
            },
            "edges": {
                "total": len(edges.data or []),
                "by_type": edges_by_type
            }
        }
    
    def get_pending_human_actions(self, organization_id: str) -> dict:
        """Récupère les actions humaines en attente"""
        # Documents en attente de review
        docs_review = (
            self.client.table("documents")
            .select("id, filename, created_at")
            .eq("organization_id", organization_id)
            .eq("pipeline_status", "human_review")
            .execute()
        )
        
        # Gaps en attente
        gaps_pending = (
            self.client.table("information_gaps")
            .select("id, field_name, question_for_human, severity, created_at")
            .eq("organization_id", organization_id)
            .eq("status", "pending")
            .execute()
        )
        
        # Garanties à valider
        guarantees_review = (
            self.client.table("guarantees")
            .select("id, name, created_at")
            .eq("organization_id", organization_id)
            .eq("needs_review", True)
            .execute()
        )
        
        return {
            "documents_to_review": docs_review.data or [],
            "gaps_to_complete": gaps_pending.data or [],
            "guarantees_to_validate": guarantees_review.data or [],
            "totals": {
                "documents": len(docs_review.data or []),
                "gaps": len(gaps_pending.data or []),
                "guarantees": len(guarantees_review.data or [])
            }
        }


# Instance singleton
db = SupabaseClient()
