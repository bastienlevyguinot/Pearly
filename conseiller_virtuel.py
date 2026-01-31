#!/usr/bin/env python3
"""
Système Complet de Conseiller en Assurance Virtuelle AGRICA

Ce script fournit:
1. Analyse des manques de données et questions IA
2. Interface de validation/modification des extractions
3. Génération de l'arbre de décision et Knowledge Graph
4. Chatbot pour poser des questions sur les produits

Auteur: Assistant IA
Date: Janvier 2026
"""

import os
import sys
import json
import time
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional, Any
import hashlib

# Configuration API
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Import Gemini
try:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False


# ============================================================================
# 1. ANALYSEUR DE MANQUES DE DONNÉES
# ============================================================================

class DataGapAnalyzer:
    """Analyse les manques de données et génère des questions"""
    
    REQUIRED_FIELDS = {
        "product_name": "Nom du produit",
        "document_type": "Type de document",
        "effective_date": "Date d'effet",
        "guarantees": "Liste des garanties",
        "exclusions": "Exclusions et limitations",
        "cotisations": "Barème de cotisations",
    }
    
    GUARANTEE_REQUIRED_FIELDS = {
        "nom": "Nom de la garantie",
        "description": "Description détaillée",
        "taux_ou_montant": "Taux ou montant de couverture",
    }
    
    def __init__(self):
        self.model = genai.GenerativeModel("gemini-2.0-flash") if GEMINI_AVAILABLE else None
    
    def analyze_extraction(self, result: dict) -> dict:
        """Analyse une extraction et identifie les manques"""
        gaps = {
            "file_name": result.get("file_name", ""),
            "missing_fields": [],
            "incomplete_guarantees": [],
            "quality_issues": [],
            "ai_questions": [],
            "suggestions": [],
            "completeness_score": 0,
        }
        
        # Vérifier les champs requis
        for field, label in self.REQUIRED_FIELDS.items():
            value = result.get(field) or result.get("analysis", {}).get(field)
            if not value or (isinstance(value, list) and len(value) == 0):
                gaps["missing_fields"].append({
                    "field": field,
                    "label": label,
                    "question": f"Pouvez-vous fournir {label.lower()} pour ce document?"
                })
        
        # Vérifier les garanties
        guarantees = result.get("guarantees") or result.get("analysis", {}).get("garanties", [])
        for i, g in enumerate(guarantees):
            if isinstance(g, dict):
                missing = []
                for gfield, glabel in self.GUARANTEE_REQUIRED_FIELDS.items():
                    if not g.get(gfield):
                        missing.append(glabel)
                if missing:
                    gaps["incomplete_guarantees"].append({
                        "guarantee_index": i,
                        "guarantee_name": g.get("nom", f"Garantie #{i+1}"),
                        "missing": missing,
                    })
        
        # Vérifier la qualité
        quality = result.get("quality_score") or result.get("analysis", {}).get("qualite_extraction", 0)
        if quality and quality < 7:
            gaps["quality_issues"].append({
                "type": "low_quality",
                "score": quality,
                "message": f"Qualité d'extraction faible ({quality}/10). Vérification manuelle recommandée."
            })
        
        # Calcul du score de complétude
        total_fields = len(self.REQUIRED_FIELDS)
        missing = len(gaps["missing_fields"])
        gaps["completeness_score"] = round((total_fields - missing) / total_fields * 100, 1)
        
        return gaps
    
    def generate_ai_questions(self, result: dict, gaps: dict) -> list[dict]:
        """Génère des questions intelligentes via IA"""
        if not self.model:
            return []
        
        context = {
            "product": result.get("product_name") or result.get("analysis", {}).get("produit", "Inconnu"),
            "doc_type": result.get("document_type") or result.get("analysis", {}).get("type_document", ""),
            "missing": [m["label"] for m in gaps["missing_fields"]],
            "incomplete_guarantees": [g["guarantee_name"] for g in gaps["incomplete_guarantees"]],
        }
        
        prompt = f"""Analyse ce document d'assurance AGRICA et génère des questions pour compléter les informations manquantes.

Contexte:
- Produit: {context['product']}
- Type de document: {context['doc_type']}
- Champs manquants: {', '.join(context['missing']) if context['missing'] else 'Aucun'}
- Garanties incomplètes: {', '.join(context['incomplete_guarantees']) if context['incomplete_guarantees'] else 'Aucune'}

Génère 3-5 questions précises et pertinentes pour:
1. Clarifier les informations ambiguës
2. Compléter les données manquantes
3. Vérifier la cohérence des garanties

Réponds en JSON avec: {{"questions": [{{"question": str, "priority": "high|medium|low", "category": str}}]}}"""

        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            data = json.loads(text.strip())
            return data.get("questions", [])
        except:
            return []
    
    def analyze_all(self, results: list[dict]) -> dict:
        """Analyse tous les résultats"""
        analysis = {
            "timestamp": datetime.now().isoformat(),
            "total_documents": len(results),
            "documents_with_gaps": [],
            "summary": {
                "total_missing_fields": 0,
                "total_incomplete_guarantees": 0,
                "average_completeness": 0,
                "documents_needing_review": 0,
            },
            "global_questions": [],
        }
        
        completeness_scores = []
        
        for result in results:
            gaps = self.analyze_extraction(result)
            
            # Générer questions IA si des manques
            if gaps["missing_fields"] or gaps["incomplete_guarantees"]:
                gaps["ai_questions"] = self.generate_ai_questions(result, gaps)
                analysis["documents_with_gaps"].append(gaps)
                analysis["summary"]["documents_needing_review"] += 1
            
            analysis["summary"]["total_missing_fields"] += len(gaps["missing_fields"])
            analysis["summary"]["total_incomplete_guarantees"] += len(gaps["incomplete_guarantees"])
            completeness_scores.append(gaps["completeness_score"])
        
        if completeness_scores:
            analysis["summary"]["average_completeness"] = round(
                sum(completeness_scores) / len(completeness_scores), 1
            )
        
        return analysis


# ============================================================================
# 2. INTERFACE DE VALIDATION/MODIFICATION
# ============================================================================

class DataValidator:
    """Interface pour valider et modifier les extractions"""
    
    def __init__(self, results_path: str):
        self.results_path = Path(results_path)
        self.results = self._load_results()
        self.modifications = []
    
    def _load_results(self) -> list[dict]:
        """Charge les résultats"""
        if self.results_path.exists():
            with open(self.results_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return []
    
    def list_documents(self) -> list[dict]:
        """Liste tous les documents avec leur statut"""
        docs = []
        for i, r in enumerate(self.results):
            docs.append({
                "index": i,
                "file_name": r.get("file_name", ""),
                "status": r.get("status", "unknown"),
                "product": r.get("product_name") or r.get("analysis", {}).get("produit", "N/A"),
                "guarantees_count": len(r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])),
            })
        return docs
    
    def get_document(self, index: int) -> dict:
        """Récupère un document par son index"""
        if 0 <= index < len(self.results):
            return self.results[index]
        return {}
    
    def update_field(self, doc_index: int, field_path: str, new_value: Any) -> bool:
        """Met à jour un champ d'un document"""
        if not (0 <= doc_index < len(self.results)):
            return False
        
        doc = self.results[doc_index]
        
        # Naviguer dans le chemin (ex: "analysis.produit" ou "guarantees.0.nom")
        parts = field_path.split(".")
        target = doc
        
        for i, part in enumerate(parts[:-1]):
            if part.isdigit():
                part = int(part)
            if isinstance(target, dict):
                target = target.get(part, {})
            elif isinstance(target, list) and isinstance(part, int):
                target = target[part] if part < len(target) else {}
        
        # Mettre à jour la valeur
        final_key = parts[-1]
        if final_key.isdigit():
            final_key = int(final_key)
        
        old_value = target.get(final_key) if isinstance(target, dict) else None
        
        if isinstance(target, dict):
            target[final_key] = new_value
            self.modifications.append({
                "timestamp": datetime.now().isoformat(),
                "doc_index": doc_index,
                "field_path": field_path,
                "old_value": old_value,
                "new_value": new_value,
            })
            return True
        
        return False
    
    def add_guarantee(self, doc_index: int, guarantee: dict) -> bool:
        """Ajoute une garantie à un document"""
        if not (0 <= doc_index < len(self.results)):
            return False
        
        doc = self.results[doc_index]
        
        # Trouver où stocker les garanties
        if "guarantees" in doc:
            doc["guarantees"].append(guarantee)
        elif "analysis" in doc:
            if "garanties" not in doc["analysis"]:
                doc["analysis"]["garanties"] = []
            doc["analysis"]["garanties"].append(guarantee)
        else:
            doc["guarantees"] = [guarantee]
        
        self.modifications.append({
            "timestamp": datetime.now().isoformat(),
            "doc_index": doc_index,
            "action": "add_guarantee",
            "guarantee": guarantee,
        })
        return True
    
    def save(self):
        """Sauvegarde les modifications"""
        with open(self.results_path, "w", encoding="utf-8") as f:
            json.dump(self.results, f, indent=2, ensure_ascii=False, default=str)
        
        # Sauvegarder aussi l'historique des modifications
        mods_path = self.results_path.parent / "modifications_history.json"
        existing_mods = []
        if mods_path.exists():
            with open(mods_path, "r", encoding="utf-8") as f:
                existing_mods = json.load(f)
        
        existing_mods.extend(self.modifications)
        
        with open(mods_path, "w", encoding="utf-8") as f:
            json.dump(existing_mods, f, indent=2, ensure_ascii=False, default=str)
        
        self.modifications = []


# ============================================================================
# 3. GÉNÉRATEUR D'ARBRE DE DÉCISION ET KNOWLEDGE GRAPH
# ============================================================================

class KnowledgeBuilder:
    """Construit l'arbre de décision et le Knowledge Graph"""
    
    def __init__(self, results: list[dict]):
        self.results = results
        self.model = genai.GenerativeModel("gemini-2.0-flash") if GEMINI_AVAILABLE else None
    
    def build_decision_tree(self) -> dict:
        """Construit l'arbre de décision pour le conseiller"""
        tree = {
            "id": "root",
            "type": "decision",
            "question": "Quel type de couverture recherchez-vous?",
            "children": []
        }
        
        # Organiser par type de couverture
        coverages = {}
        for r in self.results:
            product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
            doc_type = r.get("document_type") or r.get("analysis", {}).get("type_document", "")
            guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
            
            # Classifier le type de couverture
            if "santé" in product.lower() or "sante" in product.lower():
                coverage_type = "Santé"
            elif "prévoyance" in product.lower() or "prevoyance" in product.lower():
                coverage_type = "Prévoyance"
            elif "retraite" in product.lower():
                coverage_type = "Retraite"
            else:
                coverage_type = "Autre"
            
            if coverage_type not in coverages:
                coverages[coverage_type] = {
                    "products": [],
                    "guarantees": [],
                }
            
            if product and product not in [p["name"] for p in coverages[coverage_type]["products"]]:
                coverages[coverage_type]["products"].append({
                    "name": product,
                    "doc_type": doc_type,
                    "source": r.get("file_name", ""),
                })
            
            for g in guarantees:
                if isinstance(g, dict):
                    coverages[coverage_type]["guarantees"].append(g)
        
        # Construire les branches de l'arbre
        for coverage_type, data in coverages.items():
            coverage_node = {
                "id": f"coverage_{coverage_type.lower()}",
                "type": "decision",
                "question": f"Pour la couverture {coverage_type}, quel produit vous intéresse?",
                "children": []
            }
            
            for product in data["products"]:
                product_node = {
                    "id": f"product_{hashlib.md5(product['name'].encode()).hexdigest()[:8]}",
                    "type": "info",
                    "title": product["name"],
                    "doc_type": product["doc_type"],
                    "source": product["source"],
                    "guarantees": [g for g in data["guarantees"]],
                }
                coverage_node["children"].append(product_node)
            
            tree["children"].append(coverage_node)
        
        return tree
    
    def build_knowledge_graph(self) -> dict:
        """Construit le Knowledge Graph des produits et garanties"""
        kg = {
            "nodes": [],
            "edges": [],
            "metadata": {
                "created_at": datetime.now().isoformat(),
                "total_products": 0,
                "total_guarantees": 0,
            }
        }
        
        node_ids = {}
        
        # Noeud racine
        kg["nodes"].append({
            "id": "agrica",
            "type": "organization",
            "label": "AGRICA",
            "properties": {"description": "Groupe de protection sociale du monde agricole"}
        })
        
        # Ajouter les produits et garanties
        for r in self.results:
            product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
            if not product:
                continue
            
            product_id = f"product_{hashlib.md5(product.encode()).hexdigest()[:8]}"
            
            if product_id not in node_ids:
                node_ids[product_id] = True
                kg["nodes"].append({
                    "id": product_id,
                    "type": "product",
                    "label": product[:80],
                    "properties": {
                        "full_name": product,
                        "doc_type": r.get("document_type") or r.get("analysis", {}).get("type_document", ""),
                        "effective_date": r.get("effective_date") or r.get("analysis", {}).get("date_effet", ""),
                        "source": r.get("file_name", ""),
                    }
                })
                kg["metadata"]["total_products"] += 1
                
                # Lien AGRICA -> Produit
                kg["edges"].append({
                    "source": "agrica",
                    "target": product_id,
                    "type": "offers",
                    "label": "propose"
                })
            
            # Ajouter les garanties
            guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
            for g in guarantees:
                if isinstance(g, dict):
                    g_name = g.get("nom", "")
                    if not g_name:
                        continue
                    
                    g_id = f"guarantee_{hashlib.md5(g_name.encode()).hexdigest()[:8]}"
                    
                    if g_id not in node_ids:
                        node_ids[g_id] = True
                        kg["nodes"].append({
                            "id": g_id,
                            "type": "guarantee",
                            "label": g_name[:60],
                            "properties": {
                                "full_name": g_name,
                                "description": g.get("description", ""),
                                "amount": g.get("taux_ou_montant", ""),
                            }
                        })
                        kg["metadata"]["total_guarantees"] += 1
                    
                    # Lien Produit -> Garantie
                    edge_id = f"{product_id}_{g_id}"
                    if edge_id not in node_ids:
                        node_ids[edge_id] = True
                        kg["edges"].append({
                            "source": product_id,
                            "target": g_id,
                            "type": "includes",
                            "label": "inclut"
                        })
            
            # Ajouter les exclusions
            exclusions = r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", [])
            for e in exclusions[:5]:  # Limiter à 5 exclusions
                if isinstance(e, str) and e:
                    e_id = f"exclusion_{hashlib.md5(e.encode()).hexdigest()[:8]}"
                    
                    if e_id not in node_ids:
                        node_ids[e_id] = True
                        kg["nodes"].append({
                            "id": e_id,
                            "type": "exclusion",
                            "label": e[:50] + "..." if len(e) > 50 else e,
                            "properties": {"full_text": e}
                        })
                    
                    # Lien Produit -> Exclusion
                    edge_id = f"{product_id}_{e_id}"
                    if edge_id not in node_ids:
                        node_ids[edge_id] = True
                        kg["edges"].append({
                            "source": product_id,
                            "target": e_id,
                            "type": "excludes",
                            "label": "exclut"
                        })
        
        return kg
    
    def enrich_with_llm(self, kg: dict) -> dict:
        """Enrichit le KG avec des analyses LLM"""
        if not self.model:
            return kg
        
        # Extraire les produits pour analyse
        products = [n for n in kg["nodes"] if n["type"] == "product"]
        
        if not products:
            return kg
        
        prompt = f"""Analyse ces {len(products)} produits d'assurance AGRICA et génère:
1. Des relations sémantiques entre produits similaires
2. Des catégorisations supplémentaires
3. Des insights sur les couvertures

Produits:
{json.dumps([p['label'] for p in products[:20]], ensure_ascii=False, indent=2)}

Réponds en JSON:
{{
    "product_relations": [{{"source": str, "target": str, "relation": str}}],
    "categories": [{{"name": str, "products": [str]}}],
    "insights": [str]
}}"""

        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()
            if "```" in text:
                text = text.split("```")[1]
                if text.startswith("json"):
                    text = text[4:]
            
            enrichment = json.loads(text.strip())
            
            # Ajouter les relations
            for rel in enrichment.get("product_relations", []):
                kg["edges"].append({
                    "source": rel["source"],
                    "target": rel["target"],
                    "type": "related",
                    "label": rel["relation"]
                })
            
            # Ajouter les catégories comme métadonnées
            kg["metadata"]["categories"] = enrichment.get("categories", [])
            kg["metadata"]["insights"] = enrichment.get("insights", [])
            
        except Exception as e:
            kg["metadata"]["enrichment_error"] = str(e)
        
        return kg


# ============================================================================
# 4. CHATBOT CONSEILLER VIRTUEL
# ============================================================================

class InsuranceAdvisor:
    """Chatbot conseiller en assurance virtuelle"""
    
    def __init__(self, knowledge_graph: dict, decision_tree: dict, results: list[dict]):
        self.kg = knowledge_graph
        self.tree = decision_tree
        self.results = results
        self.model = genai.GenerativeModel("gemini-2.0-flash") if GEMINI_AVAILABLE else None
        self.conversation_history = []
        
        # Préparer le contexte
        self.context = self._build_context()
    
    def _build_context(self) -> str:
        """Construit le contexte pour le LLM"""
        products = []
        for r in self.results:
            product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
            guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
            exclusions = r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", [])
            summary = r.get("summary") or r.get("analysis", {}).get("resume", "")
            
            if product:
                products.append({
                    "name": product,
                    "guarantees": [g.get("nom", "") for g in guarantees if isinstance(g, dict)][:10],
                    "exclusions": exclusions[:5] if isinstance(exclusions, list) else [],
                    "summary": summary[:200] if summary else "",
                })
        
        return json.dumps(products, ensure_ascii=False, indent=2)
    
    def ask(self, question: str) -> str:
        """Pose une question au conseiller"""
        if not self.model:
            return "Désolé, le service IA n'est pas disponible."
        
        # Ajouter à l'historique
        self.conversation_history.append({"role": "user", "content": question})
        
        # Construire le prompt
        history_text = "\n".join([
            f"{'Utilisateur' if m['role'] == 'user' else 'Conseiller'}: {m['content']}"
            for m in self.conversation_history[-6:]  # Garder les 6 derniers messages
        ])
        
        prompt = f"""Tu es un conseiller expert en assurance AGRICA (protection sociale agricole française).
Tu as accès aux informations suivantes sur les produits:

{self.context[:15000]}

Historique de conversation:
{history_text}

Instructions:
- Réponds de manière claire et professionnelle
- Cite les produits et garanties spécifiques quand pertinent
- Si tu ne connais pas la réponse, dis-le honnêtement
- Propose des alternatives si la demande ne correspond pas exactement à un produit
- Utilise un ton amical mais professionnel

Question de l'utilisateur: {question}

Réponse:"""

        try:
            response = self.model.generate_content(prompt)
            answer = response.text.strip()
            
            # Ajouter à l'historique
            self.conversation_history.append({"role": "assistant", "content": answer})
            
            return answer
        except Exception as e:
            return f"Erreur lors de la génération de la réponse: {e}"
    
    def get_product_info(self, product_name: str) -> dict:
        """Récupère les infos détaillées d'un produit"""
        for r in self.results:
            product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
            if product_name.lower() in product.lower():
                return {
                    "name": product,
                    "doc_type": r.get("document_type") or r.get("analysis", {}).get("type_document", ""),
                    "guarantees": r.get("guarantees", []) or r.get("analysis", {}).get("garanties", []),
                    "exclusions": r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", []),
                    "cotisations": r.get("cotisations") or r.get("analysis", {}).get("cotisations"),
                    "summary": r.get("summary") or r.get("analysis", {}).get("resume", ""),
                    "source": r.get("file_name", ""),
                }
        return {}
    
    def compare_products(self, product1: str, product2: str) -> str:
        """Compare deux produits"""
        info1 = self.get_product_info(product1)
        info2 = self.get_product_info(product2)
        
        if not info1 or not info2:
            return "Produit(s) non trouvé(s)."
        
        prompt = f"""Compare ces deux produits d'assurance AGRICA:

Produit 1: {json.dumps(info1, ensure_ascii=False, indent=2)}

Produit 2: {json.dumps(info2, ensure_ascii=False, indent=2)}

Fournis une comparaison structurée avec:
1. Points communs
2. Différences principales
3. Recommandation selon le profil"""

        if self.model:
            try:
                response = self.model.generate_content(prompt)
                return response.text.strip()
            except:
                pass
        
        return "Comparaison non disponible."
    
    def suggest_coverage(self, profile: dict) -> str:
        """Suggère une couverture selon le profil"""
        prompt = f"""En tant que conseiller AGRICA, suggère la meilleure couverture pour ce profil:

Profil: {json.dumps(profile, ensure_ascii=False)}

Produits disponibles:
{self.context[:10000]}

Fournis:
1. Produit(s) recommandé(s)
2. Justification
3. Garanties clés
4. Points d'attention"""

        if self.model:
            try:
                response = self.model.generate_content(prompt)
                return response.text.strip()
            except:
                pass
        
        return "Suggestion non disponible."


# ============================================================================
# INTERFACE PRINCIPALE
# ============================================================================

def print_header(title: str):
    print("\n" + "=" * 70)
    print(f"🏥 {title}")
    print("=" * 70)


def print_menu():
    print("\n" + "-" * 50)
    print("📋 MENU PRINCIPAL")
    print("-" * 50)
    print("1. Analyser les manques de données")
    print("2. Valider/Modifier les extractions")
    print("3. Générer Arbre de Décision + Knowledge Graph")
    print("4. Poser une question au Conseiller")
    print("5. Comparer deux produits")
    print("6. Obtenir une recommandation personnalisée")
    print("7. Afficher les statistiques")
    print("0. Quitter")
    print("-" * 50)


def main():
    print_header("CONSEILLER EN ASSURANCE VIRTUELLE AGRICA")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Charger les résultats
    results_path = Path("output_corpus_analysis/corpus_analysis_results.json")
    if not results_path.exists():
        print("❌ Résultats non trouvés. Exécutez d'abord pipeline_corpus_complet.py")
        return
    
    with open(results_path, "r", encoding="utf-8") as f:
        results = json.load(f)
    
    print(f"✅ {len(results)} documents chargés")
    
    # Initialiser les composants
    gap_analyzer = DataGapAnalyzer()
    validator = DataValidator(str(results_path))
    kb = KnowledgeBuilder(results)
    
    # Construire KG et arbre (ou charger si existants)
    kg_path = Path("output_corpus_analysis/knowledge_graph.json")
    tree_path = Path("output_corpus_analysis/decision_tree.json")
    
    if kg_path.exists():
        with open(kg_path, "r", encoding="utf-8") as f:
            knowledge_graph = json.load(f)
        print("✅ Knowledge Graph chargé")
    else:
        print("🔨 Construction du Knowledge Graph...")
        knowledge_graph = kb.build_knowledge_graph()
        knowledge_graph = kb.enrich_with_llm(knowledge_graph)
        with open(kg_path, "w", encoding="utf-8") as f:
            json.dump(knowledge_graph, f, indent=2, ensure_ascii=False)
        print(f"✅ Knowledge Graph créé ({len(knowledge_graph['nodes'])} nœuds)")
    
    if tree_path.exists():
        with open(tree_path, "r", encoding="utf-8") as f:
            decision_tree = json.load(f)
        print("✅ Arbre de décision chargé")
    else:
        print("🔨 Construction de l'arbre de décision...")
        decision_tree = kb.build_decision_tree()
        with open(tree_path, "w", encoding="utf-8") as f:
            json.dump(decision_tree, f, indent=2, ensure_ascii=False)
        print("✅ Arbre de décision créé")
    
    # Initialiser le conseiller
    advisor = InsuranceAdvisor(knowledge_graph, decision_tree, results)
    print("✅ Conseiller virtuel initialisé")
    
    # Boucle principale
    while True:
        print_menu()
        choice = input("\n👉 Votre choix: ").strip()
        
        if choice == "0":
            print("\n👋 Au revoir!")
            break
        
        elif choice == "1":
            # Analyser les manques
            print_header("ANALYSE DES MANQUES DE DONNÉES")
            print("🔍 Analyse en cours...")
            
            analysis = gap_analyzer.analyze_all(results)
            
            print(f"\n📊 Résumé:")
            print(f"   • Documents analysés: {analysis['total_documents']}")
            print(f"   • Documents avec manques: {analysis['summary']['documents_needing_review']}")
            print(f"   • Champs manquants total: {analysis['summary']['total_missing_fields']}")
            print(f"   • Complétude moyenne: {analysis['summary']['average_completeness']}%")
            
            if analysis['documents_with_gaps']:
                print(f"\n📋 Documents nécessitant révision:")
                for gap in analysis['documents_with_gaps'][:10]:
                    print(f"\n   📄 {gap['file_name']}")
                    print(f"      Complétude: {gap['completeness_score']}%")
                    if gap['missing_fields']:
                        print(f"      Champs manquants: {', '.join(m['label'] for m in gap['missing_fields'])}")
                    if gap['ai_questions']:
                        print(f"      ❓ Questions IA:")
                        for q in gap['ai_questions'][:3]:
                            print(f"         • {q.get('question', q)}")
            
            # Sauvegarder l'analyse
            with open("output_corpus_analysis/data_gaps_analysis.json", "w", encoding="utf-8") as f:
                json.dump(analysis, f, indent=2, ensure_ascii=False)
            print(f"\n💾 Analyse sauvegardée: output_corpus_analysis/data_gaps_analysis.json")
        
        elif choice == "2":
            # Valider/Modifier
            print_header("VALIDATION ET MODIFICATION DES EXTRACTIONS")
            docs = validator.list_documents()
            
            print("\n📚 Documents disponibles:")
            for doc in docs[:20]:
                status_icon = "✅" if doc['status'] == 'success' else "⚠️"
                print(f"   [{doc['index']:02d}] {status_icon} {doc['file_name'][:50]}")
                print(f"        Produit: {doc['product'][:40]}...")
            
            doc_idx = input("\n📝 Index du document à modifier (ou 'q' pour quitter): ").strip()
            if doc_idx.lower() == 'q':
                continue
            
            try:
                idx = int(doc_idx)
                doc = validator.get_document(idx)
                
                if doc:
                    print(f"\n📄 Document: {doc.get('file_name', '')}")
                    print(f"   Produit: {doc.get('product_name') or doc.get('analysis', {}).get('produit', 'N/A')}")
                    
                    print("\n   Champs modifiables:")
                    print("   1. product_name / analysis.produit")
                    print("   2. document_type / analysis.type_document")
                    print("   3. effective_date / analysis.date_effet")
                    print("   4. Ajouter une garantie")
                    
                    action = input("\n   Action (1-4 ou 'q'): ").strip()
                    
                    if action == "4":
                        g_name = input("   Nom de la garantie: ").strip()
                        g_desc = input("   Description: ").strip()
                        g_amount = input("   Taux/Montant: ").strip()
                        
                        if g_name:
                            validator.add_guarantee(idx, {
                                "nom": g_name,
                                "description": g_desc,
                                "taux_ou_montant": g_amount,
                            })
                            validator.save()
                            print("   ✅ Garantie ajoutée et sauvegardée!")
                    elif action in ["1", "2", "3"]:
                        field_map = {
                            "1": "analysis.produit",
                            "2": "analysis.type_document",
                            "3": "analysis.date_effet",
                        }
                        field = field_map[action]
                        new_val = input(f"   Nouvelle valeur pour {field}: ").strip()
                        if new_val:
                            validator.update_field(idx, field, new_val)
                            validator.save()
                            print("   ✅ Modification sauvegardée!")
            except ValueError:
                print("   ❌ Index invalide")
        
        elif choice == "3":
            # Régénérer KG et arbre
            print_header("GÉNÉRATION ARBRE DE DÉCISION + KNOWLEDGE GRAPH")
            
            print("🔨 Régénération avec les données actuelles...")
            
            # Recharger les résultats (avec modifications éventuelles)
            with open(results_path, "r", encoding="utf-8") as f:
                results = json.load(f)
            
            kb = KnowledgeBuilder(results)
            
            print("   📊 Construction du Knowledge Graph...")
            knowledge_graph = kb.build_knowledge_graph()
            print(f"      • {len(knowledge_graph['nodes'])} nœuds")
            print(f"      • {len(knowledge_graph['edges'])} relations")
            
            print("   🤖 Enrichissement LLM...")
            knowledge_graph = kb.enrich_with_llm(knowledge_graph)
            
            with open(kg_path, "w", encoding="utf-8") as f:
                json.dump(knowledge_graph, f, indent=2, ensure_ascii=False)
            
            print("   🌳 Construction de l'arbre de décision...")
            decision_tree = kb.build_decision_tree()
            
            with open(tree_path, "w", encoding="utf-8") as f:
                json.dump(decision_tree, f, indent=2, ensure_ascii=False)
            
            print(f"\n✅ Fichiers générés:")
            print(f"   • {kg_path}")
            print(f"   • {tree_path}")
            
            # Mettre à jour le conseiller
            advisor = InsuranceAdvisor(knowledge_graph, decision_tree, results)
        
        elif choice == "4":
            # Poser une question
            print_header("CONSEILLER EN ASSURANCE VIRTUELLE")
            print("💬 Posez vos questions (tapez 'q' pour quitter)")
            
            while True:
                question = input("\n🙋 Vous: ").strip()
                if question.lower() in ['q', 'quit', 'exit']:
                    break
                if not question:
                    continue
                
                print("\n🤖 Conseiller: ", end="")
                response = advisor.ask(question)
                print(response)
        
        elif choice == "5":
            # Comparer deux produits
            print_header("COMPARAISON DE PRODUITS")
            
            # Lister les produits
            products = set()
            for r in results:
                p = r.get("product_name") or r.get("analysis", {}).get("produit", "")
                if p:
                    products.add(p[:60])
            
            print("📦 Produits disponibles:")
            for i, p in enumerate(sorted(products)[:20], 1):
                print(f"   {i}. {p}")
            
            p1 = input("\n🔍 Nom du premier produit (ou partie): ").strip()
            p2 = input("🔍 Nom du second produit (ou partie): ").strip()
            
            if p1 and p2:
                print("\n📊 Comparaison en cours...")
                comparison = advisor.compare_products(p1, p2)
                print(f"\n{comparison}")
        
        elif choice == "6":
            # Recommandation personnalisée
            print_header("RECOMMANDATION PERSONNALISÉE")
            
            print("📝 Décrivez votre profil:")
            situation = input("   Situation (salarié/exploitant/retraité): ").strip()
            sector = input("   Secteur (agriculture/élevage/viticulture/autre): ").strip()
            needs = input("   Besoins (santé/prévoyance/retraite): ").strip()
            family = input("   Situation familiale (célibataire/famille): ").strip()
            
            profile = {
                "situation_professionnelle": situation,
                "secteur_activite": sector,
                "besoins_couverture": needs,
                "situation_familiale": family,
            }
            
            print("\n🤖 Analyse de votre profil...")
            recommendation = advisor.suggest_coverage(profile)
            print(f"\n{recommendation}")
        
        elif choice == "7":
            # Statistiques
            print_header("STATISTIQUES DU CORPUS")
            
            stats = {
                "total_documents": len(results),
                "success": sum(1 for r in results if r.get("status") == "success"),
                "products": set(),
                "guarantees": 0,
                "doc_types": {},
            }
            
            for r in results:
                p = r.get("product_name") or r.get("analysis", {}).get("produit", "")
                if p:
                    stats["products"].add(p)
                
                g = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
                stats["guarantees"] += len(g)
                
                dt = r.get("document_type") or r.get("analysis", {}).get("type_document", "Autre")
                stats["doc_types"][dt] = stats["doc_types"].get(dt, 0) + 1
            
            print(f"\n📊 Statistiques:")
            print(f"   • Documents totaux: {stats['total_documents']}")
            print(f"   • Analyses réussies: {stats['success']}")
            print(f"   • Produits uniques: {len(stats['products'])}")
            print(f"   • Garanties extraites: {stats['guarantees']}")
            
            print(f"\n📁 Types de documents:")
            for dt, count in sorted(stats["doc_types"].items(), key=lambda x: -x[1]):
                print(f"   • {dt}: {count}")
            
            if knowledge_graph:
                print(f"\n🕸️ Knowledge Graph:")
                print(f"   • Nœuds: {len(knowledge_graph.get('nodes', []))}")
                print(f"   • Relations: {len(knowledge_graph.get('edges', []))}")
        
        else:
            print("❌ Choix invalide")


if __name__ == "__main__":
    main()
