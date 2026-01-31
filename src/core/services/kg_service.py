"""
Service de gestion du Knowledge Graph
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional
import hashlib

from src.config import settings
from src.core.domain import KnowledgeGraph, KGNode, KGEdge
from src.infrastructure.database import db


class KnowledgeGraphService:
    """Service de gestion du Knowledge Graph"""
    
    def __init__(self):
        self.kg_path = Path(settings.knowledge_graph_path)
        self.kg_path.mkdir(parents=True, exist_ok=True)
        
        # Initialiser le nœud racine AGRICA si nécessaire
        self._ensure_root_node()
    
    def _ensure_root_node(self):
        """S'assure que le nœud racine AGRICA existe"""
        try:
            nodes = db.get_kg_nodes(node_type="organization")
            agrica_exists = any(n.get("id") == "agrica" for n in nodes)
            
            if not agrica_exists:
                db.save_kg_node({
                    "id": "agrica",
                    "type": "organization",
                    "label": "AGRICA",
                    "properties": {
                        "description": "Groupe de protection sociale du monde agricole",
                        "created_at": datetime.utcnow().isoformat(),
                    },
                })
        except:
            pass  # Supabase peut ne pas être disponible
    
    def get_full_graph(self) -> dict:
        """Récupère le Knowledge Graph complet"""
        try:
            return db.get_full_knowledge_graph()
        except:
            # Fallback: charger depuis fichier local
            return self._load_local_kg()
    
    def _load_local_kg(self) -> dict:
        """Charge le KG depuis fichier local"""
        kg_file = Path("output_corpus_analysis/knowledge_graph.json")
        if kg_file.exists():
            with open(kg_file, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"nodes": [], "edges": [], "metadata": {}}
    
    def get_decision_tree(self) -> dict:
        """Génère l'arbre de décision à partir du KG"""
        kg = self.get_full_graph()
        
        tree = {
            "id": "root",
            "type": "decision",
            "question": "Quel type de couverture recherchez-vous?",
            "children": []
        }
        
        # Classifier les produits par type de couverture
        coverages = {"Santé": [], "Prévoyance": [], "Retraite": [], "Autre": []}
        
        for node in kg.get("nodes", []):
            if node.get("type") == "product":
                label = node.get("label", "").lower()
                props = node.get("properties", {})
                
                if "santé" in label or "sante" in label:
                    category = "Santé"
                elif "prévoyance" in label or "prevoyance" in label:
                    category = "Prévoyance"
                elif "retraite" in label:
                    category = "Retraite"
                else:
                    category = "Autre"
                
                coverages[category].append({
                    "id": node["id"],
                    "name": node.get("label", ""),
                    "document_id": props.get("document_id", ""),
                    "document_type": props.get("document_type", ""),
                })
        
        # Construire l'arbre
        for coverage_type, products in coverages.items():
            if products:
                branch = {
                    "id": f"coverage_{coverage_type.lower()}",
                    "type": "decision",
                    "question": f"Quel produit {coverage_type} vous intéresse?",
                    "coverage_type": coverage_type,
                    "products_count": len(products),
                    "children": products[:20],  # Limiter
                }
                tree["children"].append(branch)
        
        return tree
    
    def get_statistics(self) -> dict:
        """Récupère les statistiques du KG"""
        kg = self.get_full_graph()
        
        nodes = kg.get("nodes", [])
        edges = kg.get("edges", [])
        
        node_types = {}
        for node in nodes:
            t = node.get("type", "unknown")
            node_types[t] = node_types.get(t, 0) + 1
        
        edge_types = {}
        for edge in edges:
            t = edge.get("type", "unknown")
            edge_types[t] = edge_types.get(t, 0) + 1
        
        return {
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "nodes_by_type": node_types,
            "edges_by_type": edge_types,
            "products": node_types.get("product", 0),
            "guarantees": node_types.get("guarantee", 0),
            "exclusions": node_types.get("exclusion", 0),
        }
    
    def export_to_json(self, output_path: Optional[str] = None) -> str:
        """Exporte le KG en JSON"""
        kg = self.get_full_graph()
        
        if output_path is None:
            output_path = str(self.kg_path / f"kg_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json")
        
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(kg, f, indent=2, ensure_ascii=False)
        
        return output_path
    
    def rebuild_from_documents(self) -> dict:
        """Reconstruit le KG à partir de tous les documents"""
        # Effacer l'ancien KG
        db.clear_knowledge_graph()
        
        # Recréer le nœud racine
        self._ensure_root_node()
        
        # Récupérer tous les documents validés
        documents = db.get_documents(status="validated")
        
        stats = {"products": 0, "guarantees": 0, "exclusions": 0}
        
        for doc in documents:
            analysis = doc.get("analysis", {})
            if isinstance(analysis, str):
                try:
                    analysis = json.loads(analysis)
                except:
                    continue
            
            product_name = analysis.get("produit", "")
            if not product_name:
                continue
            
            # Nœud produit
            product_hash = hashlib.md5(product_name.encode()).hexdigest()[:8]
            product_id = f"product_{product_hash}"
            
            db.save_kg_node({
                "id": product_id,
                "type": "product",
                "label": product_name[:80],
                "properties": {
                    "document_id": doc.get("id"),
                    "document_type": analysis.get("type_document", ""),
                },
            })
            stats["products"] += 1
            
            db.save_kg_edge({
                "id": f"agrica_{product_id}",
                "source": "agrica",
                "target": product_id,
                "type": "offers",
            })
            
            # Garanties
            for g in analysis.get("garanties", []):
                if isinstance(g, dict) and g.get("nom"):
                    g_hash = hashlib.md5(g["nom"].encode()).hexdigest()[:8]
                    g_id = f"guarantee_{g_hash}"
                    
                    db.save_kg_node({
                        "id": g_id,
                        "type": "guarantee",
                        "label": g["nom"][:60],
                        "properties": {"description": g.get("description", "")},
                    })
                    stats["guarantees"] += 1
                    
                    db.save_kg_edge({
                        "id": f"{product_id}_{g_id}",
                        "source": product_id,
                        "target": g_id,
                        "type": "includes",
                    })
            
            # Exclusions
            for exc in analysis.get("exclusions", [])[:5]:
                if isinstance(exc, str) and exc:
                    exc_hash = hashlib.md5(exc.encode()).hexdigest()[:8]
                    exc_id = f"exclusion_{exc_hash}"
                    
                    db.save_kg_node({
                        "id": exc_id,
                        "type": "exclusion",
                        "label": exc[:50],
                        "properties": {},
                    })
                    stats["exclusions"] += 1
                    
                    db.save_kg_edge({
                        "id": f"{product_id}_{exc_id}",
                        "source": product_id,
                        "target": exc_id,
                        "type": "excludes",
                    })
        
        return stats


# Instance singleton
kg_service = KnowledgeGraphService()
