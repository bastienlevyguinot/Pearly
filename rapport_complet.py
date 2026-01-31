#!/usr/bin/env python3
"""
📊 RAPPORT COMPLET - Système Conseiller Virtuel AGRICA

Ce script génère un rapport complet montrant:
1. Les questions IA sur les manques de données
2. Comment modifier les données extraites
3. Le Knowledge Graph et l'arbre de décision
4. Les réponses du chatbot à des questions types
"""

import os
import json
from pathlib import Path
from datetime import datetime

# Configuration
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

print("=" * 70)
print("📊 RAPPORT COMPLET - CONSEILLER VIRTUEL AGRICA")
print("=" * 70)
print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

base = Path("/Users/evanmse/Documents/Github/Hack-In-Saclay---Conseiller-en-Assurance-virtuelle/output_corpus_analysis")

# =============================================================================
# SECTION 1: ANALYSE DES MANQUES DE DONNÉES
# =============================================================================
print("\n" + "=" * 70)
print("📋 1. QUESTIONS IA SUR LES MANQUES DE DONNÉES")
print("=" * 70)

with open(base / "data_gaps_analysis.json", "r", encoding="utf-8") as f:
    gaps = json.load(f)

print(f"\n📊 Statistiques globales:")
print(f"   • Documents analysés: {gaps['total_documents']}")
print(f"   • Documents avec manques: {gaps['summary']['documents_needing_review']}")
print(f"   • Complétude moyenne: {gaps['summary']['average_completeness']}%")

print(f"\n🔍 Top 5 documents nécessitant révision:")
print("-" * 60)

for i, doc in enumerate(gaps["documents_with_gaps"][:5], 1):
    print(f"\n{i}. 📄 {doc['file_name'][:55]}")
    print(f"   Complétude: {doc['completeness_score']}%")
    
    if doc['missing_fields']:
        missing = [m['label'] for m in doc['missing_fields']]
        print(f"   ❌ Champs manquants: {', '.join(missing)}")
    
    if doc.get('ai_questions'):
        print(f"   ❓ Questions générées par l'IA:")
        for q in doc['ai_questions'][:2]:
            print(f"      • {q[:70]}...")

# =============================================================================
# SECTION 2: MODIFICATION DES DONNÉES
# =============================================================================
print("\n" + "=" * 70)
print("✏️ 2. COMMENT MODIFIER LES DONNÉES EXTRAITES")
print("=" * 70)

print("""
📝 Interface de Validation des Extractions
------------------------------------------

Les données extraites peuvent être modifiées de plusieurs façons:

1. FICHIER JSON DIRECT
   Emplacement: output_corpus_analysis/corpus_analysis_results.json
   
   Structure d'un document:
   {
     "file_name": "document.pdf",
     "product_name": "Convention CCN52",     ← MODIFIABLE
     "document_type": "Conditions Générales", ← MODIFIABLE
     "effective_date": "01/01/2024",         ← MODIFIABLE
     "guarantees": [                         ← MODIFIABLE
       {
         "nom": "Prévoyance",
         "description": "Capital décès...",
         "taux_ou_montant": "100% du SAB"
       }
     ],
     "exclusions": ["Sport à risque", ...]   ← MODIFIABLE
   }

2. VIA LE SCRIPT conseiller_virtuel.py
   Option 2: "Valider/Modifier les extractions"
   
   Commandes disponibles:
   • list         - Lister tous les documents
   • show <n>     - Afficher le document n°
   • edit <n>     - Modifier le document n°
   • add <n>      - Ajouter une garantie au doc n°
   • save         - Sauvegarder les modifications

3. EXEMPLE DE MODIFICATION
   
   Avant:
     "product_name": ""  (manquant)
   
   Après modification:
     "product_name": "Couverture Santé CCN52 Avenant 51"

4. RE-ANALYSE APRÈS MODIFICATION
   Après modification, relancer:
   $ python3 generer_tout.py
   
   Cela régénérera:
   - Le Knowledge Graph avec les nouvelles données
   - L'arbre de décision mis à jour
   - Les questions IA actualisées
""")

# =============================================================================
# SECTION 3: KNOWLEDGE GRAPH
# =============================================================================
print("\n" + "=" * 70)
print("🕸️ 3. KNOWLEDGE GRAPH")
print("=" * 70)

with open(base / "knowledge_graph.json", "r", encoding="utf-8") as f:
    kg = json.load(f)

print(f"\n📊 Structure du Knowledge Graph:")
print(f"   • Organisation racine: AGRICA")
print(f"   • Total de nœuds: {len(kg['nodes'])}")
print(f"   • Total de relations: {len(kg['edges'])}")
print(f"   • Produits: {kg['metadata']['total_products']}")
print(f"   • Garanties: {kg['metadata']['total_guarantees']}")

# Compter les types de nœuds
node_types = {}
for node in kg['nodes']:
    t = node['type']
    node_types[t] = node_types.get(t, 0) + 1

print(f"\n📦 Types de nœuds:")
for t, count in node_types.items():
    print(f"   • {t}: {count}")

# Afficher quelques produits
print(f"\n🏷️ Exemples de produits dans le graphe:")
products = [n for n in kg['nodes'] if n['type'] == 'product'][:5]
for p in products:
    print(f"   • {p['label'][:60]}")

# Afficher les insights LLM si présents
if 'llm_insights' in kg.get('metadata', {}):
    print(f"\n💡 Insights IA sur les produits:")
    for insight in kg['metadata']['llm_insights'][:3]:
        print(f"   • {insight}")

# =============================================================================
# SECTION 4: ARBRE DE DÉCISION
# =============================================================================
print("\n" + "=" * 70)
print("🌳 4. ARBRE DE DÉCISION")
print("=" * 70)

with open(base / "decision_tree.json", "r", encoding="utf-8") as f:
    tree = json.load(f)

print(f"\n📊 Structure de l'arbre:")
print(f"   Question racine: '{tree['question']}'")
print(f"   Branches principales: {len(tree['children'])}")

print(f"\n🔀 Parcours de l'arbre:")
print(f"\n   [RACINE] {tree['question']}")

for branch in tree['children']:
    coverage = branch.get('coverage_type', branch.get('id', ''))
    children = branch.get('children', [])
    print(f"\n   ├── [{coverage}] {branch.get('question', '')[:50]}")
    print(f"   │   Produits: {len(children)}")
    
    for prod in children[:3]:
        name = prod.get('title', prod.get('name', ''))[:45]
        print(f"   │   ├── 📦 {name}")

print("\n   ... (suite dans decision_tree.json)")

# =============================================================================
# SECTION 5: DÉMONSTRATION CHATBOT
# =============================================================================
print("\n" + "=" * 70)
print("💬 5. DÉMONSTRATION DU CHATBOT CONSEILLER")
print("=" * 70)

# Importer Gemini
try:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    model = genai.GenerativeModel("gemini-2.0-flash")
    GEMINI_OK = True
except:
    GEMINI_OK = False

if GEMINI_OK:
    # Charger les résultats
    with open(base / "corpus_analysis_results.json", "r", encoding="utf-8") as f:
        results = json.load(f)
    
    # Construire contexte simplifié
    context_data = []
    for r in results[:15]:
        product = r.get("product_name") or r.get("analysis", {}).get("produit", "")
        guarantees = r.get("guarantees", []) or r.get("analysis", {}).get("garanties", [])
        if product:
            context_data.append({
                "produit": product[:100],
                "garanties": [g.get("nom", "")[:50] for g in guarantees if isinstance(g, dict)][:5],
            })
    
    context = json.dumps(context_data, ensure_ascii=False, indent=2)
    
    # Questions de démonstration
    questions = [
        "Quels produits de prévoyance proposez-vous?",
        "Quelle couverture santé pour les cadres du secteur agricole?",
        "Quels sont les avantages du régime Alsace-Moselle?",
    ]
    
    for q in questions:
        print(f"\n🙋 Question: {q}")
        print("-" * 50)
        
        prompt = f"""Tu es un conseiller AGRICA expert. Réponds brièvement.

Produits disponibles:
{context[:8000]}

Question: {q}

Réponds en max 100 mots."""

        try:
            response = model.generate_content(prompt)
            print(f"🤖 Conseiller: {response.text.strip()}")
        except Exception as e:
            print(f"❌ Erreur: {e}")

else:
    print("\n⚠️ Gemini non disponible pour la démo chatbot")

# =============================================================================
# RÉSUMÉ FINAL
# =============================================================================
print("\n" + "=" * 70)
print("📋 RÉSUMÉ - FICHIERS GÉNÉRÉS")
print("=" * 70)

files = [
    ("corpus_analysis_results.json", "Données extraites de 42 documents"),
    ("data_gaps_analysis.json", "Analyse des manques avec questions IA"),
    ("knowledge_graph.json", f"Knowledge Graph ({len(kg['nodes'])} nœuds)"),
    ("decision_tree.json", f"Arbre de décision ({len(tree['children'])} branches)"),
]

print(f"\n📁 Fichiers dans output_corpus_analysis/:")
for fname, desc in files:
    fpath = base / fname
    size = fpath.stat().st_size / 1024
    print(f"   • {fname} ({size:.1f} KB)")
    print(f"     └─ {desc}")

print("\n" + "=" * 70)
print("🎯 PROCHAINES ÉTAPES")
print("=" * 70)
print("""
1. Réviser les documents avec manques (voir data_gaps_analysis.json)
2. Compléter les informations manquantes dans corpus_analysis_results.json
3. Relancer generer_tout.py pour mettre à jour le KG et l'arbre
4. Utiliser chatbot.py pour poser des questions interactives

💡 Pour le chatbot interactif:
   $ python3 chatbot.py
""")

print("\n✅ Rapport terminé!")
