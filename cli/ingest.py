#!/usr/bin/env python3
"""
CLI pour l'ingestion des contrats d'assurance.

Usage:
    # Ingérer un fichier unique
    python -m cli.ingest path/to/contract.pdf --product "Santé+ CCN52" --insurer "AGRICA"
    
    # Ingérer un dossier complet
    python -m cli.ingest path/to/contracts/ --recursive
    
    # Avec LLM pour extraction intelligente
    python -m cli.ingest contract.pdf --llm mistral --api-key $MISTRAL_API_KEY
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

# Ajouter le répertoire racine au path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.ingestion_pipeline import (
    ContractIngestionPipeline,
    HumanValidationStep,
    KnowledgeGraphIndexingStep,
    LLMExtractionStep,
    PipelineContext,
    RuleGenerationStep,
    TextExtractionStep,
    create_default_pipeline,
)
from core.knowledge_graph import ContractKnowledgeGraph, build_insurance_ontology
from core.llm_extractor import create_llm_provider
from core.models import DocumentType

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def detect_doc_type(filename: str) -> DocumentType:
    """Détecte le type de document à partir du nom de fichier"""
    
    filename_lower = filename.lower()
    
    if "cg" in filename_lower or "conditions" in filename_lower:
        return DocumentType.CONDITIONS_GENERALES
    if "ni" in filename_lower or "notice" in filename_lower:
        return DocumentType.NOTICE_INFORMATION
    if "tg" in filename_lower or "tableau" in filename_lower or "garanties" in filename_lower:
        return DocumentType.TABLEAU_GARANTIES
    if "bareme" in filename_lower or "cotisation" in filename_lower or "tarif" in filename_lower:
        return DocumentType.BAREME_COTISATIONS
    if "avenant" in filename_lower:
        return DocumentType.AVENANT
    
    return DocumentType.OTHER


def ingest_file(
    file_path: Path,
    pipeline: ContractIngestionPipeline,
    product_name: str = "",
    product_code: str = "",
    insurer: str = "",
) -> PipelineContext:
    """Ingère un fichier unique"""
    
    doc_type = detect_doc_type(file_path.name)
    
    logger.info(f"Ingesting: {file_path.name} (type: {doc_type.value})")
    
    result = pipeline.run(
        file_path=str(file_path),
        doc_type=doc_type,
        product_name=product_name or file_path.stem,
        product_code=product_code,
        insurer=insurer,
    )
    
    return result


def ingest_directory(
    dir_path: Path,
    pipeline: ContractIngestionPipeline,
    recursive: bool = False,
    product_name: str = "",
    insurer: str = "",
) -> list[PipelineContext]:
    """Ingère tous les fichiers d'un dossier"""
    
    results = []
    
    pattern = "**/*" if recursive else "*"
    extensions = {".pdf", ".txt", ".json"}
    
    files = [
        f for f in dir_path.glob(pattern)
        if f.is_file() and f.suffix.lower() in extensions
    ]
    
    logger.info(f"Found {len(files)} files to ingest")
    
    for file_path in sorted(files):
        try:
            result = ingest_file(
                file_path,
                pipeline,
                product_name=product_name,
                insurer=insurer,
            )
            results.append(result)
            
            status_icon = "✓" if result.status.value != "error" else "✗"
            logger.info(f"{status_icon} {file_path.name}: {result.status.value}")
            
        except Exception as e:
            logger.error(f"✗ {file_path.name}: {e}")
    
    return results


def print_summary(results: list[PipelineContext]) -> None:
    """Affiche un résumé des résultats"""
    
    print("\n" + "=" * 60)
    print("RÉSUMÉ DE L'INGESTION")
    print("=" * 60)
    
    success = sum(1 for r in results if r.status.value != "error")
    errors = len(results) - success
    
    print(f"Total fichiers: {len(results)}")
    print(f"Réussis: {success}")
    print(f"Erreurs: {errors}")
    
    total_clauses = sum(len(r.extracted_clauses) for r in results)
    total_guarantees = sum(len(r.guarantees) for r in results)
    total_exclusions = sum(len(r.exclusions) for r in results)
    total_rules = sum(len(r.decision_rules) for r in results)
    
    print(f"\nClauses extraites: {total_clauses}")
    print(f"Garanties: {total_guarantees}")
    print(f"Exclusions: {total_exclusions}")
    print(f"Règles générées: {total_rules}")
    
    if errors > 0:
        print("\nFichiers en erreur:")
        for r in results:
            if r.status.value == "error":
                print(f"  - {r.file_path}: {r.errors}")


def main():
    parser = argparse.ArgumentParser(
        description="Ingestion de contrats d'assurance",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    parser.add_argument(
        "path",
        type=Path,
        help="Fichier ou dossier à ingérer",
    )
    
    parser.add_argument(
        "--product", "-p",
        type=str,
        default="",
        help="Nom du produit (ex: 'Santé+ CCN52')",
    )
    
    parser.add_argument(
        "--product-code", "-c",
        type=str,
        default="",
        help="Code produit (ex: 'Ref125')",
    )
    
    parser.add_argument(
        "--insurer", "-i",
        type=str,
        default="",
        help="Nom de l'assureur (ex: 'AGRICA')",
    )
    
    parser.add_argument(
        "--recursive", "-r",
        action="store_true",
        help="Parcourir les sous-dossiers",
    )
    
    parser.add_argument(
        "--llm",
        type=str,
        choices=["mistral", "openai", "ollama", "mock", "none"],
        default="none",
        help="Provider LLM pour extraction intelligente",
    )
    
    parser.add_argument(
        "--api-key",
        type=str,
        default=None,
        help="Clé API pour le LLM (ou variable d'environnement)",
    )
    
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Modèle LLM à utiliser",
    )
    
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=None,
        help="Fichier JSON de sortie pour le Knowledge Graph",
    )
    
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Activer la validation humaine pour les clauses basse confiance",
    )
    
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Mode verbeux",
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Créer le LLM provider
    llm_provider = None
    if args.llm and args.llm != "none":
        llm_kwargs = {}
        if args.api_key:
            llm_kwargs["api_key"] = args.api_key
        if args.model:
            llm_kwargs["model"] = args.model
        
        try:
            llm_provider = create_llm_provider(args.llm, **llm_kwargs)
            logger.info(f"LLM provider initialized: {args.llm}")
        except Exception as e:
            logger.warning(f"Failed to initialize LLM provider: {e}")
    
    # Créer le Knowledge Graph avec ontologie de base
    kg = ContractKnowledgeGraph()
    build_insurance_ontology(kg)
    
    # Créer le pipeline
    pipeline = create_default_pipeline(
        llm_provider=llm_provider,
        knowledge_graph=kg,
        require_validation=args.validate,
    )
    
    # Ingérer
    path = args.path.resolve()
    
    if not path.exists():
        logger.error(f"Path not found: {path}")
        sys.exit(1)
    
    results = []
    
    if path.is_file():
        result = ingest_file(
            path,
            pipeline,
            product_name=args.product,
            product_code=args.product_code,
            insurer=args.insurer,
        )
        results.append(result)
    else:
        results = ingest_directory(
            path,
            pipeline,
            recursive=args.recursive,
            product_name=args.product,
            insurer=args.insurer,
        )
    
    # Afficher le résumé
    print_summary(results)
    
    # Sauvegarder le KG si demandé
    if args.output:
        kg.save_to_json(str(args.output))
        print(f"\nKnowledge Graph saved to: {args.output}")
    
    # Stats du KG
    stats = kg.get_stats()
    print(f"\nKnowledge Graph stats:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
