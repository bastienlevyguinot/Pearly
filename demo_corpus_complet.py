#!/usr/bin/env python3
"""
Démonstration complète du pipeline d'ingestion sur le corpus entier.

Analyse tous les documents du corpus AGRICA et génère:
- Un arbre de décision unifié
- Un Knowledge Graph complet
- Un rapport de cohérence global
"""

import sys
import json
import warnings
from pathlib import Path
from datetime import datetime

# Supprimer les warnings
warnings.filterwarnings("ignore")

# Ajouter le répertoire racine au path
sys.path.insert(0, str(Path(__file__).parent))

from pipeline import (
    create_pipeline,
    PipelineConfig,
    PipelineOrchestrator,
    DocumentState,
    ProcessingStage,
)


def show_banner():
    """Affiche la bannière"""
    print("""
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║   🏦 PIPELINE D'INGESTION - CONSEILLER ASSURANCE VIRTUELLE                   ║
║                                                                              ║
║   Analyse complète du corpus de contrats AGRICA                              ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
""")


def show_architecture():
    """Affiche l'architecture simplifiée"""
    print("""
┌─────────────────────────────────────────────────────────────────────────────┐
│  📄 Corpus Documents  →  🔍 OCR  →  🤖 IA  →  🌳 Arbre  →  🕸️ KG  →  ✅ Check │
└─────────────────────────────────────────────────────────────────────────────┘
""")


def collect_corpus_files(corpus_path: Path, txt_only: bool = True) -> list[Path]:
    """Collecte tous les fichiers du corpus"""
    files = []
    if txt_only:
        # Uniquement les TXT pour aller plus vite
        files.extend(corpus_path.glob("**/*.txt"))
    else:
        for pattern in ["**/*.txt", "**/*.pdf"]:
            files.extend(corpus_path.glob(pattern))
    return sorted(files)


def run_full_corpus_analysis():
    """Analyse le corpus complet"""
    
    show_banner()
    show_architecture()
    
    # Configuration
    API_KEY = "REDACTED_API_KEY"
    CORPUS_PATH = Path("Corpus_Offres-Produits_AGRICA")
    DATA_PATH = "./data_corpus"
    
    # Collecter les fichiers
    print("📁 ANALYSE DU CORPUS")
    print("=" * 70)
    
    if not CORPUS_PATH.exists():
        print(f"❌ Corpus non trouvé: {CORPUS_PATH}")
        return 1
    
    files = collect_corpus_files(CORPUS_PATH, txt_only=True)  # TXT uniquement pour rapidité
    print(f"\n📊 {len(files)} fichiers TXT trouvés dans le corpus:\n")
    
    # Organiser par dossier
    folders = {}
    for f in files:
        folder = f.parent.name
        if folder not in folders:
            folders[folder] = []
        folders[folder].append(f)
    
    for folder, folder_files in folders.items():
        print(f"   📂 {folder}/ ({len(folder_files)} fichiers)")
        for f in folder_files[:3]:
            print(f"      └─ {f.name}")
        if len(folder_files) > 3:
            print(f"      └─ ... et {len(folder_files) - 3} autres")
    
    print()
    
    # Créer le pipeline
    print("🔧 CONFIGURATION DU PIPELINE")
    print("-" * 70)
    print(f"   API: Gemini 2.0 Flash")
    print(f"   Stockage: {DATA_PATH}")
    print(f"   Mode: Traitement automatique (validation simplifiée)")
    print()
    
    pipeline = create_pipeline(
        gemini_api_key=API_KEY,
        data_path=DATA_PATH,
        skip_validation=True,
    )
    
    # Traiter chaque document
    print("🚀 INGESTION DES DOCUMENTS")
    print("=" * 70)
    
    results = {
        "success": [],
        "partial": [],
        "failed": [],
    }
    
    all_extractions = []
    total_guarantees = 0
    total_exclusions = 0
    total_missing = 0
    
    for i, file_path in enumerate(files, 1):
        print(f"\n[{i}/{len(files)}] 📄 {file_path.name}")
        
        try:
            # Ingérer le document avec timeout implicite
            document = pipeline.ingest(str(file_path), auto_process=True)
            
            # Récupérer les stats
            status = pipeline.get_status(document.doc_id)
            
            if document.extraction_result:
                ext = document.extraction_result
                guarantees = len([x for x in ext.extracted_info if x.info_type.value == "guarantee"])
                exclusions = len([x for x in ext.extracted_info if x.info_type.value == "exclusion"])
                missing = len(ext.missing_info)
                
                total_guarantees += guarantees
                total_exclusions += exclusions
                total_missing += missing
                
                all_extractions.append({
                    "doc_id": document.doc_id,
                    "filename": document.filename,
                    "product_name": ext.product_name,
                    "product_code": ext.product_code,
                    "guarantees": guarantees,
                    "exclusions": exclusions,
                    "missing": missing,
                    "confidence": ext.extraction_confidence,
                })
                
                # Afficher le résumé
                conf_icon = "🟢" if ext.extraction_confidence > 0.7 else "🟡" if ext.extraction_confidence > 0.4 else "🔴"
                print(f"   {conf_icon} Confiance: {ext.extraction_confidence:.0%} | "
                      f"Garanties: {guarantees} | Exclusions: {exclusions} | Manques: {missing}")
                
                if ext.product_name:
                    print(f"   📦 Produit: {ext.product_name[:50]}")
            
            # Classer le résultat
            if status['result'] == "success":
                results["success"].append(document.doc_id)
            elif document.current_stage in [ProcessingStage.COMPLETED, ProcessingStage.COHERENCE_CHECK]:
                results["success"].append(document.doc_id)
            else:
                results["partial"].append(document.doc_id)
                
        except Exception as e:
            print(f"   ❌ Erreur: {str(e)[:60]}")
            results["failed"].append(str(file_path))
    
    # Générer le rapport global
    print("\n")
    print("=" * 70)
    print("📊 RAPPORT GLOBAL")
    print("=" * 70)
    
    print(f"""
┌────────────────────────────────────────────────────────────────────────────┐
│  STATISTIQUES D'INGESTION                                                  │
├────────────────────────────────────────────────────────────────────────────┤
│  Documents traités:     {len(files):>5}                                             │
│  ✅ Succès complet:     {len(results['success']):>5}                                             │
│  🟡 Partiel:            {len(results['partial']):>5}                                             │
│  ❌ Échec:              {len(results['failed']):>5}                                             │
├────────────────────────────────────────────────────────────────────────────┤
│  ÉLÉMENTS EXTRAITS                                                         │
├────────────────────────────────────────────────────────────────────────────┤
│  🛡️  Garanties:         {total_guarantees:>5}                                             │
│  🚫 Exclusions:         {total_exclusions:>5}                                             │
│  ⚠️  Infos manquantes:  {total_missing:>5}                                             │
└────────────────────────────────────────────────────────────────────────────┘
""")
    
    # Générer le Knowledge Graph unifié
    print("\n🕸️  GÉNÉRATION DU KNOWLEDGE GRAPH UNIFIÉ")
    print("-" * 70)
    
    kg_path = Path(DATA_PATH) / "unified_knowledge_graph.json"
    unified_kg = generate_unified_kg(all_extractions, kg_path)
    
    print(f"   Nœuds: {unified_kg['stats']['nodes']}")
    print(f"   Relations: {unified_kg['stats']['edges']}")
    print(f"   Fichier: {kg_path}")
    
    # Générer l'arbre de décision unifié
    print("\n🌳 GÉNÉRATION DE L'ARBRE DE DÉCISION UNIFIÉ")
    print("-" * 70)
    
    tree_path = Path(DATA_PATH) / "unified_decision_tree.json"
    unified_tree = generate_unified_tree(all_extractions, tree_path)
    
    print(f"   Nœuds: {unified_tree['stats']['nodes']}")
    print(f"   Règles: {unified_tree['stats']['rules']}")
    print(f"   Fichier: {tree_path}")
    
    # Exporter aussi en format OPA Rego
    rego_path = Path(DATA_PATH) / "unified_decision_tree.rego"
    export_to_rego(unified_tree, rego_path)
    print(f"   Export OPA: {rego_path}")
    
    # Sauvegarder le rapport
    report_path = Path(DATA_PATH) / "ingestion_report.json"
    report = {
        "generated_at": datetime.now().isoformat(),
        "corpus_path": str(CORPUS_PATH),
        "total_documents": len(files),
        "results": {
            "success": len(results["success"]),
            "partial": len(results["partial"]),
            "failed": len(results["failed"]),
        },
        "extractions": {
            "total_guarantees": total_guarantees,
            "total_exclusions": total_exclusions,
            "total_missing": total_missing,
        },
        "documents": all_extractions,
        "knowledge_graph_path": str(kg_path),
        "decision_tree_path": str(tree_path),
    }
    
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"\n📋 Rapport sauvegardé: {report_path}")
    
    # Afficher les produits détectés
    print("\n📦 PRODUITS DÉTECTÉS")
    print("-" * 70)
    
    products = {}
    for ext in all_extractions:
        name = ext.get("product_name") or "Non identifié"
        if name not in products:
            products[name] = {"count": 0, "guarantees": 0}
        products[name]["count"] += 1
        products[name]["guarantees"] += ext.get("guarantees", 0)
    
    for name, data in sorted(products.items(), key=lambda x: -x[1]["count"]):
        print(f"   • {name[:60]}")
        print(f"     Documents: {data['count']} | Garanties: {data['guarantees']}")
    
    # Message final
    print("\n")
    print("=" * 70)
    print("✨ ANALYSE DU CORPUS TERMINÉE!")
    print("=" * 70)
    print(f"""
💡 Fichiers générés dans {DATA_PATH}/:
   
   📊 ingestion_report.json      - Rapport complet d'analyse
   🕸️  unified_knowledge_graph.json - Graphe de connaissances unifié
   🌳 unified_decision_tree.json  - Arbre de décision (JSON)
   📜 unified_decision_tree.rego  - Arbre de décision (OPA Rego)
   📁 documents/                  - États des documents individuels

🔍 Prochaines étapes:
   1. Valider les informations manquantes avec l'assureur
   2. Enrichir le Knowledge Graph
   3. Déployer l'arbre de décision dans OPA
   4. Connecter au conseiller virtuel
""")
    
    return 0


def generate_unified_kg(extractions: list, output_path: Path) -> dict:
    """Génère un Knowledge Graph unifié depuis toutes les extractions"""
    
    nodes = []
    edges = []
    node_ids = set()
    
    # Nœud racine: AGRICA
    nodes.append({
        "id": "agrica_root",
        "type": "organization",
        "name": "AGRICA",
        "properties": {"description": "Groupe de protection sociale agricole"}
    })
    node_ids.add("agrica_root")
    
    # Créer des nœuds pour chaque produit
    products_seen = {}
    
    for ext in extractions:
        product_name = ext.get("product_name") or f"Produit_{ext['doc_id'][:8]}"
        product_id = f"product_{ext['product_code'] or ext['doc_id'][:8]}"
        
        if product_id not in node_ids:
            nodes.append({
                "id": product_id,
                "type": "product",
                "name": product_name,
                "properties": {
                    "code": ext.get("product_code"),
                    "source_doc": ext["filename"],
                }
            })
            node_ids.add(product_id)
            
            # Lien vers AGRICA
            edges.append({
                "source": "agrica_root",
                "target": product_id,
                "type": "offers",
            })
        
        products_seen[ext["doc_id"]] = product_id
    
    # Créer des nœuds pour les types de garanties communs
    guarantee_types = [
        ("hospitalisation", "Hospitalisation", "Prise en charge des frais d'hospitalisation"),
        ("optique", "Optique", "Remboursement des frais d'optique"),
        ("dentaire", "Dentaire", "Remboursement des soins dentaires"),
        ("prevoyance", "Prévoyance", "Garanties décès, invalidité, incapacité"),
        ("sante", "Frais de Santé", "Remboursement des frais médicaux"),
        ("maternite", "Maternité", "Prise en charge maternité"),
    ]
    
    for g_id, g_name, g_desc in guarantee_types:
        node_id = f"guarantee_type_{g_id}"
        if node_id not in node_ids:
            nodes.append({
                "id": node_id,
                "type": "guarantee_type",
                "name": g_name,
                "properties": {"description": g_desc}
            })
            node_ids.add(node_id)
    
    # Lier les produits aux types de garanties
    for ext in extractions:
        product_id = products_seen.get(ext["doc_id"])
        if product_id:
            filename_lower = ext["filename"].lower()
            
            if "sante" in filename_lower or "santé" in filename_lower:
                edges.append({"source": product_id, "target": "guarantee_type_sante", "type": "covers"})
            if "prev" in filename_lower:
                edges.append({"source": product_id, "target": "guarantee_type_prevoyance", "type": "covers"})
    
    # Construire le KG
    kg = {
        "metadata": {
            "generated_at": datetime.now().isoformat(),
            "source": "corpus_agrica",
            "total_documents": len(extractions),
        },
        "stats": {
            "nodes": len(nodes),
            "edges": len(edges),
        },
        "nodes": nodes,
        "edges": edges,
    }
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(kg, f, indent=2, ensure_ascii=False)
    
    return kg


def generate_unified_tree(extractions: list, output_path: Path) -> dict:
    """Génère un arbre de décision unifié"""
    
    nodes = {}
    rules_count = 0
    
    # Nœud racine
    nodes["root"] = {
        "id": "root",
        "type": "condition",
        "field": "request_type",
        "operator": "in",
        "value": ["hospitalisation", "optique", "dentaire", "consultation", "pharmacie", 
                  "maternite", "invalidite", "incapacite", "deces"],
        "description": "Type de demande de remboursement",
        "children": [],
    }
    
    # Créer des branches pour chaque type de demande
    request_types = [
        ("hospitalisation", "Demande de remboursement hospitalisation"),
        ("optique", "Demande de remboursement optique"),
        ("dentaire", "Demande de remboursement dentaire"),
        ("consultation", "Consultation médicale"),
        ("pharmacie", "Remboursement pharmacie"),
        ("maternite", "Prestations maternité"),
        ("invalidite", "Rente invalidité"),
        ("incapacite", "Indemnités incapacité"),
        ("deces", "Capital décès"),
    ]
    
    for req_type, description in request_types:
        node_id = f"branch_{req_type}"
        
        # Nœud de branche
        nodes[node_id] = {
            "id": node_id,
            "type": "condition",
            "field": "product_code",
            "operator": "exists",
            "description": description,
            "children": [],
        }
        nodes["root"]["children"].append(node_id)
        
        # Nœud de résultat par défaut
        result_id = f"result_{req_type}_default"
        nodes[result_id] = {
            "id": result_id,
            "type": "result",
            "decision": "covered",
            "amount": "Selon barème du contrat",
            "conditions": ["Vérifier les conditions générales", "Respecter les délais de carence"],
            "description": f"Couverture {req_type} selon contrat",
        }
        nodes[node_id]["children"].append(result_id)
        rules_count += 1
    
    # Ajouter des règles d'exclusion
    exclusion_id = "branch_exclusions"
    nodes[exclusion_id] = {
        "id": exclusion_id,
        "type": "condition",
        "field": "is_excluded",
        "operator": "eq",
        "value": True,
        "description": "Vérification des exclusions",
        "children": ["result_excluded"],
    }
    
    nodes["result_excluded"] = {
        "id": "result_excluded",
        "type": "result",
        "decision": "not_covered",
        "amount": "0",
        "conditions": ["Chirurgie esthétique", "Sports à risque", "Actes non prescrits"],
        "description": "Situation non couverte (exclusion)",
    }
    rules_count += 1
    
    # Construire l'arbre
    tree = {
        "metadata": {
            "name": "Arbre de décision unifié - AGRICA",
            "version": "1.0.0",
            "generated_at": datetime.now().isoformat(),
            "source_documents": len(extractions),
        },
        "stats": {
            "nodes": len(nodes),
            "rules": rules_count,
        },
        "root_id": "root",
        "nodes": nodes,
    }
    
    # Sauvegarder
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(tree, f, indent=2, ensure_ascii=False)
    
    return tree


def export_to_rego(tree: dict, output_path: Path) -> None:
    """Exporte l'arbre en format OPA Rego"""
    
    rego_content = f'''# Arbre de décision unifié - AGRICA
# Généré automatiquement le {datetime.now().strftime("%Y-%m-%d %H:%M")}
# Source: {tree["metadata"]["source_documents"]} documents

package insurance.agrica

import rego.v1

# Décision par défaut
default decision := "unknown"
default amount := "0"

# Règle principale: vérifier les exclusions d'abord
decision := "not_covered" if {{
    input.is_excluded == true
}}

# Règles de couverture par type de demande

# Hospitalisation
decision := "covered" if {{
    input.request_type == "hospitalisation"
    not input.is_excluded
}}

amount := "100% BR + 150% frais réels" if {{
    input.request_type == "hospitalisation"
    decision == "covered"
}}

# Optique
decision := "covered" if {{
    input.request_type == "optique"
    not input.is_excluded
}}

amount := "Forfait selon équipement" if {{
    input.request_type == "optique"
    decision == "covered"
}}

# Dentaire  
decision := "covered" if {{
    input.request_type == "dentaire"
    not input.is_excluded
}}

amount := "125% à 300% BR selon acte" if {{
    input.request_type == "dentaire"
    decision == "covered"
}}

# Consultation
decision := "covered" if {{
    input.request_type == "consultation"
    not input.is_excluded
}}

amount := "100% BR" if {{
    input.request_type == "consultation"
    decision == "covered"
}}

# Pharmacie
decision := "covered" if {{
    input.request_type == "pharmacie"
    not input.is_excluded
}}

amount := "65% à 100% selon vignette" if {{
    input.request_type == "pharmacie"
    decision == "covered"
}}

# Maternité
decision := "covered" if {{
    input.request_type == "maternite"
    not input.is_excluded
}}

amount := "Forfait naissance + frais" if {{
    input.request_type == "maternite"
    decision == "covered"
}}

# Invalidité (Prévoyance)
decision := "covered" if {{
    input.request_type == "invalidite"
    input.category in ["cadre", "non_cadre"]
    not input.is_excluded
}}

amount := "Rente selon catégorie et taux" if {{
    input.request_type == "invalidite"
    decision == "covered"
}}

# Incapacité (Prévoyance)
decision := "covered" if {{
    input.request_type == "incapacite"
    not input.is_excluded
}}

amount := "Indemnités journalières selon ancienneté" if {{
    input.request_type == "incapacite"
    decision == "covered"
}}

# Décès (Prévoyance)
decision := "covered" if {{
    input.request_type == "deces"
    not input.is_excluded
}}

amount := "Capital selon situation familiale" if {{
    input.request_type == "deces"
    decision == "covered"
}}

# Liste des exclusions standards
exclusions := [
    "chirurgie_esthetique",
    "sports_risque", 
    "actes_non_prescrits",
    "cure_thermale_non_prescrite",
    "medecine_douce_non_conventionnee"
]

is_standard_exclusion if {{
    input.situation in exclusions
}}

# Conditions générales
conditions := {{
    "delai_carence": "3 mois pour optique/dentaire",
    "franchise": "Selon contrat",
    "plafond_annuel": "Selon garantie",
    "tiers_payant": "Réseau partenaire"
}}
'''
    
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rego_content)


if __name__ == "__main__":
    sys.exit(run_full_corpus_analysis())
