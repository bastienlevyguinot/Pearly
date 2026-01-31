#!/usr/bin/env python3
"""
🤖 Chatbot Conseiller AGRICA - Interface Simplifiée

Posez vos questions sur les produits d'assurance AGRICA.
Basé sur le Knowledge Graph et l'arbre de décision générés.
"""

import os
import sys
import json
from pathlib import Path
from datetime import datetime

# Configuration API
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Import Gemini
try:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    model = genai.GenerativeModel("gemini-2.0-flash")
    print("✅ Gemini initialisé")
except Exception as e:
    print(f"❌ Erreur Gemini: {e}")
    sys.exit(1)


def load_data():
    """Charge les données du corpus"""
    base = Path("output_corpus_analysis")
    
    # Charger les résultats
    with open(base / "corpus_analysis_results.json", "r", encoding="utf-8") as f:
        results = json.load(f)
    
    # Charger le Knowledge Graph
    with open(base / "knowledge_graph.json", "r", encoding="utf-8") as f:
        kg = json.load(f)
    
    return results, kg


def build_context(results: list, kg: dict) -> str:
    """Construit le contexte pour le LLM"""
    # Extraire les produits uniques
    products = []
    for r in results[:25]:
        product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
        guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
        summary = r.get("summary") or r.get("analysis", {}).get("resume", "")
        exclusions = r.get("exclusions", []) or r.get("analysis", {}).get("exclusions", [])
        
        if product:
            p_info = {
                "produit": product[:120],
                "type_document": r.get("document_type", ""),
                "garanties": [
                    {
                        "nom": g.get("nom", ""),
                        "description": g.get("description", "")[:100] if g.get("description") else "",
                        "montant": g.get("taux_ou_montant", "")[:50] if g.get("taux_ou_montant") else "",
                    }
                    for g in (guarantees[:8] if guarantees else [])
                    if isinstance(g, dict)
                ],
                "exclusions": exclusions[:3] if exclusions else [],
                "resume": summary[:200] if summary else "",
            }
            products.append(p_info)
    
    # Ajouter les insights LLM si disponibles
    insights = kg.get("metadata", {}).get("llm_insights", [])
    
    context = {
        "produits": products,
        "statistiques": {
            "total_produits": kg.get("metadata", {}).get("total_products", 0),
            "total_garanties": kg.get("metadata", {}).get("total_guarantees", 0),
        },
        "insights": insights,
    }
    
    return json.dumps(context, ensure_ascii=False, indent=2)


def ask_question(question: str, context: str) -> str:
    """Pose une question au conseiller"""
    prompt = f"""Tu es un conseiller expert en assurance AGRICA, spécialisé dans les produits de prévoyance, santé et retraite du monde agricole.

CONTEXTE DES PRODUITS AGRICA DISPONIBLES:
{context[:15000]}

INSTRUCTIONS:
- Réponds de manière professionnelle, concise et précise
- Cite les produits spécifiques quand c'est pertinent
- Si tu n'as pas l'information exacte, dis-le clairement
- Propose des alternatives ou recommandations si possible
- Utilise des puces pour structurer ta réponse
- Maximum 200 mots

QUESTION DU CLIENT:
{question}

RÉPONSE DU CONSEILLER:"""

    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as e:
        return f"❌ Erreur lors de la génération de la réponse: {e}"


def main():
    print("\n" + "=" * 60)
    print("🏥 CONSEILLER EN ASSURANCE VIRTUEL AGRICA")
    print("=" * 60)
    print(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print()
    
    # Charger les données
    print("📊 Chargement des données...")
    try:
        results, kg = load_data()
        print(f"   ✅ {len(results)} documents")
        print(f"   ✅ {kg['metadata']['total_products']} produits")
        print(f"   ✅ {kg['metadata']['total_guarantees']} garanties")
    except Exception as e:
        print(f"❌ Erreur de chargement: {e}")
        return
    
    # Construire le contexte
    context = build_context(results, kg)
    
    print("\n" + "-" * 60)
    print("💬 Posez vos questions (tapez 'q' pour quitter)")
    print("-" * 60)
    
    # Questions exemples
    examples = [
        "Quels produits de prévoyance sont disponibles?",
        "Quelle est la différence entre Alsace-Moselle et régime général?",
        "Quelles garanties santé couvrent l'optique et le dentaire?",
    ]
    print("\n📝 Exemples de questions:")
    for i, ex in enumerate(examples, 1):
        print(f"   {i}. {ex}")
    
    print()
    
    while True:
        try:
            question = input("\n🙋 Votre question: ").strip()
        except EOFError:
            break
        
        if not question:
            continue
        
        if question.lower() in ['q', 'quit', 'exit', 'quitter']:
            print("\n👋 Au revoir!")
            break
        
        # Si c'est un numéro, utiliser l'exemple
        if question.isdigit() and 1 <= int(question) <= len(examples):
            question = examples[int(question) - 1]
            print(f"   → {question}")
        
        print("\n🤔 Réflexion en cours...")
        response = ask_question(question, context)
        
        print("\n🤖 Conseiller AGRICA:")
        print("-" * 40)
        print(response)
        print("-" * 40)


if __name__ == "__main__":
    main()
