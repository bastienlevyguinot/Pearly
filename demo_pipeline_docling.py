#!/usr/bin/env python3
"""
Démo: Pipeline Complet avec Extraction Docling + Analyse Gemini

Ce script démontre le pipeline d'ingestion amélioré:
1. Extraction PDF avec Docling (OCR, tableaux, structure)
2. Analyse IA avec Gemini 2.0 Flash
3. Génération d'arbres de décision
4. Création de Knowledge Graph

Docling apporte:
- Extraction structurée de haute qualité
- OCR intégré (RapidOCR, macOS Vision)
- Détection automatique des tableaux
- Export Markdown optimisé pour l'IA
"""

import os
import sys
import json
import time
from pathlib import Path
from datetime import datetime

# Configuration API
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Ajouter le répertoire courant au path
sys.path.insert(0, str(Path(__file__).parent))


def print_header(title: str):
    """Affiche un en-tête formaté"""
    print("\n" + "=" * 70)
    print(f"🚀 {title}")
    print("=" * 70)


def print_section(title: str):
    """Affiche une section"""
    print(f"\n{'─' * 50}")
    print(f"📌 {title}")
    print('─' * 50)


def find_all_documents(corpus_path: Path) -> list[tuple[Path, str]]:
    """
    Trouve tous les documents (PDF et TXT) dans le corpus.
    
    Returns:
        Liste de tuples (path, type)
    """
    documents = []
    
    # PDFs
    for pdf in corpus_path.rglob("*.pdf"):
        documents.append((pdf, "PDF"))
    for pdf in corpus_path.rglob("*.PDF"):
        documents.append((pdf, "PDF"))
    
    # TXTs
    for txt in corpus_path.rglob("*.txt"):
        documents.append((txt, "TXT"))
    
    return sorted(set(documents), key=lambda x: x[0].name)


def run_full_pipeline_demo():
    """Exécute la démo complète du pipeline"""
    
    print_header("PIPELINE AGRICA - EXTRACTION DOCLING + GEMINI IA")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Vérifier les dépendances
    print_section("Vérification des dépendances")
    
    # Docling
    try:
        from docling.document_converter import DocumentConverter
        print("✅ Docling installé et fonctionnel")
        DOCLING_OK = True
    except ImportError as e:
        print(f"⚠️ Docling non disponible: {e}")
        DOCLING_OK = False
    
    # Gemini
    try:
        import google.generativeai as genai
        genai.configure(api_key=os.environ.get("GEMINI_API_KEY", ""))
        print("✅ Gemini API configurée")
        GEMINI_OK = True
    except Exception as e:
        print(f"⚠️ Gemini non disponible: {e}")
        GEMINI_OK = False
    
    # Pipeline stages
    try:
        from pipeline.stages import DOCLING_AVAILABLE
        from pipeline.orchestrator import PipelineOrchestrator, PipelineConfig
        print(f"✅ Pipeline importé (Docling={DOCLING_AVAILABLE})")
        PIPELINE_OK = True
    except ImportError as e:
        print(f"❌ Pipeline non disponible: {e}")
        PIPELINE_OK = False
        return
    
    # Trouver les documents
    print_section("Scan du corpus AGRICA")
    
    corpus_path = Path("Corpus_Offres-Produits_AGRICA")
    if not corpus_path.exists():
        print(f"❌ Corpus non trouvé: {corpus_path}")
        return
    
    documents = find_all_documents(corpus_path)
    
    pdfs = [d for d in documents if d[1] == "PDF"]
    txts = [d for d in documents if d[1] == "TXT"]
    
    print(f"📂 Corpus: {corpus_path}")
    print(f"   • {len(pdfs)} fichiers PDF")
    print(f"   • {len(txts)} fichiers TXT")
    print(f"   • Total: {len(documents)} documents")
    
    # Configurer le pipeline
    print_section("Configuration du pipeline")
    
    config = PipelineConfig(
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        skip_human_validation=True,
        auto_process=True,
        save_intermediate=True,
    )
    
    orchestrator = PipelineOrchestrator(config)
    print(f"✅ Orchestrateur initialisé")
    print(f"   • Extraction: {'Docling' if DOCLING_AVAILABLE else 'pypdf/tesseract'}")
    print(f"   • Analyse: {'Gemini' if config.gemini_api_key else 'Mock'}")
    
    # Traiter quelques documents en démo
    print_section("Traitement des documents")
    
    # Sélectionner un échantillon représentatif
    sample_docs = []
    
    # 2 PDFs de chaque catégorie si disponible
    categories = set()
    for doc, doc_type in documents:
        cat = doc.parent.name
        if cat not in categories and doc_type == "PDF":
            sample_docs.append((doc, doc_type))
            categories.add(cat)
        if len(sample_docs) >= 4:
            break
    
    # Ajouter 2 TXTs
    for doc, doc_type in documents:
        if doc_type == "TXT" and len(sample_docs) < 6:
            sample_docs.append((doc, doc_type))
            if len(sample_docs) >= 6:
                break
    
    print(f"\n📋 Échantillon sélectionné ({len(sample_docs)} documents):")
    for doc, doc_type in sample_docs:
        print(f"   • [{doc_type}] {doc.name}")
    
    results = []
    
    for i, (doc_path, doc_type) in enumerate(sample_docs, 1):
        print(f"\n{'─' * 60}")
        print(f"[{i}/{len(sample_docs)}] {doc_path.name}")
        print(f"    Type: {doc_type} | Dossier: {doc_path.parent.name}")
        print('─' * 60)
        
        start_time = time.time()
        
        try:
            # Exécuter le pipeline
            document = orchestrator.ingest(str(doc_path))
            
            processing_time = time.time() - start_time
            
            # Collecter les résultats
            result = {
                "file_name": doc_path.name,
                "file_path": str(doc_path),
                "doc_type": doc_type,
                "category": doc_path.parent.name,
                "status": "success" if document.state.value != "failed" else "failed",
                "processing_time_sec": round(processing_time, 2),
                "text_length": len(document.raw_text or ""),
                "current_stage": document.current_stage.value,
            }
            
            # Ajouter les données structurées si disponibles
            if document.structured_data:
                result["structured_data"] = document.structured_data
                
                # Résumé
                print(f"\n    📊 Résultats extraction:")
                print(f"       • Texte: {result['text_length']} caractères")
                print(f"       • Stage: {result['current_stage']}")
                
                if isinstance(document.structured_data, dict):
                    if "product_name" in document.structured_data:
                        print(f"       • Produit: {document.structured_data['product_name']}")
                    if "document_type" in document.structured_data:
                        print(f"       • Type doc: {document.structured_data['document_type']}")
                    if "guarantees" in document.structured_data:
                        g_count = len(document.structured_data["guarantees"])
                        print(f"       • Garanties: {g_count}")
                    if "exclusions" in document.structured_data:
                        e_count = len(document.structured_data["exclusions"])
                        print(f"       • Exclusions: {e_count}")
            
            print(f"\n    ⏱️ Temps: {processing_time:.1f}s")
            print(f"    ✅ Succès")
            
            results.append(result)
            
        except Exception as e:
            print(f"\n    ❌ Erreur: {e}")
            results.append({
                "file_name": doc_path.name,
                "file_path": str(doc_path),
                "doc_type": doc_type,
                "status": "failed",
                "error": str(e),
            })
        
        # Rate limiting
        time.sleep(1)
    
    # Résumé final
    print_header("RÉSUMÉ DE L'EXÉCUTION")
    
    success = sum(1 for r in results if r.get("status") == "success")
    failed = sum(1 for r in results if r.get("status") == "failed")
    
    print(f"\n📈 Statistiques:")
    print(f"   • Documents traités: {len(results)}")
    print(f"   • Succès: {success}")
    print(f"   • Échecs: {failed}")
    
    if success > 0:
        avg_time = sum(r.get("processing_time_sec", 0) for r in results if r.get("status") == "success") / success
        avg_length = sum(r.get("text_length", 0) for r in results if r.get("status") == "success") / success
        print(f"   • Temps moyen: {avg_time:.1f}s")
        print(f"   • Texte moyen: {int(avg_length)} caractères")
    
    # Sauvegarder les résultats
    output_file = Path("pipeline_docling_results.json")
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    print(f"\n💾 Résultats sauvegardés: {output_file}")
    
    # Afficher quelques extractions intéressantes
    print_section("Exemples de données structurées extraites")
    
    for result in results[:3]:
        if result.get("status") == "success" and result.get("structured_data"):
            data = result["structured_data"]
            print(f"\n📄 {result['file_name']}")
            
            if isinstance(data, dict):
                if data.get("product_name"):
                    print(f"   Produit: {data['product_name']}")
                if data.get("document_type"):
                    print(f"   Type: {data['document_type']}")
                if data.get("guarantees"):
                    print(f"   Garanties ({len(data['guarantees'])}):")
                    for g in data["guarantees"][:3]:
                        if isinstance(g, dict):
                            print(f"      • {g.get('name', 'N/A')}")
                if data.get("key_points"):
                    print(f"   Points clés:")
                    for p in data["key_points"][:3]:
                        print(f"      • {p}")


def main():
    """Point d'entrée principal"""
    try:
        run_full_pipeline_demo()
    except KeyboardInterrupt:
        print("\n\n⚠️ Interruption utilisateur")
    except Exception as e:
        print(f"\n❌ Erreur fatale: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
