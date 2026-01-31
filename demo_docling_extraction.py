#!/usr/bin/env python3
"""
Démo: Extraction améliorée avec Docling + Analyse IA Gemini

Ce script démontre l'utilisation de Docling pour une extraction de haute qualité
des documents PDF du corpus AGRICA, suivi d'une analyse par Gemini.

Docling offre:
- OCR de qualité professionnelle (RapidOCR, macOS Vision)
- Extraction structurée avec préservation des tableaux
- Export Markdown pour une meilleure compréhension par l'IA
"""

import os
import sys
import json
import time
from pathlib import Path
from datetime import datetime

# Configuration API
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Import Docling
try:
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    DOCLING_AVAILABLE = True
    print("✅ Docling disponible pour extraction avancée")
except ImportError as e:
    print(f"⚠️ Docling non disponible: {e}")
    DOCLING_AVAILABLE = False

# Import Gemini
try:
    import google.generativeai as genai
    genai.configure(api_key=os.environ["GEMINI_API_KEY"])
    GEMINI_AVAILABLE = True
    print("✅ Gemini API configurée")
except ImportError:
    GEMINI_AVAILABLE = False
    print("⚠️ Gemini non disponible")


def find_pdf_files(corpus_path: Path) -> list[Path]:
    """Trouve tous les fichiers PDF dans le corpus"""
    pdfs = list(corpus_path.rglob("*.pdf"))
    pdfs.extend(corpus_path.rglob("*.PDF"))
    return sorted(pdfs)


def extract_with_docling(pdf_path: Path, use_ocr: bool = True) -> dict:
    """
    Extrait le contenu d'un PDF avec Docling.
    
    Args:
        pdf_path: Chemin vers le PDF
        use_ocr: Activer OCR si nécessaire
        
    Returns:
        Dict avec le texte extrait et les métadonnées
    """
    if not DOCLING_AVAILABLE:
        raise ImportError("Docling n'est pas installé")
    
    start_time = time.time()
    
    # Configuration du pipeline Docling
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = use_ocr
    pipeline_options.do_table_structure = True
    pipeline_options.images_scale = 1.5
    
    # Créer le convertisseur
    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    
    print(f"\n📄 Conversion: {pdf_path.name}")
    
    # Convertir le document
    result = converter.convert(str(pdf_path))
    doc = result.document
    
    # Exporter en Markdown (meilleur pour l'IA)
    markdown_text = doc.export_to_markdown()
    
    # Collecter les métadonnées
    metadata = {
        "file_name": pdf_path.name,
        "file_path": str(pdf_path),
        "extraction_method": "docling",
        "text_length": len(markdown_text),
        "processing_time_sec": round(time.time() - start_time, 2),
        "tables_count": len(doc.tables) if hasattr(doc, 'tables') else 0,
        "pictures_count": len(doc.pictures) if hasattr(doc, 'pictures') else 0,
        "pages_count": len(doc.pages) if hasattr(doc, 'pages') else 1,
    }
    
    # Extraire les titres/sections
    sections = []
    if hasattr(doc, 'iterate_items'):
        for item, level in doc.iterate_items():
            if hasattr(item, 'label') and 'heading' in str(item.label).lower():
                if hasattr(item, 'text') and item.text:
                    sections.append({
                        "level": level,
                        "text": item.text[:100]
                    })
    
    metadata["sections_detected"] = len(sections)
    
    print(f"   ✓ {metadata['text_length']} caractères extraits")
    print(f"   ✓ {metadata['pages_count']} pages, {metadata['tables_count']} tableaux")
    print(f"   ✓ Temps: {metadata['processing_time_sec']}s")
    
    return {
        "text": markdown_text,
        "metadata": metadata,
        "sections": sections[:20]
    }


def analyze_with_gemini(extracted_text: str, file_name: str) -> dict:
    """
    Analyse le texte extrait avec Gemini.
    
    Args:
        extracted_text: Texte extrait par Docling
        file_name: Nom du fichier source
        
    Returns:
        Dict avec l'analyse structurée
    """
    if not GEMINI_AVAILABLE:
        raise ImportError("Gemini n'est pas disponible")
    
    model = genai.GenerativeModel("gemini-2.0-flash")
    
    # Tronquer si nécessaire (limite API)
    max_chars = 50000
    text_for_analysis = extracted_text[:max_chars]
    if len(extracted_text) > max_chars:
        text_for_analysis += f"\n\n[...texte tronqué, {len(extracted_text) - max_chars} caractères restants...]"
    
    prompt = f"""Tu es un expert en assurance et protection sociale. Analyse ce document issu du corpus AGRICA.

**Document**: {file_name}

**Contenu extrait (format Markdown)**:
---
{text_for_analysis}
---

**Instructions**: 
Fournis une analyse JSON structurée avec:
1. "type_document": le type (Barème, Conditions Générales, Notice Info, Tableau Garanties, etc.)
2. "produit": nom du produit/régime identifié
3. "date_effet": date d'effet si mentionnée
4. "garanties": liste des garanties avec {{"nom", "description", "taux_ou_montant"}}
5. "exclusions": liste des exclusions ou limitations
6. "cotisations": structure tarifaire si présente
7. "points_cles": 3-5 points essentiels à retenir
8. "qualite_extraction": évaluation de la qualité du texte extrait (1-10)
9. "resume": résumé en 2-3 phrases

Réponds UNIQUEMENT avec du JSON valide."""

    try:
        response = model.generate_content(prompt)
        text = response.text.strip()
        
        # Nettoyer la réponse
        if text.startswith("```json"):
            text = text[7:]
        if text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        
        return json.loads(text.strip())
    except json.JSONDecodeError:
        return {
            "error": "Réponse non-JSON",
            "raw_response": response.text[:500] if response else "No response"
        }
    except Exception as e:
        return {"error": str(e)}


def process_pdf(pdf_path: Path) -> dict:
    """Processus complet: Docling extraction + Gemini analysis"""
    result = {
        "file_name": pdf_path.name,
        "file_path": str(pdf_path),
        "timestamp": datetime.now().isoformat(),
        "status": "pending"
    }
    
    try:
        # Étape 1: Extraction Docling
        extraction = extract_with_docling(pdf_path)
        result["extraction"] = extraction["metadata"]
        result["sections"] = extraction["sections"]
        
        # Étape 2: Analyse Gemini
        if GEMINI_AVAILABLE and len(extraction["text"]) > 100:
            print(f"   🤖 Analyse IA en cours...")
            analysis = analyze_with_gemini(extraction["text"], pdf_path.name)
            result["analysis"] = analysis
            result["status"] = "success"
        else:
            result["analysis"] = {"error": "Texte insuffisant ou Gemini non disponible"}
            result["status"] = "partial"
        
    except Exception as e:
        result["error"] = str(e)
        result["status"] = "failed"
        print(f"   ❌ Erreur: {e}")
    
    return result


def main():
    print("=" * 70)
    print("🔬 EXTRACTION AVANCÉE DOCLING + ANALYSE IA GEMINI")
    print("=" * 70)
    print(f"Heure: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Trouver les PDFs
    corpus_path = Path("Corpus_Offres-Produits_AGRICA")
    
    # Chercher les PDFs dans le dossier parent (raw) ou scripts/raw
    pdf_dirs = [
        Path("scripts/raw"),
        corpus_path,
        Path.cwd()
    ]
    
    pdfs = []
    for pdf_dir in pdf_dirs:
        if pdf_dir.exists():
            found = find_pdf_files(pdf_dir)
            if found:
                pdfs.extend(found)
                print(f"📂 Trouvé {len(found)} PDFs dans: {pdf_dir}")
    
    # Dédupliquer
    pdfs = list(set(pdfs))
    
    if not pdfs:
        print("⚠️ Aucun PDF trouvé dans le corpus.")
        print("\nExemple d'utilisation avec un PDF existant:")
        
        # Demo avec un fichier TXT converti
        txt_files = list(corpus_path.rglob("*.txt"))
        if txt_files:
            print(f"\n📄 Démonstration avec fichier texte: {txt_files[0].name}")
            
            with open(txt_files[0], 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
            
            print(f"   Longueur: {len(text)} caractères")
            
            if GEMINI_AVAILABLE:
                print("   🤖 Analyse Gemini...")
                analysis = analyze_with_gemini(text, txt_files[0].name)
                print("\n📊 Résultat analyse:")
                print(json.dumps(analysis, indent=2, ensure_ascii=False)[:2000])
        
        return
    
    print(f"\n📚 Total: {len(pdfs)} fichiers PDF à traiter")
    print("-" * 70)
    
    results = []
    
    for i, pdf in enumerate(pdfs[:5], 1):  # Limiter à 5 pour la démo
        print(f"\n[{i}/{min(len(pdfs), 5)}] Traitement: {pdf.name}")
        
        result = process_pdf(pdf)
        results.append(result)
        
        # Afficher un résumé
        if result["status"] == "success" and "analysis" in result:
            analysis = result["analysis"]
            print(f"   📋 Type: {analysis.get('type_document', 'N/A')}")
            print(f"   📦 Produit: {analysis.get('produit', 'N/A')}")
            if analysis.get('garanties'):
                print(f"   🛡️ Garanties: {len(analysis['garanties'])}")
            if analysis.get('resume'):
                print(f"   📝 Résumé: {analysis['resume'][:100]}...")
        
        time.sleep(1)  # Rate limiting Gemini
    
    # Sauvegarder les résultats
    output_file = Path("docling_extraction_results.json")
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    
    print("\n" + "=" * 70)
    print("📊 RÉSUMÉ")
    print("=" * 70)
    
    success = sum(1 for r in results if r["status"] == "success")
    partial = sum(1 for r in results if r["status"] == "partial")
    failed = sum(1 for r in results if r["status"] == "failed")
    
    print(f"✅ Succès:  {success}")
    print(f"⚠️ Partiels: {partial}")
    print(f"❌ Échecs:  {failed}")
    print(f"\n💾 Résultats sauvegardés: {output_file}")


if __name__ == "__main__":
    main()
