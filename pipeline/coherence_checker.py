"""
Vérificateur de cohérence IA - Vérifie la cohérence entre l'arbre et le KG.

Ce module gère:
- La vérification de cohérence entre l'arbre de décision et le Knowledge Graph
- La détection des conflits et incohérences
- La validation lors de l'ajout de nouveaux documents
- La génération de rapports de cohérence
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Any

try:
    import networkx as nx
except ImportError:
    nx = None

from .models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
    DecisionTree,
    CoherenceIssue,
    CoherenceReport,
)


@dataclass
class CoherenceConfig:
    """Configuration pour la vérification de cohérence"""
    output_path: str = "./data/coherence_reports"
    use_ai_verification: bool = True
    ai_api_key: str = ""
    ai_model: str = "gemini-2.0-flash"
    
    # Seuils
    conflict_threshold: float = 0.7      # Seuil de similarité pour détecter les conflits
    coverage_threshold: float = 0.8      # % de couverture arbre/KG attendu
    auto_resolve_minor: bool = True      # Auto-résoudre les problèmes mineurs


COHERENCE_CHECK_PROMPT = """Tu es un expert en vérification de cohérence pour les systèmes d'assurance.

Analyse la cohérence entre l'arbre de décision et le Knowledge Graph suivants:

ARBRE DE DÉCISION:
{decision_tree}

KNOWLEDGE GRAPH:
{knowledge_graph}

Vérifie:
1. **Couverture**: Toutes les garanties du KG sont-elles représentées dans l'arbre?
2. **Conflits**: Y a-t-il des règles contradictoires entre l'arbre et le KG?
3. **Incohérences**: Les montants, conditions, exclusions sont-ils cohérents?
4. **Liens manquants**: Des relations importantes manquent-elles dans le KG?
5. **Doublons**: Y a-t-il des informations dupliquées ou redondantes?

Réponds en JSON:
{
  "issues": [
    {
      "type": "conflict|inconsistency|missing_link|duplicate|coverage_gap",
      "severity": "critical|warning|info",
      "description": "...",
      "affected_tree_nodes": ["..."],
      "affected_kg_nodes": ["..."],
      "suggested_resolution": "...",
      "auto_resolvable": true/false
    }
  ],
  "coherence_score": 0.0 à 1.0,
  "summary": "Résumé de l'analyse"
}"""


NEW_DOCUMENT_CHECK_PROMPT = """Tu es un expert en vérification de documents d'assurance.

Un nouveau document doit être ajouté au système existant.
Vérifie s'il y a des conflits ou des incohérences avec les données existantes.

NOUVEAU DOCUMENT - Extractions:
{new_document}

DONNÉES EXISTANTES (Knowledge Graph):
{existing_kg}

Vérifie:
1. **Conflits de règles**: Le nouveau document contient-il des règles en conflit avec l'existant?
2. **Doublons**: Y a-t-il des informations déjà présentes?
3. **Mises à jour nécessaires**: Le nouveau document met-il à jour des informations existantes?
4. **Nouvelles garanties**: Quelles nouvelles garanties sont ajoutées?
5. **Incohérences**: Y a-t-il des incohérences de montants, conditions, etc.?

Réponds en JSON:
{
  "can_add_safely": true/false,
  "issues": [...],
  "updates_needed": [
    {
      "target_node": "...",
      "update_type": "replace|merge|archive",
      "reason": "..."
    }
  ],
  "new_entities": ["..."],
  "summary": "..."
}"""


class CoherenceChecker:
    """
    Vérificateur de cohérence entre l'arbre de décision et le Knowledge Graph.
    
    Fonctionnalités:
    - Vérification de couverture arbre/KG
    - Détection de conflits et incohérences
    - Vérification lors de l'ajout de documents
    - Génération de rapports détaillés
    """
    
    def __init__(self, config: Optional[CoherenceConfig] = None):
        self.config = config or CoherenceConfig()
        Path(self.config.output_path).mkdir(parents=True, exist_ok=True)
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Vérifie la cohérence pour un document traité.
        
        Args:
            document: Le document avec arbre et KG générés
            
        Returns:
            Le document avec rapport de cohérence
        """
        document.advance_stage(
            ProcessingStage.COHERENCE_CHECK,
            "Vérification cohérence"
        )
        
        try:
            # Charger l'arbre et le KG
            tree = self._load_tree(document.decision_tree_path)
            kg = self._load_kg(document.knowledge_graph_path)
            
            # Vérifier la cohérence
            if self.config.use_ai_verification and self.config.ai_api_key:
                report = self._check_with_ai(tree, kg, document)
            else:
                report = self._check_basic(tree, kg, document)
            
            # Sauvegarder le rapport
            report_path = self._save_report(report, document)
            
            # Déterminer l'état final
            if report.is_coherent:
                document.advance_stage(
                    ProcessingStage.COMPLETED,
                    f"Cohérence validée: {report.passed_checks}/{report.total_checks} checks"
                )
                document.state = DocumentState.VALIDATED
            else:
                critical_count = len([i for i in report.issues if i.severity == "critical"])
                document.advance_stage(
                    ProcessingStage.HUMAN_VALIDATION,
                    f"{critical_count} problèmes critiques détectés"
                )
                document.state = DocumentState.REVIEW_REQUIRED
            
            return document
            
        except Exception as e:
            document.log_error(
                ProcessingStage.COHERENCE_CHECK,
                str(e),
                {}
            )
            raise
    
    def _load_tree(self, path: Optional[str]) -> Optional[dict]:
        """Charge l'arbre de décision"""
        if not path or not Path(path).exists():
            return None
        
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def _load_kg(self, path: Optional[str]) -> Optional[dict]:
        """Charge le Knowledge Graph"""
        if not path or not Path(path).exists():
            return None
        
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def _check_basic(
        self,
        tree: Optional[dict],
        kg: Optional[dict],
        document: PipelineDocument,
    ) -> CoherenceReport:
        """Vérification basique de cohérence"""
        report = CoherenceReport(
            documents_checked=[document.doc_id],
            trees_checked=[document.decision_tree_path] if document.decision_tree_path else [],
            kg_version=document.knowledge_graph_path or "",
        )
        
        checks_passed = 0
        checks_total = 0
        
        # Check 1: Arbre existe
        checks_total += 1
        if tree:
            checks_passed += 1
        else:
            report.issues.append(CoherenceIssue(
                issue_type="missing_link",
                severity="warning",
                description="Arbre de décision non trouvé",
                suggested_resolution="Régénérer l'arbre de décision",
            ))
        
        # Check 2: KG existe
        checks_total += 1
        if kg:
            checks_passed += 1
        else:
            report.issues.append(CoherenceIssue(
                issue_type="missing_link",
                severity="warning",
                description="Knowledge Graph non trouvé",
                suggested_resolution="Régénérer le Knowledge Graph",
            ))
        
        # Check 3: Couverture des nœuds
        if tree and kg:
            checks_total += 1
            tree_nodes = set(tree.get("nodes", {}).keys())
            kg_nodes = set(n["id"] for n in kg.get("nodes", []))
            
            # Vérifier si les garanties du KG sont dans l'arbre
            kg_guarantees = [
                n for n in kg.get("nodes", [])
                if n.get("properties", {}).get("type") == "guarantee"
            ]
            
            covered = 0
            for g in kg_guarantees:
                g_name = g.get("properties", {}).get("name", "").lower()
                for node_id in tree_nodes:
                    node = tree.get("nodes", {}).get(node_id, {})
                    if g_name in node.get("description", "").lower():
                        covered += 1
                        break
            
            coverage = covered / len(kg_guarantees) if kg_guarantees else 1.0
            
            if coverage >= self.config.coverage_threshold:
                checks_passed += 1
            else:
                report.issues.append(CoherenceIssue(
                    issue_type="coverage_gap",
                    severity="warning",
                    description=f"Couverture insuffisante: {coverage:.1%} "
                               f"(seuil: {self.config.coverage_threshold:.1%})",
                    affected_kg_nodes=[g["id"] for g in kg_guarantees],
                    suggested_resolution="Enrichir l'arbre de décision avec les garanties manquantes",
                ))
        
        # Check 4: Pas de doublons évidents
        if kg:
            checks_total += 1
            kg_nodes = kg.get("nodes", [])
            names = [n.get("properties", {}).get("name", "").lower() for n in kg_nodes]
            
            duplicates = []
            seen = set()
            for name in names:
                if name and name in seen:
                    duplicates.append(name)
                seen.add(name)
            
            if not duplicates:
                checks_passed += 1
            else:
                report.issues.append(CoherenceIssue(
                    issue_type="duplicate",
                    severity="info",
                    description=f"Doublons potentiels détectés: {', '.join(duplicates[:5])}",
                    suggested_resolution="Fusionner les entités dupliquées",
                    auto_resolvable=True,
                ))
        
        report.total_checks = checks_total
        report.passed_checks = checks_passed
        report.failed_checks = checks_total - checks_passed
        
        return report
    
    def _check_with_ai(
        self,
        tree: Optional[dict],
        kg: Optional[dict],
        document: PipelineDocument,
    ) -> CoherenceReport:
        """Vérification avancée via IA"""
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.config.ai_api_key)
            model = genai.GenerativeModel(self.config.ai_model)
        except ImportError:
            return self._check_basic(tree, kg, document)
        
        prompt = COHERENCE_CHECK_PROMPT.format(
            decision_tree=json.dumps(tree, indent=2, ensure_ascii=False) if tree else "Non disponible",
            knowledge_graph=json.dumps(kg, indent=2, ensure_ascii=False) if kg else "Non disponible",
        )
        
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2}
        )
        
        # Parser la réponse
        ai_result = self._parse_ai_response(response.text)
        
        report = CoherenceReport(
            documents_checked=[document.doc_id],
            trees_checked=[document.decision_tree_path] if document.decision_tree_path else [],
            kg_version=document.knowledge_graph_path or "",
        )
        
        if ai_result:
            for issue_data in ai_result.get("issues", []):
                issue = CoherenceIssue(
                    issue_type=issue_data.get("type", "inconsistency"),
                    severity=issue_data.get("severity", "warning"),
                    description=issue_data.get("description", ""),
                    affected_tree_nodes=issue_data.get("affected_tree_nodes", []),
                    affected_kg_nodes=issue_data.get("affected_kg_nodes", []),
                    suggested_resolution=issue_data.get("suggested_resolution", ""),
                    auto_resolvable=issue_data.get("auto_resolvable", False),
                )
                report.issues.append(issue)
            
            coherence_score = ai_result.get("coherence_score", 0.5)
            report.total_checks = 10
            report.passed_checks = int(coherence_score * 10)
            report.failed_checks = 10 - report.passed_checks
        
        return report
    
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
    
    def check_new_document(
        self,
        new_document: PipelineDocument,
        existing_kg_path: str,
    ) -> dict:
        """
        Vérifie la cohérence d'un nouveau document avec le KG existant.
        
        Args:
            new_document: Le nouveau document à ajouter
            existing_kg_path: Chemin vers le KG existant
            
        Returns:
            Résultat de la vérification avec recommandations
        """
        existing_kg = self._load_kg(existing_kg_path)
        
        if not existing_kg:
            return {
                "can_add_safely": True,
                "issues": [],
                "summary": "Pas de KG existant, le document peut être ajouté",
            }
        
        if self.config.use_ai_verification and self.config.ai_api_key:
            return self._check_new_document_ai(new_document, existing_kg)
        else:
            return self._check_new_document_basic(new_document, existing_kg)
    
    def _check_new_document_basic(
        self,
        new_document: PipelineDocument,
        existing_kg: dict,
    ) -> dict:
        """Vérification basique pour un nouveau document"""
        issues = []
        can_add = True
        
        if not new_document.extraction_result:
            return {
                "can_add_safely": True,
                "issues": [],
                "summary": "Pas d'extraction, impossible de vérifier",
            }
        
        extraction = new_document.extraction_result
        
        # Vérifier les doublons de produit
        existing_products = [
            n for n in existing_kg.get("nodes", [])
            if n.get("properties", {}).get("type") == "product"
        ]
        
        for product in existing_products:
            prod_code = product.get("properties", {}).get("code", "")
            if prod_code and prod_code == extraction.product_code:
                issues.append({
                    "type": "duplicate",
                    "severity": "warning",
                    "description": f"Produit {prod_code} déjà existant",
                    "suggestion": "Mettre à jour au lieu d'ajouter",
                })
        
        # Vérifier les conflits de garanties
        existing_guarantees = [
            n for n in existing_kg.get("nodes", [])
            if n.get("properties", {}).get("type") == "guarantee"
        ]
        
        for info in extraction.extracted_info:
            if info.info_type.value == "guarantee":
                for eg in existing_guarantees:
                    eg_name = eg.get("properties", {}).get("name", "").lower()
                    if info.title.lower() in eg_name or eg_name in info.title.lower():
                        # Comparer les montants/conditions
                        eg_amount = eg.get("properties", {}).get("amount", "")
                        new_amount = info.structured_data.get("amount", "")
                        
                        if eg_amount != new_amount and eg_amount and new_amount:
                            issues.append({
                                "type": "conflict",
                                "severity": "warning",
                                "description": f"Montant différent pour {info.title}: "
                                              f"existant={eg_amount}, nouveau={new_amount}",
                                "suggestion": "Vérifier quelle version est correcte",
                            })
        
        # Déterminer si on peut ajouter
        critical_issues = [i for i in issues if i.get("severity") == "critical"]
        if critical_issues:
            can_add = False
        
        return {
            "can_add_safely": can_add,
            "issues": issues,
            "updates_needed": [],
            "summary": f"{len(issues)} problèmes détectés"
                       if issues else "Aucun problème détecté",
        }
    
    def _check_new_document_ai(
        self,
        new_document: PipelineDocument,
        existing_kg: dict,
    ) -> dict:
        """Vérification IA pour un nouveau document"""
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.config.ai_api_key)
            model = genai.GenerativeModel(self.config.ai_model)
        except ImportError:
            return self._check_new_document_basic(new_document, existing_kg)
        
        # Préparer les infos du nouveau document
        new_doc_info = {}
        if new_document.extraction_result:
            extraction = new_document.extraction_result
            new_doc_info = {
                "product_name": extraction.product_name,
                "product_code": extraction.product_code,
                "extracted_info": [
                    {
                        "type": info.info_type.value,
                        "title": info.title,
                        "content": info.content[:500],
                        "data": info.structured_data,
                    }
                    for info in extraction.extracted_info
                ]
            }
        
        prompt = NEW_DOCUMENT_CHECK_PROMPT.format(
            new_document=json.dumps(new_doc_info, indent=2, ensure_ascii=False),
            existing_kg=json.dumps(existing_kg, indent=2, ensure_ascii=False)[:10000],
        )
        
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2}
        )
        
        result = self._parse_ai_response(response.text)
        
        return result or self._check_new_document_basic(new_document, existing_kg)
    
    def _save_report(
        self,
        report: CoherenceReport,
        document: PipelineDocument,
    ) -> str:
        """Sauvegarde le rapport de cohérence"""
        path = Path(self.config.output_path) / f"{document.doc_id}_coherence.json"
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report.to_json(), f, indent=2, ensure_ascii=False)
        
        return str(path)
    
    def generate_summary_report(
        self,
        document_ids: list[str],
    ) -> dict:
        """Génère un rapport de synthèse pour plusieurs documents"""
        reports = []
        
        for doc_id in document_ids:
            report_path = Path(self.config.output_path) / f"{doc_id}_coherence.json"
            if report_path.exists():
                with open(report_path, "r", encoding="utf-8") as f:
                    reports.append(json.load(f))
        
        if not reports:
            return {"error": "Aucun rapport trouvé"}
        
        total_issues = sum(len(r.get("issues", [])) for r in reports)
        critical_issues = sum(
            len([i for i in r.get("issues", []) if i.get("severity") == "critical"])
            for r in reports
        )
        
        return {
            "total_documents": len(reports),
            "total_issues": total_issues,
            "critical_issues": critical_issues,
            "average_coherence": sum(
                r.get("passed_checks", 0) / max(r.get("total_checks", 1), 1)
                for r in reports
            ) / len(reports),
            "documents_with_issues": len([r for r in reports if r.get("issues")]),
            "most_common_issues": self._get_common_issues(reports),
        }
    
    def _get_common_issues(self, reports: list[dict]) -> list[dict]:
        """Identifie les problèmes les plus fréquents"""
        issue_types = {}
        
        for report in reports:
            for issue in report.get("issues", []):
                issue_type = issue.get("type", "unknown")
                if issue_type not in issue_types:
                    issue_types[issue_type] = {"count": 0, "examples": []}
                issue_types[issue_type]["count"] += 1
                if len(issue_types[issue_type]["examples"]) < 3:
                    issue_types[issue_type]["examples"].append(issue.get("description", ""))
        
        return sorted(
            [{"type": k, **v} for k, v in issue_types.items()],
            key=lambda x: x["count"],
            reverse=True
        )[:5]
