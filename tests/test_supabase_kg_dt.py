"""
Test du Knowledge Graph et Decision Tree avec Supabase
+ Génération d'une visualisation web

Usage:
    python -m tests.test_supabase_kg_dt
"""

import asyncio
import os
import sys
import json
import webbrowser
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

# Ajouter le dossier src au path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

# Configuration
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
TEST_ORG_ID = "a0000000-0000-0000-0000-000000000001"

# Client Supabase
client = create_client(SUPABASE_URL, SUPABASE_KEY)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def print_header(title: str):
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


def print_success(msg: str):
    print(f"✅ {msg}")


def print_error(msg: str):
    print(f"❌ {msg}")


def print_info(msg: str):
    print(f"ℹ️  {msg}")


# =============================================================================
# NETTOYAGE
# =============================================================================

def cleanup_test_data():
    """Supprime les données de test existantes"""
    print_header("🧹 NETTOYAGE DES DONNÉES DE TEST")
    
    try:
        # Supprimer les nœuds DT
        result = client.table("decision_tree_nodes").delete().eq("organization_id", TEST_ORG_ID).execute()
        print_success(f"Nœuds DT supprimés: {len(result.data)}")
        
        # Supprimer les arêtes KG
        result = client.table("kg_edges").delete().eq("organization_id", TEST_ORG_ID).execute()
        print_success(f"Arêtes KG supprimées: {len(result.data)}")
        
        # Supprimer les nœuds KG
        result = client.table("kg_nodes").delete().eq("organization_id", TEST_ORG_ID).execute()
        print_success(f"Nœuds KG supprimés: {len(result.data)}")
        
    except Exception as e:
        print_error(f"Erreur nettoyage: {e}")


# =============================================================================
# KNOWLEDGE GRAPH
# =============================================================================

def create_kg_node(node_id: str, node_type: str, label: str, properties: dict = None, description: str = None):
    """Crée un nœud dans le Knowledge Graph"""
    data = {
        "organization_id": TEST_ORG_ID,
        "node_id": node_id,
        "node_type": node_type,
        "label": label,
        "description": description or label,
        "properties": properties or {},
        "is_active": True,
        "created_at": now_iso(),
        "updated_at": now_iso()
    }
    
    result = client.table("kg_nodes").upsert(data, on_conflict="organization_id,node_id").execute()
    return result.data[0] if result.data else None


def create_kg_edge(source_id: str, target_id: str, relation_type: str, properties: dict = None):
    """Crée une relation dans le Knowledge Graph"""
    data = {
        "organization_id": TEST_ORG_ID,
        "source_node_id": source_id,
        "target_node_id": target_id,
        "relation_type": relation_type,
        "properties": properties or {},
        "weight": 1.0,
        "is_active": True,
        "created_at": now_iso()
    }
    
    result = client.table("kg_edges").upsert(
        data, 
        on_conflict="organization_id,source_node_id,target_node_id,relation_type"
    ).execute()
    return result.data[0] if result.data else None


def build_knowledge_graph():
    """Construit un Knowledge Graph de démonstration pour l'assurance"""
    print_header("🕸️ CONSTRUCTION DU KNOWLEDGE GRAPH")
    
    nodes_created = 0
    edges_created = 0
    
    # === PRODUITS ===
    products = [
        ("prod_ccn52", "product", "CCN 52 - Santé Prévoyance", {"convention": "CCN52", "type": "collective"}),
        ("prod_oda", "product", "ODA - Santé", {"convention": "ODA", "type": "collective"}),
    ]
    
    for node_id, node_type, label, props in products:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
            print_success(f"Produit: {label}")
    
    # === CATÉGORIES ===
    categories = [
        ("cat_sante", "category", "Santé", {"icon": "🏥"}),
        ("cat_prevoyance", "category", "Prévoyance", {"icon": "🛡️"}),
        ("cat_optique", "category", "Optique", {"icon": "👓"}),
        ("cat_dentaire", "category", "Dentaire", {"icon": "🦷"}),
        ("cat_hospitalisation", "category", "Hospitalisation", {"icon": "🏨"}),
    ]
    
    for node_id, node_type, label, props in categories:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
    
    # === GARANTIES CCN52 ===
    garanties_ccn52 = [
        ("gar_ccn52_hospit", "guarantee", "Hospitalisation médicale", 
         {"montant": "100% FR", "franchise": "0€", "plafond": "Illimité"}),
        ("gar_ccn52_hospit_chir", "guarantee", "Hospitalisation chirurgicale",
         {"montant": "150% BR", "franchise": "0€", "plafond": "Illimité"}),
        ("gar_ccn52_optique_verres", "guarantee", "Verres optiques",
         {"montant": "150€/an", "franchise": "0€", "renouvellement": "2 ans"}),
        ("gar_ccn52_optique_monture", "guarantee", "Monture optique",
         {"montant": "100€/an", "franchise": "0€", "renouvellement": "2 ans"}),
        ("gar_ccn52_dentaire_soins", "guarantee", "Soins dentaires",
         {"montant": "125% BR", "franchise": "0€"}),
        ("gar_ccn52_dentaire_protheses", "guarantee", "Prothèses dentaires",
         {"montant": "200% BR", "franchise": "0€", "plafond": "1500€/an"}),
        ("gar_ccn52_consult_generaliste", "guarantee", "Consultation généraliste",
         {"montant": "100% BR", "franchise": "0€"}),
        ("gar_ccn52_consult_specialiste", "guarantee", "Consultation spécialiste",
         {"montant": "150% BR", "franchise": "0€"}),
    ]
    
    for node_id, node_type, label, props in garanties_ccn52:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
    
    # === GARANTIES ODA ===
    garanties_oda = [
        ("gar_oda_hospit", "guarantee", "Hospitalisation (ODA)",
         {"montant": "100% FR", "chambre_part": "60€/jour"}),
        ("gar_oda_optique", "guarantee", "Optique (ODA)",
         {"montant": "200€/an", "verres_progressifs": "+50€"}),
        ("gar_oda_dentaire", "guarantee", "Dentaire (ODA)",
         {"montant": "150% BR", "implants": "400€/implant"}),
    ]
    
    for node_id, node_type, label, props in garanties_oda:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
    
    # === EXCLUSIONS ===
    exclusions = [
        ("excl_chirurgie_esthetique", "exclusion", "Chirurgie esthétique",
         {"description": "Non remboursée sauf reconstruction"}),
        ("excl_medecine_douce", "exclusion", "Médecines douces non reconnues",
         {"description": "Hors nomenclature Sécurité Sociale"}),
        ("excl_sport_pro", "exclusion", "Accidents sport professionnel",
         {"description": "Couvert par régime spécifique"}),
    ]
    
    for node_id, node_type, label, props in exclusions:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
    
    # === CONDITIONS ===
    conditions = [
        ("cond_carence_3mois", "condition", "Délai de carence 3 mois",
         {"duree_jours": 90, "applicable_a": ["hospitalisation"]}),
        ("cond_age_max", "condition", "Âge maximum 65 ans",
         {"age_max": 65, "derogation_possible": True}),
    ]
    
    for node_id, node_type, label, props in conditions:
        if create_kg_node(node_id, node_type, label, props):
            nodes_created += 1
    
    print_info(f"Total nœuds créés: {nodes_created}")
    
    # === RELATIONS ===
    print("\nCréation des relations...")
    
    # Produit -> Garanties
    relations_produit = [
        ("prod_ccn52", "gar_ccn52_hospit", "covers"),
        ("prod_ccn52", "gar_ccn52_hospit_chir", "covers"),
        ("prod_ccn52", "gar_ccn52_optique_verres", "covers"),
        ("prod_ccn52", "gar_ccn52_optique_monture", "covers"),
        ("prod_ccn52", "gar_ccn52_dentaire_soins", "covers"),
        ("prod_ccn52", "gar_ccn52_dentaire_protheses", "covers"),
        ("prod_ccn52", "gar_ccn52_consult_generaliste", "covers"),
        ("prod_ccn52", "gar_ccn52_consult_specialiste", "covers"),
        ("prod_oda", "gar_oda_hospit", "covers"),
        ("prod_oda", "gar_oda_optique", "covers"),
        ("prod_oda", "gar_oda_dentaire", "covers"),
    ]
    
    for source, target, rel_type in relations_produit:
        if create_kg_edge(source, target, rel_type):
            edges_created += 1
    
    # Garanties -> Catégories
    relations_categories = [
        ("gar_ccn52_hospit", "cat_hospitalisation", "belongs_to"),
        ("gar_ccn52_hospit_chir", "cat_hospitalisation", "belongs_to"),
        ("gar_ccn52_optique_verres", "cat_optique", "belongs_to"),
        ("gar_ccn52_optique_monture", "cat_optique", "belongs_to"),
        ("gar_ccn52_dentaire_soins", "cat_dentaire", "belongs_to"),
        ("gar_ccn52_dentaire_protheses", "cat_dentaire", "belongs_to"),
        ("gar_ccn52_consult_generaliste", "cat_sante", "belongs_to"),
        ("gar_ccn52_consult_specialiste", "cat_sante", "belongs_to"),
        ("gar_oda_hospit", "cat_hospitalisation", "belongs_to"),
        ("gar_oda_optique", "cat_optique", "belongs_to"),
        ("gar_oda_dentaire", "cat_dentaire", "belongs_to"),
    ]
    
    for source, target, rel_type in relations_categories:
        if create_kg_edge(source, target, rel_type):
            edges_created += 1
    
    # Catégories -> Catégorie parent
    relations_parent = [
        ("cat_optique", "cat_sante", "part_of"),
        ("cat_dentaire", "cat_sante", "part_of"),
        ("cat_hospitalisation", "cat_sante", "part_of"),
    ]
    
    for source, target, rel_type in relations_parent:
        if create_kg_edge(source, target, rel_type):
            edges_created += 1
    
    # Exclusions
    relations_exclusions = [
        ("prod_ccn52", "excl_chirurgie_esthetique", "excludes"),
        ("prod_ccn52", "excl_medecine_douce", "excludes"),
        ("prod_oda", "excl_sport_pro", "excludes"),
    ]
    
    for source, target, rel_type in relations_exclusions:
        if create_kg_edge(source, target, rel_type):
            edges_created += 1
    
    # Conditions
    relations_conditions = [
        ("gar_ccn52_hospit", "cond_carence_3mois", "requires"),
        ("prod_ccn52", "cond_age_max", "requires"),
    ]
    
    for source, target, rel_type in relations_conditions:
        if create_kg_edge(source, target, rel_type):
            edges_created += 1
    
    print_success(f"Total relations créées: {edges_created}")
    
    return {"nodes": nodes_created, "edges": edges_created}


# =============================================================================
# DECISION TREE
# =============================================================================

def create_dt_node(node_id: str, node_type: str, label: str, 
                   parent_id: str = None, question: str = None, 
                   answer: str = None, options: list = None):
    """Crée un nœud dans l'arbre de décision"""
    data = {
        "organization_id": TEST_ORG_ID,
        "node_id": node_id,
        "node_type": node_type,
        "label": label,
        "parent_node_id": parent_id,
        "question_text": question,
        "answer_text": answer,
        "description": json.dumps({"options": options}) if options else None,
        "sort_order": 0,
        "is_active": True,
        "created_at": now_iso(),
        "updated_at": now_iso()
    }
    
    result = client.table("decision_tree_nodes").upsert(
        data, 
        on_conflict="organization_id,node_id"
    ).execute()
    return result.data[0] if result.data else None


def build_decision_tree():
    """Construit un arbre de décision de démonstration"""
    print_header("🌳 CONSTRUCTION DE L'ARBRE DE DÉCISION")
    
    nodes_created = 0
    
    # Nœud racine
    if create_dt_node(
        "root", "root", "Accueil",
        question="Bienvenue ! Je suis votre conseiller en assurance virtuel. Comment puis-je vous aider ?",
        options=[
            {"label": "📋 Consulter mes garanties", "next": "q_product"},
            {"label": "🔍 Vérifier un remboursement", "next": "q_category"},
            {"label": "📝 Faire une simulation", "next": "simulation"},
            {"label": "❓ Question générale", "next": "general"}
        ]
    ):
        nodes_created += 1
        print_success("Nœud root créé")
    
    # Question produit
    if create_dt_node(
        "q_product", "question", "Choix du produit",
        parent_id="root",
        question="Quel est votre contrat d'assurance ?",
        options=[
            {"label": "CCN 52 - Santé Prévoyance", "next": "prod_ccn52_menu"},
            {"label": "ODA - Santé", "next": "prod_oda_menu"},
            {"label": "Je ne sais pas", "next": "help_product"}
        ]
    ):
        nodes_created += 1
    
    # Question catégorie
    if create_dt_node(
        "q_category", "question", "Catégorie de soins",
        parent_id="root",
        question="Pour quel type de soins souhaitez-vous vérifier votre remboursement ?",
        options=[
            {"label": "🏨 Hospitalisation", "next": "cat_hospit"},
            {"label": "👓 Optique", "next": "cat_optique"},
            {"label": "🦷 Dentaire", "next": "cat_dentaire"},
            {"label": "🩺 Consultations", "next": "cat_consult"},
            {"label": "Autre", "next": "cat_autre"}
        ]
    ):
        nodes_created += 1
    
    # Menu CCN52
    if create_dt_node(
        "prod_ccn52_menu", "question", "Menu CCN52",
        parent_id="q_product",
        question="Voici les garanties de votre contrat CCN 52. Que souhaitez-vous consulter ?",
        options=[
            {"label": "🏨 Hospitalisation", "next": "ccn52_hospit"},
            {"label": "👓 Optique", "next": "ccn52_optique"},
            {"label": "🦷 Dentaire", "next": "ccn52_dentaire"},
            {"label": "🩺 Consultations", "next": "ccn52_consult"},
            {"label": "📄 Toutes les garanties", "next": "ccn52_all"}
        ]
    ):
        nodes_created += 1
    
    # Réponses CCN52
    answers_ccn52 = [
        ("ccn52_hospit", "Hospitalisation CCN52", "prod_ccn52_menu",
         """**Vos garanties Hospitalisation CCN 52:**

• **Hospitalisation médicale**: 100% des frais réels
• **Hospitalisation chirurgicale**: 150% de la base de remboursement
• **Chambre particulière**: Incluse
• **Délai de carence**: 3 mois

💡 Pensez à demander une prise en charge avant votre hospitalisation."""),
        
        ("ccn52_optique", "Optique CCN52", "prod_ccn52_menu",
         """**Vos garanties Optique CCN 52:**

• **Verres simples**: 150€/an par verre
• **Verres progressifs**: 200€/an par verre
• **Monture**: 100€/an
• **Lentilles**: 150€/an

⏱️ Renouvellement possible tous les 2 ans (ou 1 an si changement de correction)."""),
        
        ("ccn52_dentaire", "Dentaire CCN52", "prod_ccn52_menu",
         """**Vos garanties Dentaire CCN 52:**

• **Soins dentaires**: 125% de la base de remboursement
• **Prothèses dentaires**: 200% BR (plafond 1500€/an)
• **Orthodontie**: 400€/an pour les moins de 16 ans
• **Implants**: Non couverts

🦷 Les devis sont recommandés pour les prothèses."""),
        
        ("ccn52_consult", "Consultations CCN52", "prod_ccn52_menu",
         """**Vos garanties Consultations CCN 52:**

• **Généraliste secteur 1**: 100% BR
• **Généraliste secteur 2**: 150% BR
• **Spécialiste secteur 1**: 100% BR
• **Spécialiste secteur 2**: 150% BR

📍 Privilégiez les médecins du réseau pour un meilleur remboursement."""),
    ]
    
    for node_id, label, parent, answer in answers_ccn52:
        if create_dt_node(node_id, "answer", label, parent_id=parent, answer=answer,
                         options=[{"label": "🔙 Retour au menu", "next": "prod_ccn52_menu"},
                                 {"label": "🏠 Accueil", "next": "root"}]):
            nodes_created += 1
    
    # Menu ODA
    if create_dt_node(
        "prod_oda_menu", "question", "Menu ODA",
        parent_id="q_product",
        question="Voici les garanties de votre contrat ODA. Que souhaitez-vous consulter ?",
        options=[
            {"label": "🏨 Hospitalisation", "next": "oda_hospit"},
            {"label": "👓 Optique", "next": "oda_optique"},
            {"label": "🦷 Dentaire", "next": "oda_dentaire"}
        ]
    ):
        nodes_created += 1
    
    # Réponses ODA
    answers_oda = [
        ("oda_hospit", "Hospitalisation ODA", "prod_oda_menu",
         """**Vos garanties Hospitalisation ODA:**

• **Frais de séjour**: 100% des frais réels
• **Chambre particulière**: 60€/jour
• **Accompagnant**: 30€/jour

🏥 Contactez-nous pour une prise en charge."""),
        
        ("oda_optique", "Optique ODA", "prod_oda_menu",
         """**Vos garanties Optique ODA:**

• **Équipement complet**: 200€/an
• **Verres progressifs**: +50€
• **Lentilles**: Incluses dans le forfait

👓 Valable dans tous les opticiens."""),
        
        ("oda_dentaire", "Dentaire ODA", "prod_oda_menu",
         """**Vos garanties Dentaire ODA:**

• **Soins courants**: 150% BR
• **Prothèses**: 200% BR
• **Implants**: 400€/implant (max 2/an)

🦷 Demandez un devis pour les implants."""),
    ]
    
    for node_id, label, parent, answer in answers_oda:
        if create_dt_node(node_id, "answer", label, parent_id=parent, answer=answer,
                         options=[{"label": "🔙 Retour au menu", "next": "prod_oda_menu"},
                                 {"label": "🏠 Accueil", "next": "root"}]):
            nodes_created += 1
    
    # Nœuds d'aide
    if create_dt_node(
        "help_product", "clarification", "Aide produit",
        parent_id="q_product",
        question="Pour identifier votre contrat, vérifiez votre carte de tiers payant ou votre attestation d'affiliation.",
        options=[
            {"label": "J'ai trouvé : CCN 52", "next": "prod_ccn52_menu"},
            {"label": "J'ai trouvé : ODA", "next": "prod_oda_menu"},
            {"label": "📞 Contacter un conseiller", "next": "escalation"}
        ]
    ):
        nodes_created += 1
    
    # Escalade
    if create_dt_node(
        "escalation", "escalation", "Contact conseiller",
        answer="""**Contactez notre service client:**

📞 Téléphone: 01 23 45 67 89
📧 Email: contact@agrica.fr
🕐 Horaires: Lun-Ven 9h-18h

Un conseiller vous répondra dans les plus brefs délais.""",
        options=[{"label": "🏠 Retour à l'accueil", "next": "root"}]
    ):
        nodes_created += 1
    
    # Simulation
    if create_dt_node(
        "simulation", "action", "Simulation",
        parent_id="root",
        question="Quel type de simulation souhaitez-vous effectuer ?",
        options=[
            {"label": "💰 Estimation remboursement", "next": "sim_remboursement"},
            {"label": "📊 Comparaison garanties", "next": "sim_compare"},
            {"label": "🏠 Retour", "next": "root"}
        ]
    ):
        nodes_created += 1
    
    if create_dt_node(
        "sim_remboursement", "answer", "Simulation remboursement",
        parent_id="simulation",
        answer="""**Simulation de remboursement**

Pour estimer votre remboursement, j'ai besoin de:
1. Le type de soin (optique, dentaire, etc.)
2. Le montant de la facture
3. Le montant remboursé par la Sécurité Sociale

📱 Utilisez notre application mobile pour une simulation instantanée.""",
        options=[{"label": "🏠 Retour", "next": "root"}]
    ):
        nodes_created += 1
    
    # Question générale
    if create_dt_node(
        "general", "question", "Questions générales",
        parent_id="root",
        question="Quelle est votre question ?",
        options=[
            {"label": "📄 Comment obtenir ma carte TP ?", "next": "faq_carte"},
            {"label": "💳 Comment me faire rembourser ?", "next": "faq_remboursement"},
            {"label": "📝 Comment modifier mon contrat ?", "next": "faq_modif"},
            {"label": "Autre question", "next": "escalation"}
        ]
    ):
        nodes_created += 1
    
    faq_answers = [
        ("faq_carte", "FAQ Carte TP", "general",
         "Votre carte de tiers payant est envoyée automatiquement. Vous pouvez aussi la télécharger depuis votre espace personnel ou notre app mobile."),
        ("faq_remboursement", "FAQ Remboursement", "general",
         "Envoyez vos factures via l'app mobile (photo) ou par courrier. Le remboursement est effectué sous 48h après réception."),
        ("faq_modif", "FAQ Modification", "general",
         "Pour modifier votre contrat, contactez votre employeur (contrat collectif) ou notre service client (options individuelles)."),
    ]
    
    for node_id, label, parent, answer in faq_answers:
        if create_dt_node(node_id, "answer", label, parent_id=parent, answer=answer,
                         options=[{"label": "Autre question", "next": "general"},
                                 {"label": "🏠 Accueil", "next": "root"}]):
            nodes_created += 1
    
    print_success(f"Total nœuds DT créés: {nodes_created}")
    return {"nodes": nodes_created}


# =============================================================================
# VÉRIFICATION SUPABASE
# =============================================================================

def verify_supabase_data():
    """Vérifie les données dans Supabase"""
    print_header("🔍 VÉRIFICATION DES DONNÉES SUPABASE")
    
    # Nœuds KG
    kg_nodes = client.table("kg_nodes").select("*").eq("organization_id", TEST_ORG_ID).execute()
    print_info(f"Nœuds KG en base: {len(kg_nodes.data)}")
    
    # Grouper par type
    types = {}
    for n in kg_nodes.data:
        t = n.get("node_type", "unknown")
        types[t] = types.get(t, 0) + 1
    for t, count in types.items():
        print(f"   - {t}: {count}")
    
    # Arêtes KG
    kg_edges = client.table("kg_edges").select("*").eq("organization_id", TEST_ORG_ID).execute()
    print_info(f"Arêtes KG en base: {len(kg_edges.data)}")
    
    # Grouper par type de relation
    rel_types = {}
    for e in kg_edges.data:
        t = e.get("relation_type", "unknown")
        rel_types[t] = rel_types.get(t, 0) + 1
    for t, count in rel_types.items():
        print(f"   - {t}: {count}")
    
    # Nœuds DT
    dt_nodes = client.table("decision_tree_nodes").select("*").eq("organization_id", TEST_ORG_ID).execute()
    print_info(f"Nœuds Decision Tree en base: {len(dt_nodes.data)}")
    
    # Grouper par type
    dt_types = {}
    for n in dt_nodes.data:
        t = n.get("node_type", "unknown")
        dt_types[t] = dt_types.get(t, 0) + 1
    for t, count in dt_types.items():
        print(f"   - {t}: {count}")
    
    return {
        "kg_nodes": kg_nodes.data,
        "kg_edges": kg_edges.data,
        "dt_nodes": dt_nodes.data
    }


# =============================================================================
# GÉNÉRATION VISUALISATION HTML
# =============================================================================

def generate_visualization(data: dict):
    """Génère une page HTML de visualisation"""
    print_header("📊 GÉNÉRATION DE LA VISUALISATION")
    
    kg_nodes = data["kg_nodes"]
    kg_edges = data["kg_edges"]
    dt_nodes = data["dt_nodes"]
    
    # Préparer les données pour vis.js
    vis_nodes = []
    vis_edges = []
    
    # Couleurs par type de nœud
    colors = {
        "product": "#e74c3c",      # Rouge
        "category": "#3498db",      # Bleu
        "guarantee": "#2ecc71",     # Vert
        "exclusion": "#e67e22",     # Orange
        "condition": "#9b59b6",     # Violet
    }
    
    for n in kg_nodes:
        vis_nodes.append({
            "id": n["node_id"],
            "label": n["label"][:30],
            "title": f"{n['label']}\n\nType: {n['node_type']}\nPropriétés: {json.dumps(n.get('properties', {}), indent=2)}",
            "color": colors.get(n["node_type"], "#95a5a6"),
            "group": n["node_type"]
        })
    
    for e in kg_edges:
        vis_edges.append({
            "from": e["source_node_id"],
            "to": e["target_node_id"],
            "label": e["relation_type"],
            "arrows": "to"
        })
    
    # Préparer l'arbre de décision
    dt_tree = {}
    for n in dt_nodes:
        options = []
        if n.get("description"):
            try:
                desc = json.loads(n["description"])
                options = desc.get("options", [])
            except:
                pass
        
        dt_tree[n["node_id"]] = {
            "id": n["node_id"],
            "type": n["node_type"],
            "label": n["label"],
            "parent": n.get("parent_node_id"),
            "question": n.get("question_text"),
            "answer": n.get("answer_text"),
            "options": options
        }
    
    html_content = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AGRICA - Visualisation KG & Decision Tree</title>
    <script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body {{ font-family: 'Segoe UI', sans-serif; background: #f5f5f5; }}
        .header {{ background: linear-gradient(135deg, #2c3e50, #3498db); color: white; padding: 20px; }}
        .graph-container {{ height: 500px; border: 1px solid #ddd; background: white; border-radius: 8px; }}
        .card {{ box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        .legend-item {{ display: inline-flex; align-items: center; margin-right: 15px; }}
        .legend-color {{ width: 20px; height: 20px; border-radius: 50%; margin-right: 5px; }}
        .dt-node {{ padding: 15px; margin: 10px 0; border-radius: 8px; cursor: pointer; transition: all 0.3s; }}
        .dt-node:hover {{ transform: translateX(5px); box-shadow: 0 2px 10px rgba(0,0,0,0.2); }}
        .dt-root {{ background: #e74c3c; color: white; }}
        .dt-question {{ background: #3498db; color: white; }}
        .dt-answer {{ background: #2ecc71; color: white; }}
        .dt-option {{ background: #f8f9fa; border: 1px solid #dee2e6; }}
        .chat-container {{ max-width: 600px; margin: 0 auto; }}
        .chat-bubble {{ padding: 15px; margin: 10px 0; border-radius: 15px; }}
        .bot-bubble {{ background: #3498db; color: white; border-bottom-left-radius: 0; }}
        .option-btn {{ display: block; width: 100%; text-align: left; margin: 5px 0; padding: 10px 15px; 
                      border: 1px solid #3498db; border-radius: 20px; background: white; color: #3498db;
                      cursor: pointer; transition: all 0.3s; }}
        .option-btn:hover {{ background: #3498db; color: white; }}
        .stats-card {{ text-align: center; padding: 20px; }}
        .stats-number {{ font-size: 2.5em; font-weight: bold; color: #3498db; }}
        .tab-content {{ padding: 20px; }}
    </style>
</head>
<body>
    <div class="header text-center">
        <h1>🏦 AGRICA - Conseiller Virtuel</h1>
        <p>Visualisation du Knowledge Graph et de l'Arbre de Décision</p>
    </div>
    
    <div class="container-fluid py-4">
        <!-- Stats -->
        <div class="row mb-4">
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(kg_nodes)}</div>
                    <div>Nœuds KG</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(kg_edges)}</div>
                    <div>Relations KG</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(dt_nodes)}</div>
                    <div>Nœuds DT</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">2</div>
                    <div>Produits</div>
                </div>
            </div>
        </div>
        
        <!-- Tabs -->
        <ul class="nav nav-tabs" id="mainTabs" role="tablist">
            <li class="nav-item">
                <button class="nav-link active" data-bs-toggle="tab" data-bs-target="#kg-tab">
                    🕸️ Knowledge Graph
                </button>
            </li>
            <li class="nav-item">
                <button class="nav-link" data-bs-toggle="tab" data-bs-target="#dt-tab">
                    🌳 Decision Tree
                </button>
            </li>
            <li class="nav-item">
                <button class="nav-link" data-bs-toggle="tab" data-bs-target="#chat-tab">
                    💬 Chatbot Demo
                </button>
            </li>
        </ul>
        
        <div class="tab-content bg-white rounded-bottom">
            <!-- Knowledge Graph Tab -->
            <div class="tab-pane fade show active" id="kg-tab">
                <div class="card mb-3">
                    <div class="card-body">
                        <h5>Légende</h5>
                        <div class="legend-item"><span class="legend-color" style="background:#e74c3c"></span> Produit</div>
                        <div class="legend-item"><span class="legend-color" style="background:#3498db"></span> Catégorie</div>
                        <div class="legend-item"><span class="legend-color" style="background:#2ecc71"></span> Garantie</div>
                        <div class="legend-item"><span class="legend-color" style="background:#e67e22"></span> Exclusion</div>
                        <div class="legend-item"><span class="legend-color" style="background:#9b59b6"></span> Condition</div>
                    </div>
                </div>
                <div id="kg-graph" class="graph-container"></div>
                <div class="mt-3">
                    <button class="btn btn-primary" onclick="resetKGView()">🔄 Réinitialiser la vue</button>
                    <button class="btn btn-secondary" onclick="togglePhysics()">⚙️ Toggle Physics</button>
                </div>
            </div>
            
            <!-- Decision Tree Tab -->
            <div class="tab-pane fade" id="dt-tab">
                <div class="row">
                    <div class="col-md-6">
                        <h5>Structure de l'arbre</h5>
                        <div id="dt-structure"></div>
                    </div>
                    <div class="col-md-6">
                        <h5>Graphe de l'arbre</h5>
                        <div id="dt-graph" class="graph-container"></div>
                    </div>
                </div>
            </div>
            
            <!-- Chat Demo Tab -->
            <div class="tab-pane fade" id="chat-tab">
                <div class="chat-container">
                    <h5 class="text-center mb-4">🤖 Testez le conseiller virtuel</h5>
                    <div id="chat-messages"></div>
                    <div id="chat-options"></div>
                    <button class="btn btn-outline-secondary mt-3" onclick="resetChat()">🔄 Recommencer</button>
                </div>
            </div>
        </div>
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        // Données
        const kgNodes = {json.dumps(vis_nodes)};
        const kgEdges = {json.dumps(vis_edges)};
        const dtTree = {json.dumps(dt_tree)};
        
        // Knowledge Graph
        let kgNetwork = null;
        let physicsEnabled = true;
        
        function initKG() {{
            const container = document.getElementById('kg-graph');
            const data = {{
                nodes: new vis.DataSet(kgNodes),
                edges: new vis.DataSet(kgEdges)
            }};
            const options = {{
                nodes: {{
                    shape: 'dot',
                    size: 20,
                    font: {{ size: 12 }}
                }},
                edges: {{
                    font: {{ size: 10, align: 'middle' }},
                    smooth: {{ type: 'continuous' }}
                }},
                physics: {{
                    stabilization: {{ iterations: 100 }},
                    barnesHut: {{ gravitationalConstant: -2000 }}
                }},
                interaction: {{ hover: true, tooltipDelay: 100 }}
            }};
            kgNetwork = new vis.Network(container, data, options);
        }}
        
        function resetKGView() {{
            kgNetwork.fit();
        }}
        
        function togglePhysics() {{
            physicsEnabled = !physicsEnabled;
            kgNetwork.setOptions({{ physics: physicsEnabled }});
        }}
        
        // Decision Tree Graph
        function initDT() {{
            const nodes = [];
            const edges = [];
            const colors = {{
                root: '#e74c3c',
                question: '#3498db',
                answer: '#2ecc71',
                action: '#f39c12',
                clarification: '#9b59b6',
                escalation: '#e67e22'
            }};
            
            Object.values(dtTree).forEach(n => {{
                nodes.push({{
                    id: n.id,
                    label: n.label,
                    color: colors[n.type] || '#95a5a6',
                    title: n.question || n.answer || n.label
                }});
                if (n.parent) {{
                    edges.push({{ from: n.parent, to: n.id, arrows: 'to' }});
                }}
            }});
            
            const container = document.getElementById('dt-graph');
            const data = {{
                nodes: new vis.DataSet(nodes),
                edges: new vis.DataSet(edges)
            }};
            const options = {{
                layout: {{ hierarchical: {{ direction: 'UD', sortMethod: 'directed' }} }},
                nodes: {{ shape: 'box', font: {{ size: 11 }} }},
                edges: {{ smooth: true }}
            }};
            new vis.Network(container, data, options);
            
            // Structure HTML
            renderDTStructure();
        }}
        
        function renderDTStructure() {{
            const container = document.getElementById('dt-structure');
            let html = '<div class="accordion" id="dtAccordion">';
            
            Object.values(dtTree).filter(n => !n.parent).forEach((root, i) => {{
                html += renderDTNode(root, i);
            }});
            
            html += '</div>';
            container.innerHTML = html;
        }}
        
        function renderDTNode(node, idx) {{
            const children = Object.values(dtTree).filter(n => n.parent === node.id);
            const hasChildren = children.length > 0;
            const typeClass = 'dt-' + node.type;
            
            let html = '<div class="accordion-item">';
            html += '<h2 class="accordion-header">';
            html += '<button class="accordion-button collapsed ' + typeClass + '" type="button" data-bs-toggle="collapse" data-bs-target="#collapse' + node.id + '">';
            html += (node.type === 'root' ? '🏠' : node.type === 'question' ? '❓' : node.type === 'answer' ? '✅' : '📌') + ' ' + node.label;
            html += '</button></h2>';
            html += '<div id="collapse' + node.id + '" class="accordion-collapse collapse">';
            html += '<div class="accordion-body">';
            if (node.question) html += '<p><strong>Question:</strong> ' + node.question + '</p>';
            if (node.answer) html += '<p><strong>Réponse:</strong><br>' + node.answer.replace(/\\n/g, '<br>') + '</p>';
            if (node.options && node.options.length) {{
                html += '<p><strong>Options:</strong></p><ul>';
                node.options.forEach(o => html += '<li>' + o.label + ' → ' + o.next + '</li>');
                html += '</ul>';
            }}
            if (hasChildren) {{
                children.forEach((child, j) => html += renderDTNode(child, idx + '_' + j));
            }}
            html += '</div></div></div>';
            return html;
        }}
        
        // Chat Demo
        let currentNode = 'root';
        
        function initChat() {{
            currentNode = 'root';
            renderChat();
        }}
        
        function renderChat() {{
            const node = dtTree[currentNode];
            if (!node) return;
            
            const messagesDiv = document.getElementById('chat-messages');
            const optionsDiv = document.getElementById('chat-options');
            
            let msgHtml = '<div class="chat-bubble bot-bubble">';
            if (node.question) msgHtml += node.question;
            if (node.answer) msgHtml += node.answer.replace(/\\n/g, '<br>');
            msgHtml += '</div>';
            messagesDiv.innerHTML = msgHtml;
            
            let optHtml = '';
            if (node.options && node.options.length) {{
                node.options.forEach(o => {{
                    optHtml += '<button class="option-btn" onclick="selectOption(\\'' + o.next + '\\')">' + o.label + '</button>';
                }});
            }}
            optionsDiv.innerHTML = optHtml;
        }}
        
        function selectOption(nextId) {{
            currentNode = nextId;
            renderChat();
        }}
        
        function resetChat() {{
            initChat();
        }}
        
        // Init
        document.addEventListener('DOMContentLoaded', () => {{
            initKG();
            initDT();
            initChat();
        }});
        
        // Tab change handlers
        document.querySelectorAll('[data-bs-toggle="tab"]').forEach(tab => {{
            tab.addEventListener('shown.bs.tab', () => {{
                if (kgNetwork) kgNetwork.fit();
            }});
        }});
    </script>
</body>
</html>'''
    
    # Sauvegarder le fichier
    output_path = Path(__file__).parent.parent / "visualization.html"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)
    
    print_success(f"Visualisation générée: {output_path}")
    return str(output_path)


# =============================================================================
# MAIN
# =============================================================================

def main():
    print("\n" + "🤖" * 30)
    print("   AGRICA - Test Supabase KG & Decision Tree")
    print("🤖" * 30)
    print(f"\n📅 Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"🔗 Supabase: {SUPABASE_URL[:40]}...")
    
    # 1. Nettoyer
    cleanup_test_data()
    
    # 2. Construire le KG
    kg_result = build_knowledge_graph()
    
    # 3. Construire le DT
    dt_result = build_decision_tree()
    
    # 4. Vérifier les données
    data = verify_supabase_data()
    
    # 5. Générer la visualisation
    viz_path = generate_visualization(data)
    
    # Résumé
    print_header("📊 RÉSUMÉ FINAL")
    print(f"✅ Knowledge Graph: {len(data['kg_nodes'])} nœuds, {len(data['kg_edges'])} relations")
    print(f"✅ Decision Tree: {len(data['dt_nodes'])} nœuds")
    print(f"✅ Visualisation: {viz_path}")
    
    # Ouvrir dans le navigateur
    print("\n🌐 Ouverture de la visualisation dans le navigateur...")
    webbrowser.open(f"file://{viz_path}")
    
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
