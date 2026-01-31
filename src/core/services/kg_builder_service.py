"""
Service de construction du Knowledge Graph

Construit et met à jour le graphe de connaissances à partir des extractions validées.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum

from src.infrastructure.database.supabase_client import db


class NodeType(str, Enum):
    """Types de nœuds du Knowledge Graph"""
    PRODUCT = "product"
    GUARANTEE = "guarantee"
    EXCLUSION = "exclusion"
    CONDITION = "condition"
    BENEFICIARY = "beneficiary"
    COVERAGE_TYPE = "coverage_type"
    AMOUNT = "amount"
    RATE = "rate"
    WAITING_PERIOD = "waiting_period"
    CONVENTION = "convention"
    CATEGORY = "category"


class EdgeType(str, Enum):
    """Types de relations dans le Knowledge Graph"""
    COVERS = "covers"  # product -> guarantee
    EXCLUDES = "excludes"  # product/guarantee -> exclusion
    REQUIRES = "requires"  # guarantee -> condition
    HAS_AMOUNT = "has_amount"  # guarantee -> amount
    HAS_RATE = "has_rate"  # guarantee -> rate
    APPLIES_TO = "applies_to"  # guarantee -> beneficiary
    PART_OF = "part_of"  # sub-guarantee -> guarantee
    BELONGS_TO = "belongs_to"  # product -> convention
    HAS_CATEGORY = "has_category"  # guarantee -> category
    DEPENDS_ON = "depends_on"  # guarantee -> condition
    REPLACES = "replaces"  # guarantee -> guarantee (historique)


@dataclass
class KGNode:
    """Nœud du Knowledge Graph"""
    name: str
    node_type: NodeType
    properties: Dict[str, Any] = field(default_factory=dict)
    source_document_id: Optional[str] = None
    source_guarantee_id: Optional[str] = None


@dataclass
class KGEdge:
    """Arête du Knowledge Graph"""
    source_name: str
    target_name: str
    edge_type: EdgeType
    properties: Dict[str, Any] = field(default_factory=dict)
    weight: float = 1.0


@dataclass
class KGBuildResult:
    """Résultat de la construction du KG"""
    nodes_created: int
    edges_created: int
    nodes_updated: int
    errors: List[str]


class KnowledgeGraphBuilder:
    """Service de construction du Knowledge Graph"""
    
    def __init__(self, organization_id: str):
        self.organization_id = organization_id
        self._node_cache: Dict[str, str] = {}  # name -> id mapping
    
    async def build_from_document(self, document_id: str) -> KGBuildResult:
        """
        Construit le KG à partir d'un document validé.
        Extrait les garanties et crée les nœuds/arêtes correspondants.
        """
        nodes_created = 0
        edges_created = 0
        nodes_updated = 0
        errors = []
        
        try:
            # Récupérer le document
            doc = db.get_document(document_id)
            if not doc:
                return KGBuildResult(0, 0, 0, ["Document not found"])
            
            # Vérifier le statut
            if doc.get("pipeline_status") not in ["validated", "ai_completed", "human_review"]:
                return KGBuildResult(0, 0, 0, ["Document not validated yet"])
            
            # Mettre à jour le statut
            db.update_document_pipeline_status(document_id, "kg_processing")
            
            # Récupérer les garanties validées
            guarantees = db.get_guarantees_by_document(document_id)
            
            # Créer le nœud produit
            product_name = doc.get("product_name") or doc.get("file_name", "Unknown Product")
            product_node = await self._create_or_update_node(
                name=product_name,
                node_type=NodeType.PRODUCT,
                properties={
                    "product_code": doc.get("product_code"),
                    "document_type": doc.get("document_type"),
                    "effective_date": doc.get("effective_date"),
                    "source_document": doc.get("file_name")
                },
                source_document_id=document_id
            )
            if product_node:
                nodes_created += 1
            
            # Nœud convention si applicable
            convention = doc.get("convention_collective")
            if convention:
                conv_node = await self._create_or_update_node(
                    name=convention,
                    node_type=NodeType.CONVENTION,
                    properties={"name": convention}
                )
                if conv_node:
                    nodes_created += 1
                    await self._create_edge(product_name, convention, EdgeType.BELONGS_TO)
                    edges_created += 1
            
            # Traiter chaque garantie
            for guarantee in guarantees:
                result = await self._process_guarantee(
                    guarantee=guarantee,
                    product_name=product_name,
                    document_id=document_id
                )
                nodes_created += result.get("nodes", 0)
                edges_created += result.get("edges", 0)
                if result.get("error"):
                    errors.append(result["error"])
            
            # Récupérer et traiter les exclusions
            exclusions = db.get_exclusions_by_document(document_id)
            for exclusion in exclusions:
                result = await self._process_exclusion(
                    exclusion=exclusion,
                    product_name=product_name,
                    document_id=document_id
                )
                nodes_created += result.get("nodes", 0)
                edges_created += result.get("edges", 0)
            
            # Mettre à jour le statut
            db.update_document_pipeline_status(document_id, "completed")
            
            return KGBuildResult(
                nodes_created=nodes_created,
                edges_created=edges_created,
                nodes_updated=nodes_updated,
                errors=errors
            )
            
        except Exception as e:
            db.update_document_pipeline_status(document_id, "error", str(e))
            return KGBuildResult(0, 0, 0, [str(e)])
    
    async def _process_guarantee(
        self,
        guarantee: dict,
        product_name: str,
        document_id: str
    ) -> dict:
        """Traite une garantie et crée les nœuds/arêtes correspondants"""
        nodes = 0
        edges = 0
        
        guarantee_name = guarantee.get("name", "")
        if not guarantee_name:
            return {"nodes": 0, "edges": 0, "error": "Guarantee has no name"}
        
        # Nœud garantie
        guarantee_node = await self._create_or_update_node(
            name=guarantee_name,
            node_type=NodeType.GUARANTEE,
            properties={
                "code": guarantee.get("code"),
                "description": guarantee.get("description"),
                "coverage_type": guarantee.get("coverage_type"),
                "category": guarantee.get("category"),
                "sub_category": guarantee.get("sub_category"),
                "source_section": guarantee.get("source_section"),
                "confidence": guarantee.get("extraction_confidence")
            },
            source_document_id=document_id,
            source_guarantee_id=guarantee.get("id")
        )
        nodes += 1
        
        # Lien produit -> garantie
        await self._create_edge(product_name, guarantee_name, EdgeType.COVERS)
        edges += 1
        
        # Catégorie
        category = guarantee.get("category")
        if category:
            await self._create_or_update_node(
                name=category,
                node_type=NodeType.CATEGORY,
                properties={"name": category}
            )
            nodes += 1
            await self._create_edge(guarantee_name, category, EdgeType.HAS_CATEGORY)
            edges += 1
        
        # Montant
        amount = guarantee.get("amount")
        if amount:
            amount_name = f"{guarantee_name}::montant::{amount}"
            await self._create_or_update_node(
                name=amount_name,
                node_type=NodeType.AMOUNT,
                properties={
                    "value": amount,
                    "base_calculation": guarantee.get("base_calculation"),
                    "limit": guarantee.get("limit_amount"),
                    "ceiling": guarantee.get("ceiling")
                }
            )
            nodes += 1
            await self._create_edge(guarantee_name, amount_name, EdgeType.HAS_AMOUNT)
            edges += 1
        
        # Taux
        rate = guarantee.get("rate")
        if rate:
            rate_name = f"{guarantee_name}::taux::{rate}"
            await self._create_or_update_node(
                name=rate_name,
                node_type=NodeType.RATE,
                properties={"value": rate}
            )
            nodes += 1
            await self._create_edge(guarantee_name, rate_name, EdgeType.HAS_RATE)
            edges += 1
        
        # Délai de carence
        waiting_period = guarantee.get("waiting_period")
        if waiting_period:
            wp_name = f"{guarantee_name}::carence::{waiting_period}"
            await self._create_or_update_node(
                name=wp_name,
                node_type=NodeType.WAITING_PERIOD,
                properties={"value": waiting_period}
            )
            nodes += 1
            await self._create_edge(guarantee_name, wp_name, EdgeType.REQUIRES)
            edges += 1
        
        # Conditions
        conditions = guarantee.get("other_conditions", [])
        if isinstance(conditions, str):
            try:
                conditions = json.loads(conditions)
            except:
                conditions = [conditions]
        
        for i, condition in enumerate(conditions):
            if condition:
                cond_name = f"{guarantee_name}::condition::{i}"
                await self._create_or_update_node(
                    name=cond_name,
                    node_type=NodeType.CONDITION,
                    properties={"description": condition}
                )
                nodes += 1
                await self._create_edge(guarantee_name, cond_name, EdgeType.REQUIRES)
                edges += 1
        
        return {"nodes": nodes, "edges": edges}
    
    async def _process_exclusion(
        self,
        exclusion: dict,
        product_name: str,
        document_id: str
    ) -> dict:
        """Traite une exclusion"""
        nodes = 0
        edges = 0
        
        description = exclusion.get("description", "")
        if not description:
            return {"nodes": 0, "edges": 0}
        
        exclusion_name = f"exclusion::{description[:50]}"
        
        await self._create_or_update_node(
            name=exclusion_name,
            node_type=NodeType.EXCLUSION,
            properties={
                "description": description,
                "category": exclusion.get("category")
            },
            source_document_id=document_id
        )
        nodes += 1
        
        # Lien avec la garantie concernée
        related_guarantee = exclusion.get("related_guarantee")
        if related_guarantee:
            await self._create_edge(related_guarantee, exclusion_name, EdgeType.EXCLUDES)
            edges += 1
        else:
            # Lien avec le produit
            await self._create_edge(product_name, exclusion_name, EdgeType.EXCLUDES)
            edges += 1
        
        return {"nodes": nodes, "edges": edges}
    
    async def _create_or_update_node(
        self,
        name: str,
        node_type: NodeType,
        properties: dict,
        source_document_id: Optional[str] = None,
        source_guarantee_id: Optional[str] = None
    ) -> Optional[str]:
        """Crée ou met à jour un nœud dans Supabase"""
        # Vérifier le cache
        if name in self._node_cache:
            return self._node_cache[name]
        
        # Vérifier si le nœud existe déjà
        existing = db.get_kg_nodes(self.organization_id, node_type=node_type.value, name=name)
        
        if existing:
            # Nœud existe déjà - récupérer son ID
            node_id = existing[0].get("node_id", existing[0].get("id"))
            db.update_kg_node(self.organization_id, node_id, {"properties": properties})
            self._node_cache[name] = node_id
            return node_id
        
        # Créer le nœud dans Supabase
        node = db.create_kg_node(
            organization_id=self.organization_id,
            name=name,
            node_type=node_type.value,
            properties=properties,
            source_document_id=source_document_id,
            source_guarantee_id=source_guarantee_id
        )
        
        if node:
            node_id = node.get("node_id", node.get("id"))
            self._node_cache[name] = node_id
            return node_id
        
        return None
    
    async def _create_edge(
        self,
        source_name: str,
        target_name: str,
        edge_type: EdgeType,
        properties: dict = None,
        weight: float = 1.0
    ) -> Optional[str]:
        """Crée une arête entre deux nœuds dans Supabase"""
        # Récupérer les IDs des nœuds depuis le cache
        source_id = self._node_cache.get(source_name)
        target_id = self._node_cache.get(target_name)
        
        if not source_id:
            # Chercher dans Supabase
            nodes = db.get_kg_nodes(self.organization_id, name=source_name)
            if nodes:
                source_id = nodes[0].get("node_id", nodes[0].get("id"))
                self._node_cache[source_name] = source_id
        
        if not target_id:
            nodes = db.get_kg_nodes(self.organization_id, name=target_name)
            if nodes:
                target_id = nodes[0].get("node_id", nodes[0].get("id"))
                self._node_cache[target_name] = target_id
        
        if not source_id or not target_id:
            return None
        
        # Créer l'arête dans Supabase
        edge = db.create_kg_edge(
            organization_id=self.organization_id,
            source_node_id=source_id,
            target_node_id=target_id,
            edge_type=edge_type.value,
            properties=properties or {},
            weight=weight
        )
        
        return edge.get("id") if edge else None
    
    async def get_guarantee_subgraph(self, guarantee_name: str) -> dict:
        """Récupère le sous-graphe d'une garantie"""
        nodes = db.get_kg_nodes(self.organization_id, name=guarantee_name)
        if not nodes:
            return {"nodes": [], "edges": []}
        
        node_id = nodes[0]["id"]
        edges = db.get_kg_edges(self.organization_id, source_node_id=node_id)
        
        # Récupérer tous les nœuds cibles
        target_ids = [e["target_node_id"] for e in edges]
        all_nodes = [nodes[0]]
        
        for target_id in target_ids:
            target_nodes = db.supabase.table("kg_nodes").select("*").eq("id", target_id).execute()
            if target_nodes.data:
                all_nodes.extend(target_nodes.data)
        
        return {
            "nodes": all_nodes,
            "edges": edges
        }
    
    def export_to_json(self) -> dict:
        """Exporte le Knowledge Graph complet en JSON"""
        kg = db.get_full_knowledge_graph(self.organization_id)
        return {
            "organization_id": self.organization_id,
            "exported_at": datetime.now().isoformat(),
            "nodes": kg["nodes"],
            "edges": kg["edges"],
            "statistics": db.get_kg_statistics(self.organization_id)
        }


async def build_kg_for_document(document_id: str, organization_id: str) -> KGBuildResult:
    """Fonction utilitaire pour construire le KG d'un document"""
    builder = KnowledgeGraphBuilder(organization_id)
    return await builder.build_from_document(document_id)
