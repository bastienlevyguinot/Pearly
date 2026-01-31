"""
Générateur d'arbre de décision - Génère des arbres au format OPA/Rego.

Ce module gère:
- La génération d'arbres de décision depuis les extractions
- L'export au format OPA Rego
- L'export au format JSON
- La validation de la structure
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional, Any

from ..models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
    DecisionTree,
    DecisionNode,
    ExtractedInformation,
    InformationType,
)


@dataclass
class TreeGeneratorConfig:
    """Configuration pour la génération d'arbre"""
    output_path: str = "./data/decision_trees"
    export_rego: bool = True
    export_json: bool = True
    use_ai_enhancement: bool = True
    ai_api_key: str = ""
    ai_model: str = "gemini-2.0-flash"


TREE_GENERATION_PROMPT = """Tu es un expert en logique métier d'assurance.
À partir des informations extraites suivantes, génère un arbre de décision structuré.

L'arbre doit permettre de répondre à la question: "Cette situation est-elle couverte?"

Structure de sortie JSON:
{
  "tree_name": "...",
  "description": "...",
  "guarantee_type": "sante|prevoyance|auto|habitation",
  "nodes": [
    {
      "id": "node_1",
      "type": "condition|result",
      "condition": {
        "field": "...",
        "operator": "eq|in|contains|gt|lt",
        "value": "..."
      },
      "result": {
        "decision": "covered|not_covered|partial|conditional",
        "amount": "...",
        "conditions": ["..."]
      },
      "children": ["node_2", "node_3"],
      "description": "..."
    }
  ]
}

INFORMATIONS EXTRAITES:
{extracted_info}

Génère un arbre de décision complet en JSON."""


class DecisionTreeGenerator:
    """
    Générateur d'arbres de décision depuis les extractions.
    
    Fonctionnalités:
    - Génération basée sur les règles extraites
    - Enhancement optionnel via IA
    - Export multi-format (JSON, OPA Rego)
    - Validation de structure
    """
    
    def __init__(self, config: Optional[TreeGeneratorConfig] = None):
        self.config = config or TreeGeneratorConfig()
        Path(self.config.output_path).mkdir(parents=True, exist_ok=True)
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Génère l'arbre de décision pour un document.
        
        Args:
            document: Le document validé
            
        Returns:
            Le document avec l'arbre généré
        """
        document.advance_stage(
            ProcessingStage.TREE_GENERATION,
            "Génération arbre de décision"
        )
        
        try:
            if not document.extraction_result:
                raise ValueError("Pas de résultat d'extraction")
            
            # Générer l'arbre
            if self.config.use_ai_enhancement and self.config.ai_api_key:
                tree = self._generate_with_ai(document)
            else:
                tree = self._generate_from_rules(document)
            
            # Sauvegarder l'arbre
            tree_path = self._save_tree(tree, document)
            document.decision_tree_path = tree_path
            
            # Passer à l'étape suivante
            document.advance_stage(
                ProcessingStage.KG_GENERATION,
                f"Arbre généré: {len(tree.nodes)} nœuds"
            )
            
            return document
            
        except Exception as e:
            document.log_error(
                ProcessingStage.TREE_GENERATION,
                str(e),
                {}
            )
            raise
    
    def _generate_from_rules(self, document: PipelineDocument) -> DecisionTree:
        """Génère un arbre basique depuis les règles extraites"""
        extraction = document.extraction_result
        product_name = extraction.product_name or document.filename
        product_code = extraction.product_code or "UNKNOWN"
        
        tree = DecisionTree(
            name=f"Arbre de décision - {product_name}",
            description=f"Arbre généré automatiquement depuis {document.filename}",
            product_code=product_code,
            guarantee_type=self._detect_guarantee_type(extraction),
            created_from_doc_id=document.doc_id,
        )
        
        # Nœud racine: type de demande
        root = DecisionNode(
            node_id="root",
            node_type="condition",
            condition_field="request_type",
            condition_operator="in",
            condition_value=["hospitalisation", "optique", "dentaire", "consultation"],
            description="Type de demande de remboursement",
        )
        tree.add_node(root)
        tree.root_node_id = root.node_id
        
        # Générer des nœuds pour chaque garantie
        for i, info in enumerate(extraction.extracted_info):
            if info.info_type == InformationType.GUARANTEE:
                guarantee_node = self._create_guarantee_node(info, i, root.node_id)
                tree.add_node(guarantee_node)
                root.children.append(guarantee_node.node_id)
        
        # Nœud par défaut: non couvert
        default_node = DecisionNode(
            node_id="default_not_covered",
            node_type="result",
            result_decision="not_covered",
            result_amount="0",
            description="Situation non couverte par défaut",
            parent_id=root.node_id,
        )
        tree.add_node(default_node)
        root.children.append(default_node.node_id)
        
        return tree
    
    def _create_guarantee_node(
        self,
        info: ExtractedInformation,
        index: int,
        parent_id: str,
    ) -> DecisionNode:
        """Crée un nœud pour une garantie"""
        # Extraire le type de couverture avec gestion de None
        structured_data = info.structured_data or {}
        title = info.title or f"Garantie {index}"
        content = info.content or ""
        
        coverage_type = structured_data.get("coverage_type", title.lower())
        amount = structured_data.get("amount", "Selon conditions")
        conditions = structured_data.get("conditions", [])
        
        # Créer un nœud condition + résultat combiné
        node = DecisionNode(
            node_id=f"guarantee_{index}",
            node_type="result",
            condition_field="coverage_type",
            condition_operator="contains",
            condition_value=coverage_type,
            result_decision="covered",
            result_amount=amount,
            result_conditions=conditions,
            description=content[:200] if content else title,
            source_clause_id=info.info_id,
            confidence=info.confidence,
            parent_id=parent_id,
        )
        
        return node
    
    def _generate_with_ai(self, document: PipelineDocument) -> DecisionTree:
        """Génère un arbre amélioré via IA"""
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.config.ai_api_key)
            model = genai.GenerativeModel(self.config.ai_model)
        except ImportError:
            return self._generate_from_rules(document)
        
        extraction = document.extraction_result
        
        # Préparer les infos pour le prompt
        extracted_info = []
        for info in extraction.extracted_info:
            extracted_info.append({
                "type": info.info_type.value,
                "title": info.title,
                "content": info.content,
                "data": info.structured_data,
            })
        
        prompt = TREE_GENERATION_PROMPT.format(
            extracted_info=json.dumps(extracted_info, indent=2, ensure_ascii=False)
        )
        
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2}
        )
        
        # Parser la réponse
        tree_data = self._parse_ai_response(response.text)
        
        if tree_data and isinstance(tree_data, dict) and tree_data.get('nodes'):
            return self._build_tree_from_ai(tree_data, document)
        else:
            # Fallback sur génération basique si l'IA échoue
            return self._generate_from_rules(document)
    
    def _parse_ai_response(self, response: str) -> Optional[dict]:
        """Parse la réponse JSON de l'IA avec gestion d'erreurs robuste"""
        if not response:
            return None
            
        response = response.strip()
        
        # Méthode 1: Extraire le JSON des blocs de code markdown
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
        if json_match:
            response = json_match.group(1).strip()
        
        # Méthode 2: Essayer de parser directement
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            pass
        
        # Méthode 3: Trouver les accolades JSON
        start = response.find('{')
        end = response.rfind('}')
        
        if start >= 0 and end > start:
            json_str = response[start:end + 1]
            try:
                return json.loads(json_str)
            except json.JSONDecodeError:
                pass
        
        # Fallback: retourner None et utiliser la génération basique
        return None
    
    def _build_tree_from_ai(self, data: dict, document: PipelineDocument) -> DecisionTree:
        """Construit un arbre depuis les données IA"""
        tree = DecisionTree(
            name=data.get("tree_name", f"Arbre - {document.extraction_result.product_name}"),
            description=data.get("description", ""),
            product_code=document.extraction_result.product_code,
            guarantee_type=data.get("guarantee_type", "sante"),
            created_from_doc_id=document.doc_id,
        )
        
        nodes_data = data.get("nodes", [])
        
        for node_data in nodes_data:
            node = DecisionNode(
                node_id=node_data.get("id", ""),
                node_type=node_data.get("type", "condition"),
                description=node_data.get("description", ""),
                children=node_data.get("children", []),
            )
            
            # Condition
            condition = node_data.get("condition", {})
            if condition:
                node.condition_field = condition.get("field", "")
                node.condition_operator = condition.get("operator", "eq")
                node.condition_value = condition.get("value")
            
            # Résultat
            result = node_data.get("result", {})
            if result:
                node.result_decision = result.get("decision", "")
                node.result_amount = result.get("amount", "")
                node.result_conditions = result.get("conditions", [])
            
            tree.add_node(node)
        
        # Définir le root
        if nodes_data:
            tree.root_node_id = nodes_data[0].get("id", "")
        
        return tree
    
    def _detect_guarantee_type(self, extraction) -> str:
        """Détecte le type de garantie principal"""
        product_name = extraction.product_name or ""
        document_type = extraction.document_type or ""
        text = f"{product_name} {document_type}".lower()
        
        if any(k in text for k in ["santé", "sante", "mutuelle", "frais"]):
            return "sante"
        elif any(k in text for k in ["prévoyance", "prevoyance", "décès", "invalidité"]):
            return "prevoyance"
        elif any(k in text for k in ["auto", "véhicule", "voiture"]):
            return "auto"
        elif any(k in text for k in ["habitation", "logement", "mrh"]):
            return "habitation"
        
        return "sante"
    
    def _save_tree(self, tree: DecisionTree, document: PipelineDocument) -> str:
        """Sauvegarde l'arbre dans les formats configurés"""
        base_name = f"{document.doc_id}_{tree.product_code}"
        base_path = Path(self.config.output_path) / base_name
        
        # Export JSON
        if self.config.export_json:
            json_path = f"{base_path}.json"
            tree.save(json_path)
        
        # Export OPA Rego
        if self.config.export_rego:
            rego_path = f"{base_path}.rego"
            rego_content = tree.to_opa_rego()
            with open(rego_path, "w", encoding="utf-8") as f:
                f.write(rego_content)
        
        return str(base_path) + ".json"
    
    def load_tree(self, path: str) -> DecisionTree:
        """Charge un arbre depuis un fichier"""
        return DecisionTree.load(path)
    
    def evaluate(self, tree: DecisionTree, input_data: dict) -> dict:
        """
        Évalue une demande contre l'arbre de décision.
        
        Args:
            tree: L'arbre de décision
            input_data: Les données de la demande
            
        Returns:
            Le résultat de l'évaluation
        """
        return self._traverse_tree(tree, tree.root_node_id, input_data)
    
    def _traverse_tree(
        self,
        tree: DecisionTree,
        node_id: str,
        input_data: dict,
    ) -> dict:
        """Parcourt l'arbre récursivement"""
        node = tree.nodes.get(node_id)
        if not node:
            return {"decision": "unknown", "reason": "Nœud non trouvé"}
        
        if node.node_type == "result":
            return {
                "decision": node.result_decision,
                "amount": node.result_amount,
                "conditions": node.result_conditions,
                "node_id": node_id,
                "description": node.description,
            }
        
        # Évaluer la condition
        if self._evaluate_condition(node, input_data):
            # Parcourir les enfants
            for child_id in node.children:
                result = self._traverse_tree(tree, child_id, input_data)
                if result.get("decision") != "unknown":
                    return result
        
        return {"decision": "unknown", "reason": "Aucune correspondance"}
    
    def _evaluate_condition(self, node: DecisionNode, input_data: dict) -> bool:
        """Évalue une condition"""
        field_value = input_data.get(node.condition_field)
        expected = node.condition_value
        op = node.condition_operator
        
        if field_value is None:
            return True  # Passer si le champ n'existe pas
        
        if op == "eq":
            return field_value == expected
        elif op == "in":
            return field_value in expected if isinstance(expected, list) else field_value == expected
        elif op == "contains":
            return expected.lower() in str(field_value).lower()
        elif op == "gt":
            return float(field_value) > float(expected)
        elif op == "lt":
            return float(field_value) < float(expected)
        
        return False
