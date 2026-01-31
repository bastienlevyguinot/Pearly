#!/usr/bin/env python3
"""
Génération Automatique: Analyse des manques + KG + Arbre + Chatbot

Ce script génère automatiquement:
1. L'analyse des manques de données avec questions IA
2. Le Knowledge Graph enrichi par LLM
3. L'arbre de décision
4. Démonstration du chatbot
"""

import os
import sys
import json
import time
import hashlib
from pathlib import Path
from datetime import datetime

# Configuration API
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Import Gemini
try:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    model = genai.GenerativeModel("gemini-2.0-flash")
    GEMINI_OK = True
    print("✅ Gemini initialisé")
except Exception as e:
    GEMINI_OK = False
    model = None
    print(f"⚠️ Gemini non disponible: {e}")


def print_header(title: str):
    print("\n" + "=" * 70)
    print(f"🏥 {title}")
    print("=" * 70)


def analyze_data_gaps(results: list[dict]) -> dict:
    """Analyse les manques de données"""
    required_fields = {
        "product_name": "Nom du produit",
        "document_type": "Type de document", 
        "effective_date": "Date d'effet",
        "guarantees": "Liste des garanties",
        "exclusions": "Exclusions",
        "cotisations": "Cotisations",
    }
    
    analysis = {
        "timestamp": datetime.now().isoformat(),
        "total_documents": len(results),
        "documents_with_gaps": [],
        "summary": {
            "total_missing_fields": 0,
            "incomplete_guarantees": 0,
            "average_completeness": 0,
            "documents_needing_review": 0,
        },
    }
    
    completeness_scores = []
    
    for r in results:
        gaps = {
            "file_name": r.get("file_name", ""),
            "missing_fields": [],
            "incomplete_guarantees": [],
            "completeness_score": 0,
            "ai_questions": [],
        }
        
        # Vérifier les champs
        for field, label in required_fields.items():
            value = r.get(field) or r.get("analysis", {}).get(field.replace("_", ""))
            if field == "guarantees":
                value = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
            if field == "exclusions":
                value = r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", [])
            if field == "document_type":
                value = r.get("document_type") or r.get("analysis", {}).get("type_document", "")
            if field == "product_name":
                value = r.get("product_name") or r.get("analysis", {}).get("produit", "")
            if field == "effective_date":
                value = r.get("effective_date") or r.get("analysis", {}).get("date_effet", "")
            
            if not value or (isinstance(value, list) and len(value) == 0):
                gaps["missing_fields"].append({
                    "field": field,
                    "label": label,
                })
        
        # Score de complétude
        total = len(required_fields)
        missing = len(gaps["missing_fields"])
        gaps["completeness_score"] = round((total - missing) / total * 100, 1)
        completeness_scores.append(gaps["completeness_score"])
        
        # Si manques, générer questions IA
        if gaps["missing_fields"] and GEMINI_OK:
            product = r.get("product_name") or r.get("analysis", {}).get("produit", "Inconnu")
            missing_labels = [m["label"] for m in gaps["missing_fields"]]
            
            prompt = f"""Pour le produit d'assurance AGRICA "{product}", génère 2-3 questions pour obtenir:
{', '.join(missing_labels)}

Format JSON: {{"questions": ["question1", "question2"]}}"""
            
            try:
                response = model.generate_content(prompt)
                text = response.text.strip()
                if "```" in text:
                    text = text.split("```")[1].replace("json", "").strip()
                data = json.loads(text)
                gaps["ai_questions"] = data.get("questions", [])
            except:
                pass
        
        if gaps["missing_fields"]:
            analysis["documents_with_gaps"].append(gaps)
            analysis["summary"]["documents_needing_review"] += 1
        
        analysis["summary"]["total_missing_fields"] += len(gaps["missing_fields"])
    
    if completeness_scores:
        analysis["summary"]["average_completeness"] = round(sum(completeness_scores) / len(completeness_scores), 1)
    
    return analysis


def build_knowledge_graph(results: list[dict]) -> dict:
    """Construit le Knowledge Graph"""
    kg = {
        "nodes": [],
        "edges": [],
        "metadata": {
            "created_at": datetime.now().isoformat(),
            "total_products": 0,
            "total_guarantees": 0,
        }
    }
    
    node_ids = set()
    
    # Noeud racine AGRICA
    kg["nodes"].append({
        "id": "agrica",
        "type": "organization",
        "label": "AGRICA",
        "properties": {"description": "Groupe de protection sociale agricole"}
    })
    
    for r in results:
        product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
        if not product:
            continue
        
        product_id = f"p_{hashlib.md5(product.encode()).hexdigest()[:8]}"
        
        if product_id not in node_ids:
            node_ids.add(product_id)
            kg["nodes"].append({
                "id": product_id,
                "type": "product",
                "label": product[:80],
                "properties": {
                    "full_name": product,
                    "doc_type": r.get("document_type") or r.get("analysis", {}).get("type_document", ""),
                    "source": r.get("file_name", ""),
                }
            })
            kg["metadata"]["total_products"] += 1
            
            kg["edges"].append({
                "source": "agrica",
                "target": product_id,
                "type": "offers",
            })
        
        # Garanties
        guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
        for g in guarantees:
            if isinstance(g, dict):
                g_name = g.get("nom", "")
                if not g_name:
                    continue
                
                g_id = f"g_{hashlib.md5(g_name.encode()).hexdigest()[:8]}"
                
                if g_id not in node_ids:
                    node_ids.add(g_id)
                    kg["nodes"].append({
                        "id": g_id,
                        "type": "guarantee",
                        "label": g_name[:60],
                        "properties": {
                            "description": g.get("description", ""),
                            "amount": g.get("taux_ou_montant", ""),
                        }
                    })
                    kg["metadata"]["total_guarantees"] += 1
                
                edge_id = f"{product_id}_{g_id}"
                if edge_id not in node_ids:
                    node_ids.add(edge_id)
                    kg["edges"].append({
                        "source": product_id,
                        "target": g_id,
                        "type": "includes",
                    })
        
        # Exclusions (top 3)
        exclusions = r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", [])
        for e in exclusions[:3]:
            if isinstance(e, str) and e:
                e_id = f"e_{hashlib.md5(e.encode()).hexdigest()[:8]}"
                
                if e_id not in node_ids:
                    node_ids.add(e_id)
                    kg["nodes"].append({
                        "id": e_id,
                        "type": "exclusion",
                        "label": e[:50] + "..." if len(e) > 50 else e,
                    })
                
                edge_id = f"{product_id}_{e_id}"
                if edge_id not in node_ids:
                    node_ids.add(edge_id)
                    kg["edges"].append({
                        "source": product_id,
                        "target": e_id,
                        "type": "excludes",
                    })
    
    return kg


def build_decision_tree(results: list[dict]) -> dict:
    """Construit l'arbre de décision"""
    tree = {
        "id": "root",
        "question": "Quel type de couverture recherchez-vous?",
        "children": []
    }
    
    # Classifier les produits
    coverages = {"Santé": [], "Prévoyance": [], "Retraite": [], "Autre": []}
    
    for r in results:
        product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
        if not product:
            continue
        
        product_lower = product.lower()
        if "santé" in product_lower or "sante" in product_lower:
            category = "Santé"
        elif "prévoyance" in product_lower or "prevoyance" in product_lower:
            category = "Prévoyance"
        elif "retraite" in product_lower:
            category = "Retraite"
        else:
            category = "Autre"
        
        if product not in [p["name"] for p in coverages[category]]:
            coverages[category].append({
                "name": product,
                "source": r.get("file_name", ""),
                "guarantees": r.get("guarantees", []) or r.get("analysis", {}).get("garanties", []),
            })
    
    for coverage_type, products in coverages.items():
        if not products:
            continue
        
        coverage_node = {
            "id": f"coverage_{coverage_type.lower()}",
            "question": f"Quel produit {coverage_type} vous intéresse?",
            "coverage_type": coverage_type,
            "products_count": len(products),
            "children": []
        }
        
        for p in products[:10]:
            coverage_node["children"].append({
                "id": f"product_{hashlib.md5(p['name'].encode()).hexdigest()[:8]}",
                "type": "product",
                "name": p["name"][:80],
                "source": p["source"],
                "guarantees_count": len(p["guarantees"]),
            })
        
        tree["children"].append(coverage_node)
    
    return tree


def enrich_kg_with_llm(kg: dict) -> dict:
    """Enrichit le KG avec analyse LLM"""
    if not GEMINI_OK:
        return kg
    
    products = [n["label"] for n in kg["nodes"] if n["type"] == "product"][:15]
    
    prompt = f"""Analyse ces produits d'assurance AGRICA et génère des insights:

Produits: {json.dumps(products, ensure_ascii=False)}

Réponds en JSON:
{{
    "categories": [{{"name": str, "products_keywords": [str]}}],
    "insights": [str],
    "recommendations": [str]
}}"""

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()
        if "```" in text:
            text = text.split("```")[1].replace("json", "").strip()
        enrichment = json.loads(text)
        kg["metadata"]["llm_categories"] = enrichment.get("categories", [])
        kg["metadata"]["llm_insights"] = enrichment.get("insights", [])
        kg["metadata"]["llm_recommendations"] = enrichment.get("recommendations", [])
    except Exception as e:
        kg["metadata"]["enrichment_error"] = str(e)
    
    return kg


def demo_chatbot(results: list[dict]):
    """Démonstration du chatbot"""
    print("\n" + "-" * 50)
    print("💬 DÉMONSTRATION DU CHATBOT")
    print("-" * 50)
    
    # Construire le contexte
    products_context = []
    for r in results[:20]:
        product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
        guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
        summary = r.get("summary") or r.get("analysis", {}).get("resume", "")
        
        if product:
            products_context.append({
                "product": product[:100],
                "guarantees": [g.get("nom", "")[:50] for g in guarantees if isinstance(g, dict)][:5],
                "summary": summary[:150] if summary else "",
            })
    
    context = json.dumps(products_context, ensure_ascii=False, indent=2)
    
    # Questions de démonstration
    demo_questions = [
        "Quels sont les produits de prévoyance disponibles?",
        "Quelles garanties sont incluses dans la couverture santé CCN52?",
        "Quelle est la différence entre le régime Alsace-Moselle et le régime général?",
    ]
    
    for q in demo_questions:
        print(f"\n🙋 Question: {q}")
        
        if not GEMINI_OK:
            print("   ⚠️ Gemini non disponible")
            continue
        
        prompt = f"""Tu es un conseiller expert AGRICA. Réponds à cette question.

Contexte (produits disponibles):
{context[:10000]}

Question: {q}

Réponds de manière concise et professionnelle (max 150 mots)."""

        try:
            response = model.generate_content(prompt)
            print(f"\n🤖 Conseiller: {response.text.strip()}")
        except Exception as e:
            print(f"   ❌ Erreur: {e}")
        
        time.sleep(1)


def main():
    print_header("GÉNÉRATION COMPLÈTE: ANALYSE + KG + ARBRE + CHATBOT")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Charger les résultats
    results_path = Path("output_corpus_analysis/corpus_analysis_results.json")
    if not results_path.exists():
        print("❌ Résultats non trouvés. Exécutez d'abord pipeline_corpus_complet.py")
        return
    
    with open(results_path, "r", encoding="utf-8") as f:
        results = json.load(f)
    
    print(f"✅ {len(results)} documents chargés")
    
    output_dir = Path("output_corpus_analysis")
    
    # 1. Analyse des manques de données
    print_header("1. ANALYSE DES MANQUES DE DONNÉES")
    print("🔍 Analyse en cours...")
    
    gaps_analysis = analyze_data_gaps(results)
    
    print(f"\n📊 Résumé:")
    print(f"   • Documents analysés: {gaps_analysis['total_documents']}")
    print(f"   • Documents avec manques: {gaps_analysis['summary']['documents_needing_review']}")
    print(f"   • Complétude moyenne: {gaps_analysis['summary']['average_completeness']}%")
    
    if gaps_analysis["documents_with_gaps"]:
        print(f"\n📋 Documents nécessitant révision:")
        for gap in gaps_analysis["documents_with_gaps"][:5]:
            print(f"\n   📄 {gap['file_name'][:50]}")
            print(f"      Complétude: {gap['completeness_score']}%")
            if gap['missing_fields']:
                missing = [m['label'] for m in gap['missing_fields']]
                print(f"      ❌ Manquant: {', '.join(missing)}")
            if gap['ai_questions']:
                print(f"      ❓ Questions IA:")
                for q in gap['ai_questions'][:2]:
                    print(f"         • {q[:70]}...")
    
    with open(output_dir / "data_gaps_analysis.json", "w", encoding="utf-8") as f:
        json.dump(gaps_analysis, f, indent=2, ensure_ascii=False)
    print(f"\n💾 Sauvegardé: data_gaps_analysis.json")
    
    # 2. Knowledge Graph
    print_header("2. CONSTRUCTION DU KNOWLEDGE GRAPH")
    print("🕸️ Construction en cours...")
    
    kg = build_knowledge_graph(results)
    print(f"   • {kg['metadata']['total_products']} produits")
    print(f"   • {kg['metadata']['total_guarantees']} garanties")
    print(f"   • {len(kg['edges'])} relations")
    
    print("\n🤖 Enrichissement LLM...")
    kg = enrich_kg_with_llm(kg)
    
    if "llm_insights" in kg.get("metadata", {}):
        print("\n💡 Insights IA:")
        for insight in kg["metadata"]["llm_insights"][:3]:
            print(f"   • {insight}")
    
    with open(output_dir / "knowledge_graph.json", "w", encoding="utf-8") as f:
        json.dump(kg, f, indent=2, ensure_ascii=False)
    print(f"\n💾 Sauvegardé: knowledge_graph.json")
    
    # 3. Arbre de décision
    print_header("3. CONSTRUCTION DE L'ARBRE DE DÉCISION")
    print("🌳 Construction en cours...")
    
    tree = build_decision_tree(results)
    
    print(f"\n📊 Structure de l'arbre:")
    for child in tree["children"]:
        print(f"   🏷️ {child['coverage_type']}: {child['products_count']} produits")
    
    with open(output_dir / "decision_tree.json", "w", encoding="utf-8") as f:
        json.dump(tree, f, indent=2, ensure_ascii=False)
    print(f"\n💾 Sauvegardé: decision_tree.json")
    
    # 4. Démonstration chatbot
    print_header("4. DÉMONSTRATION DU CHATBOT CONSEILLER")
    demo_chatbot(results)
    
    # Résumé final
    print_header("RÉSUMÉ FINAL")
    print(f"\n📁 Fichiers générés dans {output_dir}/:")
    print("   • corpus_analysis_results.json - Données extraites")
    print("   • data_gaps_analysis.json - Analyse des manques")
    print("   • knowledge_graph.json - Knowledge Graph")
    print("   • decision_tree.json - Arbre de décision")
    
    print(f"\n📊 Statistiques:")
    print(f"   • {len(results)} documents traités")
    print(f"   • {kg['metadata']['total_products']} produits identifiés")
    print(f"   • {kg['metadata']['total_guarantees']} garanties extraites")
    print(f"   • {gaps_analysis['summary']['average_completeness']}% complétude moyenne")
    
    print("\n✅ Génération terminée!")
    print("\n💡 Pour utiliser le chatbot interactif, lancez:")
    print("   python3 conseiller_virtuel.py")


if __name__ == "__main__":
    main()
