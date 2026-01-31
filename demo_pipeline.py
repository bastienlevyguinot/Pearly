#!/usr/bin/env python3
"""
Démonstration complète du pipeline d'ingestion.

Ce script montre le flux complet:
1. Ingestion d'un document PDF/TXT
2. Extraction OCR
3. Analyse IA avec Gemini
4. Validation humaine (simulée)
5. Génération arbre de décision
6. Génération Knowledge Graph
7. Vérification de cohérence
"""

import sys
from pathlib import Path

# Ajouter le répertoire racine au path
sys.path.insert(0, str(Path(__file__).parent))

from pipeline import (
    create_pipeline,
    PipelineConfig,
    DocumentState,
)


def run_demo():
    """Exécute la démonstration complète"""
    
    print("=" * 70)
    print("🚀 DÉMONSTRATION DU PIPELINE D'INGESTION")
    print("=" * 70)
    
    # Configuration
    API_KEY = "REDACTED_API_KEY"
    
    # Trouver un fichier de test
    corpus_path = Path("Corpus_Offres-Produits_AGRICA")
    test_files = list(corpus_path.glob("**/*.txt"))
    
    if not test_files:
        print("❌ Aucun fichier de test trouvé")
        print("   Assurez-vous que le dossier Corpus_Offres-Produits_AGRICA existe")
        return 1
    
    test_file = test_files[0]
    
    print(f"\n� Document de test: {test_file.name}")
    print(f"   Chemin: {test_file}")
    print()
    
    # Créer le pipeline
    print("🔧 Configuration du pipeline...")
    print("   ⚠️  Mode démo: validation automatique activée")
    print()
    pipeline = create_pipeline(
        gemini_api_key=API_KEY,
        data_path="./data_pipeline",
        skip_validation=True,  # Auto-approuver pour la démo
    )
    
    # Forcer le passage même avec des manques critiques (démo)
    pipeline.config.auto_process = True
    
    # Définir des callbacks
    stages_info = {
        "ocr_extraction": "🔍 Extraction du texte",
        "ai_analysis": "🤖 Analyse IA (Gemini)",
        "human_validation": "👤 Validation humaine",
        "tree_generation": "🌳 Génération arbre de décision",
        "kg_generation": "🕸️  Génération Knowledge Graph",
        "coherence_check": "✅ Vérification cohérence",
        "completed": "🎉 Terminé!",
    }
    
    def on_stage_complete(doc, stage):
        info = stages_info.get(stage.value, stage.value)
        print(f"   {info}")
    
    pipeline.config.on_stage_complete = on_stage_complete
    
    # Lancer l'ingestion
    print("\n" + "-" * 50)
    print("📥 INGESTION EN COURS")
    print("-" * 50)
    
    try:
        document = pipeline.ingest(str(test_file))
        
        print("\n" + "-" * 50)
        print("📊 RÉSULTATS")
        print("-" * 50)
        
        # Afficher les résultats
        status = pipeline.get_status(document.doc_id)
        
        print(f"\n📋 Informations document:")
        print(f"   ID: {document.doc_id}")
        print(f"   Fichier: {document.filename}")
        print(f"   État: {status['state']}")
        print(f"   Résultat: {status['result']}")
        
        if document.extraction_result:
            ext = document.extraction_result
            print(f"\n📦 Produit détecté:")
            print(f"   Nom: {ext.product_name or 'Non détecté'}")
            print(f"   Code: {ext.product_code or 'Non détecté'}")
            print(f"   Assureur: {ext.insurer or 'Non détecté'}")
            print(f"   Confiance extraction: {ext.extraction_confidence:.1%}")
            
            print(f"\n📑 Éléments extraits: {len(ext.extracted_info)}")
            for i, info in enumerate(ext.extracted_info[:5]):
                print(f"   {i+1}. [{info.info_type.value}] {info.title}")
            if len(ext.extracted_info) > 5:
                print(f"   ... et {len(ext.extracted_info) - 5} autres")
            
            if ext.missing_info:
                print(f"\n⚠️  Informations manquantes: {len(ext.missing_info)}")
                for m in ext.missing_info[:3]:
                    print(f"   - [{m.severity.value}] {m.description[:60]}...")
        
        # Fichiers générés
        print(f"\n📁 Fichiers générés:")
        if document.decision_tree_path:
            print(f"   🌳 Arbre: {document.decision_tree_path}")
            
            # Afficher un aperçu de l'arbre
            import json
            with open(document.decision_tree_path, "r") as f:
                tree_data = json.load(f)
            print(f"      Nœuds: {len(tree_data.get('nodes', {}))}")
            
        if document.knowledge_graph_path:
            print(f"   🕸️  KG: {document.knowledge_graph_path}")
            
            # Afficher un aperçu du KG
            import json
            with open(document.knowledge_graph_path, "r") as f:
                kg_data = json.load(f)
            print(f"      Nœuds: {kg_data['metadata']['total_nodes']}")
            print(f"      Relations: {kg_data['metadata']['total_edges']}")
        
        print("\n" + "=" * 70)
        print("✨ DÉMONSTRATION TERMINÉE AVEC SUCCÈS!")
        print("=" * 70)
        
        print(f"\n💡 Pour explorer les résultats:")
        print(f"   - Arbre de décision (JSON): {document.decision_tree_path}")
        print(f"   - Knowledge Graph (JSON): {document.knowledge_graph_path}")
        print(f"   - Document (JSON): ./data_pipeline/documents/{document.doc_id}.json")
        
        return 0
        
    except Exception as e:
        print(f"\n❌ Erreur: {e}")
        import traceback
        traceback.print_exc()
        return 1


def show_architecture():
    """Affiche l'architecture du pipeline"""
    
    print("""
╔════════════════════════════════════════════════════════════════════╗
║                    ARCHITECTURE DU PIPELINE                        ║
╠════════════════════════════════════════════════════════════════════╣
║                                                                    ║
║  📄 Document PDF/TXT                                               ║
║         │                                                          ║
║         ▼                                                          ║
║  ┌──────────────────┐                                              ║
║  │ 1. OCR Extraction │  ◄── pypdf / pytesseract                    ║
║  └────────┬─────────┘                                              ║
║           │                                                        ║
║           ▼                                                        ║
║  ┌──────────────────┐                                              ║
║  │ 2. Analyse IA    │  ◄── Gemini 2.0 Flash                        ║
║  │    + Détection   │      - Extraction structurée                 ║
║  │      manques     │      - Détection infos manquantes            ║
║  └────────┬─────────┘                                              ║
║           │                                                        ║
║           ▼                                                        ║
║  ┌──────────────────┐                                              ║
║  │ 3. Validation    │  ◄── Workflow humain                         ║
║  │    Humaine       │      - Review extractions                    ║
║  │                  │      - Complétion manques                    ║
║  └────────┬─────────┘                                              ║
║           │                                                        ║
║           ├────────────────────┬───────────────────┐               ║
║           ▼                    ▼                   ▼               ║
║  ┌────────────────┐   ┌────────────────┐  ┌──────────────┐         ║
║  │ 4. Arbre de    │   │ 5. Knowledge   │  │ 6. Stockage  │         ║
║  │    Décision    │   │    Graph       │  │              │         ║
║  │    (OPA/JSON)  │   │    (NetworkX)  │  │              │         ║
║  └────────┬───────┘   └────────┬───────┘  └──────────────┘         ║
║           │                    │                                    ║
║           └────────┬───────────┘                                   ║
║                    ▼                                               ║
║           ┌────────────────┐                                       ║
║           │ 7. Vérification│  ◄── Gemini vérifie cohérence         ║
║           │    Cohérence   │      entre arbre et KG                ║
║           │    IA          │                                       ║
║           └────────────────┘                                       ║
║                                                                    ║
╚════════════════════════════════════════════════════════════════════╝
""")


if __name__ == "__main__":
    print()
    show_architecture()
    print()
    sys.exit(run_demo())
