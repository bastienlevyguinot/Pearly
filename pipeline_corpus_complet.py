#!/usr/bin/env python3
"""
Pipeline Complet - Analyse du Corpus AGRICA avec Docling + Gemini

Ce script analyse l'intégralité du corpus AGRICA:
- 21 fichiers PDF (extraction Docling avec OCR et tableaux)
- 21 fichiers TXT (extraction native)
- Analyse IA Gemini pour structuration des données
- Rapport consolidé des produits et garanties

Auteur: Assistant IA
Date: Janvier 2026
"""

import os
import sys
import json
import time
import hashlib
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, field, asdict
from typing import Optional, Any
from concurrent.futures import ThreadPoolExecutor
import logging

# Configuration
os.environ["GEMINI_API_KEY"] = "REDACTED_API_KEY"

# Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)


# ============================================================================
# CONFIGURATION
# ============================================================================

@dataclass
class CorpusConfig:
    """Configuration du pipeline"""
    corpus_path: str = "Corpus_Offres-Produits_AGRICA"
    output_path: str = "output_corpus_analysis"
    use_docling: bool = True
    use_gemini: bool = True
    gemini_model: str = "gemini-2.0-flash"
    max_text_for_ai: int = 50000  # Limite caractères pour Gemini
    rate_limit_delay: float = 1.5  # Délai entre appels API
    skip_existing: bool = False  # Reprendre où on s'est arrêté


@dataclass
class DocumentResult:
    """Résultat d'analyse d'un document"""
    file_name: str
    file_path: str
    file_type: str  # PDF ou TXT
    category: str   # CCN52, CCPMA santé ODA, Régime d'adhésion
    file_hash: str = ""
    
    # Extraction
    extraction_method: str = ""
    extraction_time_sec: float = 0
    text_length: int = 0
    pages_count: int = 0
    tables_count: int = 0
    
    # Analyse IA
    analysis_time_sec: float = 0
    document_type: str = ""
    product_name: str = ""
    effective_date: str = ""
    guarantees: list = field(default_factory=list)
    exclusions: list = field(default_factory=list)
    cotisations: Any = None
    key_points: list = field(default_factory=list)
    quality_score: int = 0
    summary: str = ""
    
    # Status
    status: str = "pending"  # pending, success, partial, failed
    error: str = ""
    timestamp: str = ""


# ============================================================================
# EXTRACTORS
# ============================================================================

class DoclingExtractor:
    """Extracteur utilisant Docling"""
    
    def __init__(self):
        self._available = False
        self._converter = None
        self._init_docling()
    
    def _init_docling(self):
        try:
            from docling.document_converter import DocumentConverter, PdfFormatOption
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions
            
            pipeline_options = PdfPipelineOptions()
            pipeline_options.do_ocr = True
            pipeline_options.do_table_structure = True
            pipeline_options.images_scale = 1.5
            
            self._converter = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
                }
            )
            self._available = True
            logger.info("✅ Docling initialisé (OCR + Tables)")
        except ImportError as e:
            logger.warning(f"⚠️ Docling non disponible: {e}")
    
    @property
    def available(self) -> bool:
        return self._available
    
    def extract_pdf(self, file_path: Path) -> tuple[str, dict]:
        """Extrait le contenu d'un PDF avec Docling"""
        if not self._available:
            raise RuntimeError("Docling non disponible")
        
        start = time.time()
        result = self._converter.convert(str(file_path))
        doc = result.document
        
        text = doc.export_to_markdown()
        
        metadata = {
            "extraction_method": "docling",
            "pages_count": len(doc.pages) if hasattr(doc, 'pages') else 1,
            "tables_count": len(doc.tables) if hasattr(doc, 'tables') else 0,
            "pictures_count": len(doc.pictures) if hasattr(doc, 'pictures') else 0,
            "extraction_time_sec": round(time.time() - start, 2)
        }
        
        return text, metadata


class LegacyExtractor:
    """Extracteur de fallback avec pypdf"""
    
    def __init__(self):
        self._available = False
        try:
            import pypdf
            self._available = True
        except ImportError:
            pass
    
    @property
    def available(self) -> bool:
        return self._available
    
    def extract_pdf(self, file_path: Path) -> tuple[str, dict]:
        """Extrait avec pypdf"""
        from pypdf import PdfReader
        
        start = time.time()
        reader = PdfReader(str(file_path))
        
        pages_text = []
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            if text.strip():
                pages_text.append(f"## Page {i+1}\n\n{text}")
        
        metadata = {
            "extraction_method": "pypdf",
            "pages_count": len(reader.pages),
            "tables_count": 0,
            "extraction_time_sec": round(time.time() - start, 2)
        }
        
        return "\n\n".join(pages_text), metadata


def extract_txt(file_path: Path) -> tuple[str, dict]:
    """Extrait le contenu d'un fichier texte"""
    start = time.time()
    
    encodings = ["utf-8", "latin-1", "cp1252", "iso-8859-1"]
    text = ""
    
    for enc in encodings:
        try:
            with open(file_path, "r", encoding=enc) as f:
                text = f.read()
            break
        except UnicodeDecodeError:
            continue
    
    metadata = {
        "extraction_method": "native",
        "pages_count": 1,
        "tables_count": 0,
        "extraction_time_sec": round(time.time() - start, 4)
    }
    
    return text, metadata


# ============================================================================
# GEMINI ANALYZER
# ============================================================================

class GeminiAnalyzer:
    """Analyseur IA avec Gemini"""
    
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash"):
        self._available = False
        self._model = None
        self._init_gemini(api_key, model)
    
    def _init_gemini(self, api_key: str, model: str):
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            self._model = genai.GenerativeModel(model)
            self._available = True
            logger.info(f"✅ Gemini initialisé ({model})")
        except Exception as e:
            logger.warning(f"⚠️ Gemini non disponible: {e}")
    
    @property
    def available(self) -> bool:
        return self._available
    
    def analyze(self, text: str, file_name: str, max_chars: int = 50000) -> dict:
        """Analyse le texte avec Gemini"""
        if not self._available:
            return {"error": "Gemini non disponible"}
        
        # Tronquer si nécessaire
        if len(text) > max_chars:
            text = text[:max_chars] + f"\n\n[...{len(text) - max_chars} caractères tronqués...]"
        
        prompt = f"""Tu es un expert en assurance et protection sociale française. Analyse ce document du corpus AGRICA.

**Document**: {file_name}

**Contenu**:
---
{text}
---

**Instructions**: Fournis une analyse JSON avec:
1. "type_document": type précis (Barème cotisations, Conditions Générales, Notice Information, Tableau Garanties, Règlement, etc.)
2. "produit": nom exact du produit/régime
3. "date_effet": date d'effet si mentionnée
4. "garanties": liste de {{"nom": str, "description": str, "taux_ou_montant": str}}
5. "exclusions": liste des exclusions ou limitations
6. "cotisations": structure tarifaire si présente (peut être null)
7. "points_cles": 3-5 points essentiels
8. "qualite_extraction": score 1-10 de la qualité du texte
9. "resume": résumé en 2-3 phrases

Réponds UNIQUEMENT avec du JSON valide, sans markdown."""

        try:
            start = time.time()
            response = self._model.generate_content(prompt)
            
            text_response = response.text.strip()
            
            # Nettoyer la réponse
            if text_response.startswith("```json"):
                text_response = text_response[7:]
            if text_response.startswith("```"):
                text_response = text_response[3:]
            if text_response.endswith("```"):
                text_response = text_response[:-3]
            
            result = json.loads(text_response.strip())
            result["_analysis_time_sec"] = round(time.time() - start, 2)
            return result
            
        except json.JSONDecodeError as e:
            return {"error": f"JSON invalide: {e}", "raw": text_response[:500]}
        except Exception as e:
            return {"error": str(e)}


# ============================================================================
# MAIN PIPELINE
# ============================================================================

class CorpusPipeline:
    """Pipeline principal d'analyse du corpus"""
    
    def __init__(self, config: CorpusConfig):
        self.config = config
        self.docling = DoclingExtractor() if config.use_docling else None
        self.legacy = LegacyExtractor()
        self.gemini = GeminiAnalyzer(
            os.environ.get("GEMINI_API_KEY", ""),
            config.gemini_model
        ) if config.use_gemini else None
        
        self.results: list[DocumentResult] = []
        
        # Créer le dossier output
        Path(config.output_path).mkdir(parents=True, exist_ok=True)
    
    def find_documents(self) -> list[tuple[Path, str, str]]:
        """Trouve tous les documents du corpus"""
        corpus = Path(self.config.corpus_path)
        documents = []
        
        for file_path in corpus.rglob("*"):
            if file_path.is_file():
                ext = file_path.suffix.lower()
                if ext == ".pdf":
                    documents.append((file_path, "PDF", file_path.parent.name))
                elif ext == ".txt":
                    documents.append((file_path, "TXT", file_path.parent.name))
        
        return sorted(documents, key=lambda x: (x[2], x[1], x[0].name))
    
    def compute_hash(self, file_path: Path) -> str:
        """Calcule le hash MD5 du fichier"""
        md5 = hashlib.md5()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                md5.update(chunk)
        return md5.hexdigest()[:12]
    
    def process_document(self, file_path: Path, file_type: str, category: str) -> DocumentResult:
        """Traite un document complet"""
        result = DocumentResult(
            file_name=file_path.name,
            file_path=str(file_path),
            file_type=file_type,
            category=category,
            timestamp=datetime.now().isoformat()
        )
        
        try:
            # Hash du fichier
            result.file_hash = self.compute_hash(file_path)
            
            # Extraction
            if file_type == "PDF":
                if self.docling and self.docling.available:
                    text, meta = self.docling.extract_pdf(file_path)
                elif self.legacy.available:
                    text, meta = self.legacy.extract_pdf(file_path)
                else:
                    raise RuntimeError("Aucun extracteur PDF disponible")
            else:  # TXT
                text, meta = extract_txt(file_path)
            
            result.extraction_method = meta["extraction_method"]
            result.extraction_time_sec = meta["extraction_time_sec"]
            result.text_length = len(text)
            result.pages_count = meta["pages_count"]
            result.tables_count = meta.get("tables_count", 0)
            
            # Analyse IA
            if self.gemini and self.gemini.available and len(text) > 100:
                analysis = self.gemini.analyze(text, file_path.name, self.config.max_text_for_ai)
                
                if "error" not in analysis:
                    result.document_type = analysis.get("type_document", "")
                    result.product_name = analysis.get("produit", "")
                    result.effective_date = analysis.get("date_effet", "")
                    result.guarantees = analysis.get("garanties", [])
                    result.exclusions = analysis.get("exclusions", [])
                    result.cotisations = analysis.get("cotisations")
                    result.key_points = analysis.get("points_cles", [])
                    result.quality_score = analysis.get("qualite_extraction", 0)
                    result.summary = analysis.get("resume", "")
                    result.analysis_time_sec = analysis.get("_analysis_time_sec", 0)
                    result.status = "success"
                else:
                    result.error = analysis.get("error", "")
                    result.status = "partial"
            else:
                result.status = "partial" if len(text) > 100 else "failed"
                result.error = "Texte trop court" if len(text) <= 100 else "Gemini non disponible"
            
        except Exception as e:
            result.status = "failed"
            result.error = str(e)
            logger.error(f"❌ Erreur {file_path.name}: {e}")
        
        return result
    
    def run(self) -> list[DocumentResult]:
        """Exécute le pipeline sur tout le corpus"""
        print("=" * 80)
        print("🚀 PIPELINE CORPUS AGRICA - DOCLING + GEMINI")
        print("=" * 80)
        print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print()
        
        # Trouver les documents
        documents = self.find_documents()
        
        # Stats par catégorie
        categories = {}
        for _, ft, cat in documents:
            key = f"{cat}/{ft}"
            categories[key] = categories.get(key, 0) + 1
        
        print("📂 Corpus AGRICA:")
        print(f"   Total: {len(documents)} documents")
        for key, count in sorted(categories.items()):
            print(f"   • {key}: {count}")
        print()
        
        print("🔧 Configuration:")
        print(f"   • Extraction: {'Docling' if self.docling and self.docling.available else 'pypdf'}")
        print(f"   • Analyse: {'Gemini ' + self.config.gemini_model if self.gemini and self.gemini.available else 'Désactivée'}")
        print()
        
        print("-" * 80)
        
        # Traiter chaque document
        total = len(documents)
        for i, (file_path, file_type, category) in enumerate(documents, 1):
            print(f"\n[{i:02d}/{total}] {file_type} | {category}")
            print(f"       {file_path.name}")
            
            start = time.time()
            result = self.process_document(file_path, file_type, category)
            total_time = time.time() - start
            
            self.results.append(result)
            
            # Afficher le résultat
            status_icon = {"success": "✅", "partial": "⚠️", "failed": "❌"}.get(result.status, "❓")
            print(f"       {status_icon} {result.status.upper()} | {result.text_length:,} chars | {total_time:.1f}s")
            
            if result.status == "success":
                print(f"       📋 Type: {result.document_type}")
                print(f"       📦 Produit: {result.product_name[:60]}...")
                if result.guarantees:
                    print(f"       🛡️ Garanties: {len(result.guarantees)}")
            elif result.error:
                print(f"       ⚠️ {result.error[:60]}")
            
            # Rate limiting
            if self.gemini and result.status in ["success", "partial"]:
                time.sleep(self.config.rate_limit_delay)
        
        # Sauvegarder les résultats
        self._save_results()
        
        # Afficher le résumé
        self._print_summary()
        
        return self.results
    
    def _save_results(self):
        """Sauvegarde les résultats"""
        output_dir = Path(self.config.output_path)
        
        # Résultats complets en JSON
        results_file = output_dir / "corpus_analysis_results.json"
        with open(results_file, "w", encoding="utf-8") as f:
            json.dump(
                [asdict(r) for r in self.results],
                f, indent=2, ensure_ascii=False, default=str
            )
        
        # Rapport consolidé
        report = self._generate_report()
        report_file = output_dir / "corpus_analysis_report.json"
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        
        # Rapport texte lisible
        txt_report = output_dir / "corpus_analysis_report.txt"
        with open(txt_report, "w", encoding="utf-8") as f:
            f.write(self._generate_text_report())
        
        logger.info(f"💾 Résultats sauvegardés dans: {output_dir}")
    
    def _generate_report(self) -> dict:
        """Génère un rapport consolidé"""
        products = {}
        guarantees_all = []
        doc_types = {}
        
        for r in self.results:
            if r.status == "success":
                # Produits
                if r.product_name:
                    if r.product_name not in products:
                        products[r.product_name] = {
                            "name": r.product_name,
                            "documents": [],
                            "guarantees_count": 0
                        }
                    products[r.product_name]["documents"].append(r.file_name)
                    products[r.product_name]["guarantees_count"] += len(r.guarantees)
                
                # Types de documents
                if r.document_type:
                    doc_types[r.document_type] = doc_types.get(r.document_type, 0) + 1
                
                # Garanties
                for g in r.guarantees:
                    if isinstance(g, dict):
                        guarantees_all.append({
                            "name": g.get("nom", ""),
                            "product": r.product_name,
                            "document": r.file_name
                        })
        
        return {
            "generated_at": datetime.now().isoformat(),
            "total_documents": len(self.results),
            "success_count": sum(1 for r in self.results if r.status == "success"),
            "partial_count": sum(1 for r in self.results if r.status == "partial"),
            "failed_count": sum(1 for r in self.results if r.status == "failed"),
            "products": list(products.values()),
            "document_types": doc_types,
            "total_guarantees": len(guarantees_all),
            "categories": list(set(r.category for r in self.results))
        }
    
    def _generate_text_report(self) -> str:
        """Génère un rapport texte lisible"""
        lines = [
            "=" * 80,
            "RAPPORT D'ANALYSE DU CORPUS AGRICA",
            "=" * 80,
            f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "",
            "STATISTIQUES GLOBALES",
            "-" * 40,
        ]
        
        success = sum(1 for r in self.results if r.status == "success")
        partial = sum(1 for r in self.results if r.status == "partial")
        failed = sum(1 for r in self.results if r.status == "failed")
        
        lines.extend([
            f"Documents analysés: {len(self.results)}",
            f"  • Succès:   {success}",
            f"  • Partiels: {partial}",
            f"  • Échecs:   {failed}",
            "",
        ])
        
        # Par catégorie
        lines.append("PAR CATÉGORIE")
        lines.append("-" * 40)
        for cat in sorted(set(r.category for r in self.results)):
            cat_results = [r for r in self.results if r.category == cat]
            cat_success = sum(1 for r in cat_results if r.status == "success")
            lines.append(f"  {cat}: {cat_success}/{len(cat_results)} succès")
        lines.append("")
        
        # Produits identifiés
        products = {}
        for r in self.results:
            if r.status == "success" and r.product_name:
                if r.product_name not in products:
                    products[r.product_name] = []
                products[r.product_name].append(r.file_name)
        
        lines.append("PRODUITS IDENTIFIÉS")
        lines.append("-" * 40)
        for prod, docs in sorted(products.items()):
            lines.append(f"\n📦 {prod}")
            for doc in docs[:5]:
                lines.append(f"   • {doc}")
            if len(docs) > 5:
                lines.append(f"   ... et {len(docs) - 5} autres")
        lines.append("")
        
        # Types de documents
        doc_types = {}
        for r in self.results:
            if r.document_type:
                doc_types[r.document_type] = doc_types.get(r.document_type, 0) + 1
        
        lines.append("TYPES DE DOCUMENTS")
        lines.append("-" * 40)
        for dt, count in sorted(doc_types.items(), key=lambda x: -x[1]):
            lines.append(f"  {dt}: {count}")
        
        return "\n".join(lines)
    
    def _print_summary(self):
        """Affiche le résumé final"""
        print("\n" + "=" * 80)
        print("📊 RÉSUMÉ FINAL")
        print("=" * 80)
        
        success = sum(1 for r in self.results if r.status == "success")
        partial = sum(1 for r in self.results if r.status == "partial")
        failed = sum(1 for r in self.results if r.status == "failed")
        
        print(f"\n📈 Statistiques:")
        print(f"   • Total traités:  {len(self.results)}")
        print(f"   • ✅ Succès:       {success}")
        print(f"   • ⚠️ Partiels:     {partial}")
        print(f"   • ❌ Échecs:       {failed}")
        
        # Produits uniques
        products = set(r.product_name for r in self.results if r.product_name)
        print(f"\n📦 Produits identifiés: {len(products)}")
        for p in sorted(products)[:10]:
            print(f"   • {p[:70]}")
        if len(products) > 10:
            print(f"   ... et {len(products) - 10} autres")
        
        # Garanties totales
        total_guarantees = sum(len(r.guarantees) for r in self.results)
        print(f"\n🛡️ Garanties extraites: {total_guarantees}")
        
        # Temps total
        total_time = sum(r.extraction_time_sec + r.analysis_time_sec for r in self.results)
        print(f"\n⏱️ Temps total: {total_time:.1f}s ({total_time/60:.1f} min)")
        
        print(f"\n💾 Résultats: {self.config.output_path}/")
        print("   • corpus_analysis_results.json")
        print("   • corpus_analysis_report.json")
        print("   • corpus_analysis_report.txt")


# ============================================================================
# MAIN
# ============================================================================

def main():
    """Point d'entrée principal"""
    config = CorpusConfig(
        corpus_path="Corpus_Offres-Produits_AGRICA",
        output_path="output_corpus_analysis",
        use_docling=True,
        use_gemini=True,
        rate_limit_delay=1.5,
    )
    
    pipeline = CorpusPipeline(config)
    
    try:
        results = pipeline.run()
        print("\n✅ Pipeline terminé avec succès!")
    except KeyboardInterrupt:
        print("\n\n⚠️ Pipeline interrompu par l'utilisateur")
        pipeline._save_results()
        print("💾 Résultats partiels sauvegardés")
    except Exception as e:
        print(f"\n❌ Erreur fatale: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()
