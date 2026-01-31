"""
Service de construction de l'arbre de décision

Construit et met à jour l'arbre de décision à partir du Knowledge Graph.
L'arbre guide les conversations avec les assurés.
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum

from src.infrastructure.database.supabase_client import db


class DTNodeType(str, Enum):
    """Types de nœuds de l'arbre de décision"""
    ROOT = "root"  # Point d'entrée
    QUESTION = "question"  # Question à poser
    CONDITION = "condition"  # Condition à vérifier
    ANSWER = "answer"  # Réponse de l'utilisateur
    RESULT = "result"  # Résultat (garantie applicable)
    INFO = "info"  # Information à afficher
    REDIRECT = "redirect"  # Redirection vers un autre nœud


@dataclass
class DTNode:
    """Nœud de l'arbre de décision"""
    label: str
    node_type: DTNodeType
    content: str = ""  # Question ou texte à afficher
    options: List[Dict[str, Any]] = field(default_factory=list)  # Options de réponse
    condition_expression: str = ""  # Expression conditionnelle
    linked_guarantee_id: Optional[str] = None
    linked_kg_node_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DTBuildResult:
    """Résultat de la construction de l'arbre"""
    nodes_created: int
    nodes_updated: int
    depth: int
    errors: List[str]


class DecisionTreeBuilder:
    """Service de construction de l'arbre de décision"""
    
    def __init__(self, organization_id: str):
        self.organization_id = organization_id
        self._node_cache: Dict[str, str] = {}
    
    async def build_from_knowledge_graph(self) -> DTBuildResult:
        """
        Construit l'arbre de décision à partir du Knowledge Graph.
        Structure: Catégorie -> Sous-catégorie -> Garantie -> Détails
        """
        nodes_created = 0
        nodes_updated = 0
        errors = []
        max_depth = 0
        
        try:
            # Récupérer le KG complet
            kg = db.get_full_knowledge_graph(self.organization_id)
            
            if not kg["nodes"]:
                return DTBuildResult(0, 0, 0, ["No knowledge graph found"])
            
            # Créer le nœud racine
            root = await self._create_node(
                label="root",
                node_type=DTNodeType.ROOT,
                content="Bienvenue ! Comment puis-je vous aider ?",
                options=[
                    {"label": "Consulter mes garanties", "next": "categories"},
                    {"label": "Faire une simulation", "next": "simulation"},
                    {"label": "Déclarer un sinistre", "next": "sinistre"},
                    {"label": "Question générale", "next": "general"}
                ],
                parent_id=None
            )
            nodes_created += 1
            
            # Extraire les catégories uniques
            categories = self._extract_categories(kg["nodes"])
            
            # Créer le nœud de sélection de catégorie
            category_options = [
                {"label": cat, "next": f"cat_{cat.lower().replace(' ', '_')}"}
                for cat in categories
            ]
            category_options.append({"label": "Toutes les garanties", "next": "all_guarantees"})
            
            categories_node = await self._create_node(
                label="categories",
                node_type=DTNodeType.QUESTION,
                content="Quelle catégorie de garantie vous intéresse ?",
                options=category_options,
                parent_id=root["id"]
            )
            nodes_created += 1
            max_depth = max(max_depth, 2)
            
            # Pour chaque catégorie, créer une branche
            for category in categories:
                cat_label = f"cat_{category.lower().replace(' ', '_')}"
                
                # Récupérer les garanties de cette catégorie
                guarantees = self._get_guarantees_by_category(kg["nodes"], category)
                
                if guarantees:
                    # Créer le nœud de la catégorie
                    guarantee_options = [
                        {"label": g["name"], "next": f"guarantee_{g['id'][:8]}"}
                        for g in guarantees[:10]  # Limiter à 10 options
                    ]
                    
                    cat_node = await self._create_node(
                        label=cat_label,
                        node_type=DTNodeType.QUESTION,
                        content=f"Voici les garanties {category}. Laquelle vous intéresse ?",
                        options=guarantee_options,
                        parent_id=categories_node["id"]
                    )
                    nodes_created += 1
                    max_depth = max(max_depth, 3)
                    
                    # Pour chaque garantie, créer un nœud détail
                    for g in guarantees[:10]:
                        result = await self._create_guarantee_branch(
                            guarantee=g,
                            parent_id=cat_node["id"],
                            kg=kg
                        )
                        nodes_created += result.get("nodes", 0)
                        max_depth = max(max_depth, result.get("depth", 0))
            
            # Nœud "Toutes les garanties"
            all_guarantees = [n for n in kg["nodes"] if n.get("node_type") == "guarantee"]
            all_options = [
                {"label": g["name"], "next": f"guarantee_{g['id'][:8]}"}
                for g in all_guarantees[:20]
            ]
            
            await self._create_node(
                label="all_guarantees",
                node_type=DTNodeType.QUESTION,
                content="Voici toutes les garanties disponibles:",
                options=all_options,
                parent_id=categories_node["id"]
            )
            nodes_created += 1
            
            # Créer les branches utilitaires
            await self._create_utility_branches(root["id"])
            nodes_created += 3  # simulation, sinistre, general
            
            return DTBuildResult(
                nodes_created=nodes_created,
                nodes_updated=nodes_updated,
                depth=max_depth,
                errors=errors
            )
            
        except Exception as e:
            return DTBuildResult(0, 0, 0, [str(e)])
    
    async def _create_guarantee_branch(
        self,
        guarantee: dict,
        parent_id: str,
        kg: dict
    ) -> dict:
        """Crée une branche pour une garantie avec ses détails"""
        nodes = 0
        depth = 4
        
        g_label = f"guarantee_{guarantee['id'][:8]}"
        props = guarantee.get("properties", {})
        
        # Description de la garantie
        description = props.get("description", guarantee.get("name", ""))
        
        # Trouver les informations liées via les arêtes
        amount = self._find_related_info(kg, guarantee["id"], "has_amount")
        conditions = self._find_related_info(kg, guarantee["id"], "requires", multiple=True)
        exclusions = self._find_related_info(kg, guarantee["id"], "excludes", multiple=True)
        
        # Construire le contenu
        content_parts = [f"**{guarantee['name']}**\n\n{description}"]
        
        if amount:
            amount_props = amount.get("properties", {})
            content_parts.append(f"\n\n💰 **Montant**: {amount_props.get('value', 'N/A')}")
            if amount_props.get("base_calculation"):
                content_parts.append(f" (base: {amount_props['base_calculation']})")
            if amount_props.get("limit"):
                content_parts.append(f"\n📊 **Plafond**: {amount_props['limit']}")
        
        if conditions:
            content_parts.append("\n\n📋 **Conditions**:")
            for cond in conditions[:5]:
                cond_props = cond.get("properties", {})
                content_parts.append(f"\n- {cond_props.get('description', cond.get('name', ''))}")
        
        if exclusions:
            content_parts.append("\n\n⚠️ **Exclusions**:")
            for excl in exclusions[:5]:
                excl_props = excl.get("properties", {})
                content_parts.append(f"\n- {excl_props.get('description', excl.get('name', ''))}")
        
        content = "".join(content_parts)
        
        # Options de navigation
        options = [
            {"label": "Plus de détails", "next": f"{g_label}_details"},
            {"label": "Faire une simulation", "next": f"{g_label}_simulation"},
            {"label": "Retour aux catégories", "next": "categories"}
        ]
        
        guarantee_node = await self._create_node(
            label=g_label,
            node_type=DTNodeType.RESULT,
            content=content,
            options=options,
            parent_id=parent_id,
            linked_kg_node_id=guarantee["id"]
        )
        nodes += 1
        
        # Créer un nœud de détails supplémentaires
        details_content = f"Détails complets de la garantie {guarantee['name']}:\n\n"
        details_content += json.dumps(props, indent=2, ensure_ascii=False)
        
        await self._create_node(
            label=f"{g_label}_details",
            node_type=DTNodeType.INFO,
            content=details_content,
            options=[{"label": "Retour", "next": g_label}],
            parent_id=guarantee_node["id"]
        )
        nodes += 1
        depth = 5
        
        # Nœud de simulation
        await self._create_node(
            label=f"{g_label}_simulation",
            node_type=DTNodeType.QUESTION,
            content=f"Pour simuler votre remboursement {guarantee['name']}, j'ai besoin de quelques informations.",
            options=[
                {"label": "Commencer la simulation", "next": f"{g_label}_sim_start"},
                {"label": "Annuler", "next": g_label}
            ],
            parent_id=guarantee_node["id"]
        )
        nodes += 1
        
        return {"nodes": nodes, "depth": depth}
    
    async def _create_utility_branches(self, root_id: str):
        """Crée les branches utilitaires (simulation, sinistre, général)"""
        # Simulation
        await self._create_node(
            label="simulation",
            node_type=DTNodeType.QUESTION,
            content="Pour quelle garantie souhaitez-vous faire une simulation ?",
            options=[
                {"label": "Choisir une garantie", "next": "categories"},
                {"label": "Annuler", "next": "root"}
            ],
            parent_id=root_id
        )
        
        # Sinistre
        await self._create_node(
            label="sinistre",
            node_type=DTNodeType.INFO,
            content="Pour déclarer un sinistre, veuillez contacter votre assureur directement ou utiliser l'espace client en ligne.\n\n📞 Numéro: 01 XX XX XX XX\n📧 Email: sinistres@agrica.fr",
            options=[{"label": "Retour au menu", "next": "root"}],
            parent_id=root_id
        )
        
        # Général
        await self._create_node(
            label="general",
            node_type=DTNodeType.QUESTION,
            content="Quelle est votre question ?",
            options=[
                {"label": "Contacter un conseiller", "next": "contact"},
                {"label": "FAQ", "next": "faq"},
                {"label": "Retour", "next": "root"}
            ],
            parent_id=root_id
        )
    
    async def _create_node(
        self,
        label: str,
        node_type: DTNodeType,
        content: str,
        options: List[dict],
        parent_id: Optional[str],
        linked_guarantee_id: Optional[str] = None,
        linked_kg_node_id: Optional[str] = None,
        condition_expression: str = ""
    ) -> dict:
        """Crée un nœud dans l'arbre de décision via Supabase"""
        # Vérifier si le nœud existe déjà
        existing = db.get_decision_tree(self.organization_id, node_id=label)
        
        if existing:
            # Mettre à jour
            db.update_dt_node(
                self.organization_id,
                label,
                {"description": json.dumps({"content": content, "options": options}, ensure_ascii=False)}
            )
            return existing[0]
        
        # Déterminer l'ordre
        siblings = db.get_dt_children(self.organization_id, parent_id) if parent_id else []
        order = len(siblings)
        
        # Créer le nœud dans Supabase
        node = db.create_dt_node(
            organization_id=self.organization_id,
            node_id=label,  # Utiliser label comme node_id
            node_type=node_type.value,
            label=label,
            parent_node_id=parent_id,
            question_text=content,
            options=options,
            sort_order=order,
            linked_guarantee_ids=[linked_guarantee_id] if linked_guarantee_id else None,
            linked_kg_nodes=[linked_kg_node_id] if linked_kg_node_id else None
        )
        
        return node
    
    def _extract_categories(self, nodes: List[dict]) -> List[str]:
        """Extrait les catégories uniques des nœuds"""
        categories = set()
        for node in nodes:
            if node.get("node_type") == "category":
                categories.add(node.get("name", ""))
            elif node.get("node_type") == "guarantee":
                props = node.get("properties", {})
                if props.get("category"):
                    categories.add(props["category"])
        return sorted(list(categories - {""}))
    
    def _get_guarantees_by_category(self, nodes: List[dict], category: str) -> List[dict]:
        """Récupère les garanties d'une catégorie"""
        guarantees = []
        for node in nodes:
            if node.get("node_type") == "guarantee":
                props = node.get("properties", {})
                if props.get("category") == category:
                    guarantees.append(node)
        return guarantees
    
    def _find_related_info(
        self,
        kg: dict,
        node_id: str,
        edge_type: str,
        multiple: bool = False
    ) -> Any:
        """Trouve les informations liées via une arête"""
        results = []
        for edge in kg["edges"]:
            if edge.get("source_node_id") == node_id and edge.get("edge_type") == edge_type:
                target_id = edge.get("target_node_id")
                for node in kg["nodes"]:
                    if node.get("id") == target_id:
                        if not multiple:
                            return node
                        results.append(node)
        return results if multiple else None
    
    def export_tree(self) -> dict:
        """Exporte l'arbre de décision complet depuis Supabase"""
        nodes = db.get_decision_tree(self.organization_id)
        
        # Construire la structure hiérarchique
        root_nodes = [n for n in nodes if n.get("parent_node_id") is None]
        
        def build_tree(node):
            node_id = node.get("node_id", node.get("id"))
            children = [n for n in nodes if n.get("parent_node_id") == node_id]
            children.sort(key=lambda x: x.get("sort_order", 0))
            return {
                **node,
                "children": [build_tree(c) for c in children]
            }
        
        tree = [build_tree(r) for r in root_nodes]
        
        return {
            "organization_id": self.organization_id,
            "exported_at": datetime.now().isoformat(),
            "tree": tree,
            "total_nodes": len(nodes)
        }
    
    async def navigate(self, current_label: str = "root") -> dict:
        """Navigue dans l'arbre et retourne le nœud courant avec ses options (depuis Supabase)"""
        nodes = db.get_decision_tree(self.organization_id, node_id=current_label)
        
        if not nodes:
            # Retourner au root
            nodes = db.get_decision_tree(self.organization_id, node_id="root")
            if not nodes:
                return {"error": "Decision tree not found"}
        
        node = nodes[0]
        
        return {
            "node_id": node.get("node_id"),
            "label": node.get("label"),
            "type": node.get("node_type"),
            "content": node.get("content", node.get("question_text", "")),
            "options": node.get("options", []),
            "linked_guarantee_ids": node.get("linked_guarantee_ids", []),
            "linked_kg_nodes": node.get("linked_kg_nodes", [])
        }


async def build_decision_tree(organization_id: str) -> DTBuildResult:
    """Fonction utilitaire pour construire l'arbre de décision"""
    builder = DecisionTreeBuilder(organization_id)
    return await builder.build_from_knowledge_graph()
