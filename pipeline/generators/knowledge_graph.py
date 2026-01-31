"""
Générateur de Knowledge Graph - Crée un graphe de connaissances enrichi.

Ce module gère:
- La génération du Knowledge Graph depuis les extractions
- Les relations entre entités (garanties, conditions, exclusions)
- L'enrichissement via IA
- L'export et la persistance
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

try:
    import networkx as nx
except ImportError:
    nx = None

from ..models import (
    PipelineDocument,
    ProcessingStage,
    ExtractedInformation,
    InformationType,
)


@dataclass
class KGGeneratorConfig:
    """Configuration pour la génération du Knowledge Graph"""
    output_path: str = "./data/knowledge_graphs"
    use_ai_enrichment: bool = True
    ai_api_key: str = ""
    ai_model: str = "gemini-2.0-flash"
    merge_with_existing: bool = True  # Fusionner avec le KG existant
    existing_kg_path: Optional[str] = None


@dataclass
class KGEntity:
    """Entité dans le Knowledge Graph"""
    entity_id: str
    entity_type: str  # "product", "guarantee", "exclusion", "condition", "concept"
    name: str
    properties: dict[str, Any] = field(default_factory=dict)
    source_doc_id: str = ""
    confidence: float = 1.0


@dataclass
class KGRelation:
    """Relation entre entités"""
    relation_id: str
    source_id: str
    target_id: str
    relation_type: str  # "has_guarantee", "excludes", "requires", "limits", "applies_to"
    properties: dict[str, Any] = field(default_factory=dict)
    confidence: float = 1.0


KG_ENRICHMENT_PROMPT = """Tu es un expert en ontologie d'assurance.
Analyse les informations suivantes et génère un graphe de connaissances enrichi.

Pour chaque information, identifie:
1. Les entités (concepts, garanties, exclusions, conditions)
2. Les relations entre entités
3. Les propriétés de chaque entité

Types de relations possibles:
- has_guarantee: Un produit a une garantie
- excludes: Une garantie exclut une situation
- requires: Une garantie nécessite une condition
- limits: Une condition limite une garantie (plafond, franchise)
- applies_to: Une règle s'applique à une catégorie
- depends_on: Une garantie dépend d'une autre
- conflicts_with: Deux règles sont en conflit

Structure JSON attendue:
{
  "entities": [
    {
      "id": "unique_id",
      "type": "product|guarantee|exclusion|condition|concept",
      "name": "...",
      "properties": {...}
    }
  ],
  "relations": [
    {
      "id": "rel_id",
      "source": "entity_id",
      "target": "entity_id",
      "type": "relation_type",
      "properties": {...}
    }
  ]
}

INFORMATIONS À ANALYSER:
{extracted_info}

Génère le Knowledge Graph en JSON."""


class KnowledgeGraphGenerator:
    """
    Générateur de Knowledge Graph depuis les extractions.
    
    Fonctionnalités:
    - Construction du graphe depuis les extractions
    - Enrichissement IA des relations
    - Fusion avec graphes existants
    - Export multi-format
    """
    
    def __init__(self, config: Optional[KGGeneratorConfig] = None):
        self.config = config or KGGeneratorConfig()
        Path(self.config.output_path).mkdir(parents=True, exist_ok=True)
        
        if nx is None:
            raise ImportError(
                "networkx n'est pas installé. "
                "Installez-le avec: pip install networkx"
            )
        
        self.graph = nx.DiGraph()
        
        # Charger le graphe existant si configuré
        if self.config.merge_with_existing and self.config.existing_kg_path:
            self._load_existing_graph()
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Génère le Knowledge Graph pour un document.
        
        Args:
            document: Le document avec arbre de décision
            
        Returns:
            Le document avec KG généré
        """
        document.advance_stage(
            ProcessingStage.KG_GENERATION,
            "Génération Knowledge Graph"
        )
        
        try:
            if not document.extraction_result:
                raise ValueError("Pas de résultat d'extraction")
            
            # Générer le graphe
            if self.config.use_ai_enrichment and self.config.ai_api_key:
                self._generate_with_ai(document)
            else:
                self._generate_from_extraction(document)
            
            # Sauvegarder le graphe
            kg_path = self._save_graph(document)
            document.knowledge_graph_path = kg_path
            
            # Passer à la vérification de cohérence
            document.advance_stage(
                ProcessingStage.COHERENCE_CHECK,
                f"KG généré: {self.graph.number_of_nodes()} nœuds, "
                f"{self.graph.number_of_edges()} relations"
            )
            
            return document
            
        except Exception as e:
            document.log_error(
                ProcessingStage.KG_GENERATION,
                str(e),
                {}
            )
            raise
    
    def _generate_from_extraction(self, document: PipelineDocument) -> None:
        """Génère le graphe depuis les extractions"""
        extraction = document.extraction_result
        
        # Créer le nœud produit
        product_id = f"product_{extraction.product_code or document.doc_id}"
        self.graph.add_node(
            product_id,
            type="product",
            name=extraction.product_name,
            code=extraction.product_code,
            insurer=extraction.insurer,
            doc_id=document.doc_id,
            effective_date=extraction.effective_date,
        )
        
        # Ajouter les informations extraites
        for info in extraction.extracted_info:
            entity_id = f"{info.info_type.value}_{info.info_id}"
            
            self.graph.add_node(
                entity_id,
                type=info.info_type.value,
                name=info.title,
                content=info.content,
                confidence=info.confidence,
                validated=info.validated,
                **info.structured_data,
            )
            
            # Créer la relation avec le produit
            relation_type = self._get_relation_type(info.info_type)
            self.graph.add_edge(
                product_id,
                entity_id,
                relation_type=relation_type,
                source_section=info.source_section,
            )
            
            # Créer des relations entre garanties et conditions
            self._create_internal_relations(info, entity_id)
    
    def _get_relation_type(self, info_type: InformationType) -> str:
        """Détermine le type de relation basé sur le type d'info"""
        mapping = {
            InformationType.GUARANTEE: "has_guarantee",
            InformationType.EXCLUSION: "excludes",
            InformationType.CONDITION: "has_condition",
            InformationType.FRANCHISE: "has_franchise",
            InformationType.PLAFOND: "has_limit",
            InformationType.TARIF: "has_pricing",
            InformationType.DELAI: "has_delay",
            InformationType.PROCEDURE: "has_procedure",
            InformationType.DEFINITION: "defines",
        }
        return mapping.get(info_type, "related_to")
    
    def _create_internal_relations(
        self,
        info: ExtractedInformation,
        entity_id: str,
    ) -> None:
        """Crée des relations internes entre entités"""
        applies_to = info.structured_data.get("applies_to", [])
        conditions = info.structured_data.get("conditions", [])
        
        # Trouver les entités existantes correspondantes
        for node_id, attrs in self.graph.nodes(data=True):
            node_name = attrs.get("name", "").lower()
            
            for target in applies_to:
                if target.lower() in node_name:
                    self.graph.add_edge(
                        entity_id,
                        node_id,
                        relation_type="applies_to",
                    )
            
            for cond in conditions:
                if cond.lower() in node_name:
                    self.graph.add_edge(
                        entity_id,
                        node_id,
                        relation_type="requires",
                    )
    
    def _generate_with_ai(self, document: PipelineDocument) -> None:
        """Génère un graphe enrichi via IA"""
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.config.ai_api_key)
            model = genai.GenerativeModel(self.config.ai_model)
        except ImportError:
            self._generate_from_extraction(document)
            return
        
        extraction = document.extraction_result
        
        # Préparer les infos
        extracted_info = []
        for info in extraction.extracted_info:
            extracted_info.append({
                "type": info.info_type.value,
                "title": info.title,
                "content": info.content,
                "data": info.structured_data,
            })
        
        prompt = KG_ENRICHMENT_PROMPT.format(
            extracted_info=json.dumps(extracted_info, indent=2, ensure_ascii=False)
        )
        
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2}
        )
        
        # Parser et construire le graphe
        kg_data = self._parse_ai_response(response.text)
        
        if kg_data:
            self._build_graph_from_ai(kg_data, document)
        else:
            self._generate_from_extraction(document)
    
    def _parse_ai_response(self, response: str) -> Optional[dict]:
        """Parse la réponse JSON de l'IA"""
        import re
        response = response.strip()
        
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
        if json_match:
            response = json_match.group(1).strip()
        
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            return None
    
    def _build_graph_from_ai(self, data: dict, document: PipelineDocument) -> None:
        """Construit le graphe depuis les données IA"""
        # Ajouter les entités
        for entity in data.get("entities", []):
            self.graph.add_node(
                entity["id"],
                type=entity.get("type", "concept"),
                name=entity.get("name", ""),
                doc_id=document.doc_id,
                **entity.get("properties", {}),
            )
        
        # Ajouter les relations
        for relation in data.get("relations", []):
            if relation["source"] in self.graph and relation["target"] in self.graph:
                self.graph.add_edge(
                    relation["source"],
                    relation["target"],
                    relation_type=relation.get("type", "related_to"),
                    **relation.get("properties", {}),
                )
    
    def _load_existing_graph(self) -> None:
        """Charge un graphe existant"""
        path = Path(self.config.existing_kg_path)
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            for node in data.get("nodes", []):
                self.graph.add_node(node["id"], **node.get("properties", {}))
            
            for edge in data.get("edges", []):
                self.graph.add_edge(
                    edge["source"],
                    edge["target"],
                    **edge.get("properties", {}),
                )
    
    def _save_graph(self, document: PipelineDocument) -> str:
        """Sauvegarde le graphe"""
        path = Path(self.config.output_path) / f"{document.doc_id}_kg.json"
        
        # Convertir en format sérialisable
        data = {
            "metadata": {
                "doc_id": document.doc_id,
                "generated_at": datetime.now().isoformat(),
                "total_nodes": self.graph.number_of_nodes(),
                "total_edges": self.graph.number_of_edges(),
            },
            "nodes": [
                {"id": node, "properties": dict(attrs)}
                for node, attrs in self.graph.nodes(data=True)
            ],
            "edges": [
                {"source": u, "target": v, "properties": dict(attrs)}
                for u, v, attrs in self.graph.edges(data=True)
            ],
        }
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        return str(path)
    
    def query(
        self,
        entity_type: Optional[str] = None,
        relation_type: Optional[str] = None,
        name_contains: Optional[str] = None,
    ) -> list[dict]:
        """
        Interroge le Knowledge Graph.
        
        Args:
            entity_type: Filtrer par type d'entité
            relation_type: Filtrer par type de relation
            name_contains: Filtrer par nom (recherche partielle)
            
        Returns:
            Liste des résultats
        """
        results = []
        
        for node_id, attrs in self.graph.nodes(data=True):
            # Filtres
            if entity_type and attrs.get("type") != entity_type:
                continue
            if name_contains and name_contains.lower() not in attrs.get("name", "").lower():
                continue
            
            # Récupérer les relations
            relations = []
            for _, target, edge_attrs in self.graph.out_edges(node_id, data=True):
                if relation_type and edge_attrs.get("relation_type") != relation_type:
                    continue
                relations.append({
                    "target": target,
                    "relation_type": edge_attrs.get("relation_type"),
                })
            
            results.append({
                "id": node_id,
                "type": attrs.get("type"),
                "name": attrs.get("name"),
                "properties": {k: v for k, v in attrs.items() if k not in ["type", "name"]},
                "relations": relations,
            })
        
        return results
    
    def find_path(self, source_id: str, target_id: str) -> list[str]:
        """Trouve le chemin entre deux entités"""
        try:
            return nx.shortest_path(self.graph, source_id, target_id)
        except nx.NetworkXNoPath:
            return []
    
    def get_related_entities(
        self,
        entity_id: str,
        max_depth: int = 2,
    ) -> dict:
        """Récupère les entités liées à une entité"""
        if entity_id not in self.graph:
            return {"entity_id": entity_id, "related": []}
        
        related = []
        visited = set()
        
        def traverse(node_id: str, depth: int):
            if depth > max_depth or node_id in visited:
                return
            visited.add(node_id)
            
            for _, target, attrs in self.graph.out_edges(node_id, data=True):
                target_attrs = self.graph.nodes[target]
                related.append({
                    "id": target,
                    "name": target_attrs.get("name"),
                    "type": target_attrs.get("type"),
                    "relation": attrs.get("relation_type"),
                    "depth": depth,
                })
                traverse(target, depth + 1)
        
        traverse(entity_id, 1)
        
        return {
            "entity_id": entity_id,
            "entity_name": self.graph.nodes[entity_id].get("name"),
            "related": related,
        }
    
    def detect_conflicts(self) -> list[dict]:
        """Détecte les conflits potentiels dans le graphe"""
        conflicts = []
        
        # Chercher les exclusions qui touchent des garanties
        for node_id, attrs in self.graph.nodes(data=True):
            if attrs.get("type") == "exclusion":
                # Trouver ce qui est exclu
                for _, target, edge_attrs in self.graph.out_edges(node_id, data=True):
                    if edge_attrs.get("relation_type") == "excludes":
                        target_attrs = self.graph.nodes.get(target, {})
                        if target_attrs.get("type") == "guarantee":
                            conflicts.append({
                                "type": "exclusion_on_guarantee",
                                "exclusion": node_id,
                                "guarantee": target,
                                "description": f"L'exclusion '{attrs.get('name')}' "
                                              f"exclut la garantie '{target_attrs.get('name')}'"
                            })
        
        return conflicts
