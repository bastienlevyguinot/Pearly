#!/usr/bin/env python3
"""
CLI pour le pipeline d'ingestion de contrats.

Usage:
    python -m pipeline.cli ingest <fichier>      # Ingérer un nouveau document
    python -m pipeline.cli status <doc_id>       # Voir le statut
    python -m pipeline.cli list                   # Lister les documents
    python -m pipeline.cli resume <doc_id>       # Reprendre un traitement
    python -m pipeline.cli validate <doc_id>     # Validation interactive
    python -m pipeline.cli demo                   # Démonstration
"""

import argparse
import sys
from pathlib import Path

# Ajouter le répertoire parent au path
sys.path.insert(0, str(Path(__file__).parent.parent))

from pipeline import (
    create_pipeline,
    PipelineOrchestrator,
    PipelineConfig,
    DocumentState,
    InteractiveReviewer,
)


def cmd_ingest(args):
    """Ingère un nouveau document"""
    print("\n" + "="*60)
    print("📥 INGESTION DE DOCUMENT")
    print("="*60)
    
    # Vérifier le fichier
    file_path = Path(args.file)
    if not file_path.exists():
        print(f"❌ Fichier non trouvé: {file_path}")
        return 1
    
    # Créer le pipeline
    pipeline = create_pipeline(
        gemini_api_key=args.api_key or "",
        data_path=args.data_path,
        skip_validation=args.skip_validation,
    )
    
    print(f"\n📄 Fichier: {file_path.name}")
    print(f"📁 Stockage: {args.data_path}")
    print(f"🤖 Gemini: {'✅' if args.api_key else '❌ (mode mock)'}")
    print()
    
    # Ingérer
    document = pipeline.ingest(str(file_path), auto_process=not args.step_by_step)
    
    # Afficher le résultat
    status = pipeline.get_status(document.doc_id)
    print("\n" + "-"*40)
    print(f"📊 Résultat:")
    print(f"   ID: {status['doc_id']}")
    print(f"   État: {status['state']}")
    print(f"   Étape: {status['current_stage']}")
    print(f"   Résultat: {status['result']}")
    
    if status.get('decision_tree_path'):
        print(f"   🌳 Arbre: {status['decision_tree_path']}")
    if status.get('knowledge_graph_path'):
        print(f"   🕸️  KG: {status['knowledge_graph_path']}")
    
    return 0


def cmd_status(args):
    """Affiche le statut d'un document"""
    pipeline = create_pipeline(data_path=args.data_path)
    status = pipeline.get_status(args.doc_id)
    
    if "error" in status:
        print(f"❌ {status['error']}")
        return 1
    
    print("\n" + "="*60)
    print("📊 STATUT DU DOCUMENT")
    print("="*60)
    print(f"   ID: {status['doc_id']}")
    print(f"   Fichier: {status['filename']}")
    print(f"   État: {status['state']}")
    print(f"   Étape actuelle: {status['current_stage']}")
    print(f"   Validation: {status['validation_status']}")
    print(f"   Résultat: {status['result']}")
    print()
    print("   Étapes complétées:")
    for stage in status.get('stages_completed', []):
        print(f"     ✅ {stage}")
    
    return 0


def cmd_list(args):
    """Liste tous les documents"""
    pipeline = create_pipeline(data_path=args.data_path)
    
    state_filter = None
    if args.state:
        state_filter = DocumentState(args.state)
    
    documents = pipeline.list_documents(state=state_filter)
    
    print("\n" + "="*60)
    print("📋 LISTE DES DOCUMENTS")
    print("="*60)
    
    if not documents:
        print("\n   Aucun document trouvé")
        return 0
    
    print(f"\n   Total: {len(documents)} document(s)")
    print()
    
    for doc in documents:
        status_icon = "✅" if doc['state'] == "validated" else "⏳" if doc['state'] == "processing" else "📄"
        print(f"   {status_icon} {doc['doc_id'][:8]}...")
        print(f"      Fichier: {doc['filename']}")
        print(f"      État: {doc['state']} | Étape: {doc['current_stage']}")
        print()
    
    return 0


def cmd_resume(args):
    """Reprend le traitement d'un document"""
    pipeline = create_pipeline(
        gemini_api_key=args.api_key or "",
        data_path=args.data_path,
        skip_validation=args.skip_validation,
    )
    
    print(f"\n🔄 Reprise du document: {args.doc_id}")
    
    try:
        document = pipeline.resume(args.doc_id)
        status = pipeline.get_status(document.doc_id)
        
        print(f"\n✅ Traitement terminé")
        print(f"   État final: {status['state']}")
        print(f"   Résultat: {status['result']}")
        
    except ValueError as e:
        print(f"❌ {e}")
        return 1
    
    return 0


def cmd_validate(args):
    """Validation interactive d'un document"""
    pipeline = create_pipeline(data_path=args.data_path)
    
    document = pipeline.load_document(args.doc_id)
    if not document:
        print(f"❌ Document non trouvé: {args.doc_id}")
        return 1
    
    reviewer = InteractiveReviewer(pipeline.validation_stage)
    document = reviewer.run_review(document, args.reviewer or "admin")
    
    # Sauvegarder
    pipeline._save_document(document)
    
    print(f"\n✅ Validation terminée: {document.validation_status.value}")
    
    return 0


def cmd_demo(args):
    """Démonstration du pipeline"""
    print("\n" + "="*60)
    print("🎬 DÉMONSTRATION DU PIPELINE")
    print("="*60)
    
    # Chercher un fichier de test
    corpus_path = Path("Corpus_Offres-Produits_AGRICA")
    test_files = list(corpus_path.glob("**/*.txt"))
    
    if not test_files:
        print("❌ Aucun fichier de test trouvé dans le corpus")
        return 1
    
    test_file = test_files[0]
    print(f"\n📄 Fichier de test: {test_file.name}")
    
    # Créer le pipeline
    pipeline = create_pipeline(
        gemini_api_key=args.api_key or "",
        data_path="./data_demo",
        skip_validation=True,  # Auto-approuver pour la démo
    )
    
    # Callbacks de progression
    def on_stage(doc, stage):
        print(f"   ✅ {stage.value} terminé")
    
    pipeline.config.on_stage_complete = on_stage
    
    print("\n🚀 Démarrage du pipeline...")
    print("-"*40)
    
    document = pipeline.ingest(str(test_file))
    
    print("-"*40)
    print("\n📊 Résultat final:")
    
    status = pipeline.get_status(document.doc_id)
    print(f"   État: {status['state']}")
    print(f"   Étapes: {len(status['stages_completed'])} complétées")
    
    if document.extraction_result:
        ext = document.extraction_result
        print(f"\n📦 Produit détecté: {ext.product_name}")
        print(f"   Code: {ext.product_code}")
        print(f"   Confiance: {ext.extraction_confidence:.1%}")
        print(f"   Éléments extraits: {len(ext.extracted_info)}")
        print(f"   Manques détectés: {len(ext.missing_info)}")
    
    if status.get('decision_tree_path'):
        print(f"\n🌳 Arbre de décision: {status['decision_tree_path']}")
    
    if status.get('knowledge_graph_path'):
        print(f"🕸️  Knowledge Graph: {status['knowledge_graph_path']}")
    
    print("\n✨ Démonstration terminée!")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Pipeline d'ingestion de contrats d'assurance",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples:
  python -m pipeline.cli ingest document.pdf
  python -m pipeline.cli status abc123
  python -m pipeline.cli list --state validated
  python -m pipeline.cli demo --api-key YOUR_KEY
        """,
    )
    
    parser.add_argument(
        "--data-path", "-d",
        default="./data",
        help="Chemin de stockage (défaut: ./data)"
    )
    parser.add_argument(
        "--api-key", "-k",
        help="Clé API Gemini pour l'analyse IA"
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Commandes disponibles")
    
    # Commande: ingest
    p_ingest = subparsers.add_parser("ingest", help="Ingérer un nouveau document")
    p_ingest.add_argument("file", help="Fichier à ingérer")
    p_ingest.add_argument("--skip-validation", "-s", action="store_true",
                         help="Passer la validation humaine")
    p_ingest.add_argument("--step-by-step", action="store_true",
                         help="Mode pas à pas")
    
    # Commande: status
    p_status = subparsers.add_parser("status", help="Statut d'un document")
    p_status.add_argument("doc_id", help="ID du document")
    
    # Commande: list
    p_list = subparsers.add_parser("list", help="Lister les documents")
    p_list.add_argument("--state", choices=["draft", "processing", "review_required", "validated", "published", "archived"],
                       help="Filtrer par état")
    
    # Commande: resume
    p_resume = subparsers.add_parser("resume", help="Reprendre un traitement")
    p_resume.add_argument("doc_id", help="ID du document")
    p_resume.add_argument("--skip-validation", "-s", action="store_true")
    
    # Commande: validate
    p_validate = subparsers.add_parser("validate", help="Validation interactive")
    p_validate.add_argument("doc_id", help="ID du document")
    p_validate.add_argument("--reviewer", "-r", help="Nom du reviewer")
    
    # Commande: demo
    p_demo = subparsers.add_parser("demo", help="Démonstration")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 0
    
    commands = {
        "ingest": cmd_ingest,
        "status": cmd_status,
        "list": cmd_list,
        "resume": cmd_resume,
        "validate": cmd_validate,
        "demo": cmd_demo,
    }
    
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
