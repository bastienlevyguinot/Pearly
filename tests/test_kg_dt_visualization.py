"""
Test du Knowledge Graph et Decision Tree - Version Local + Visualisation

Cette version crée les données localement et génère une visualisation web
sans avoir besoin d'écrire dans Supabase.

Pour écrire dans Supabase, exécutez d'abord:
  scripts/fix_rls_policies.sql dans la console SQL Supabase

Usage:
    python -m tests.test_kg_dt_visualization
"""

import json
import webbrowser
import sys
from pathlib import Path
from datetime import datetime

# =============================================================================
# DONNÉES DE DÉMONSTRATION
# =============================================================================

# Knowledge Graph - Nœuds
KG_NODES = [
    # Produits
    {"node_id": "prod_ccn52", "node_type": "product", "label": "CCN 52 - Santé Prévoyance", 
     "properties": {"convention": "CCN52", "type": "collective", "secteur": "agriculture"}},
    {"node_id": "prod_oda", "node_type": "product", "label": "ODA - Santé",
     "properties": {"convention": "ODA", "type": "collective", "secteur": "agriculture"}},
    
    # Catégories
    {"node_id": "cat_sante", "node_type": "category", "label": "Santé", "properties": {"icon": "🏥"}},
    {"node_id": "cat_prevoyance", "node_type": "category", "label": "Prévoyance", "properties": {"icon": "🛡️"}},
    {"node_id": "cat_optique", "node_type": "category", "label": "Optique", "properties": {"icon": "👓"}},
    {"node_id": "cat_dentaire", "node_type": "category", "label": "Dentaire", "properties": {"icon": "🦷"}},
    {"node_id": "cat_hospitalisation", "node_type": "category", "label": "Hospitalisation", "properties": {"icon": "🏨"}},
    {"node_id": "cat_consultation", "node_type": "category", "label": "Consultations", "properties": {"icon": "🩺"}},
    
    # Garanties CCN52
    {"node_id": "gar_ccn52_hospit", "node_type": "guarantee", "label": "Hospitalisation médicale", 
     "properties": {"montant": "100% FR", "franchise": "0€", "plafond": "Illimité", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_hospit_chir", "node_type": "guarantee", "label": "Hospitalisation chirurgicale",
     "properties": {"montant": "150% BR", "franchise": "0€", "plafond": "Illimité", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_chambre", "node_type": "guarantee", "label": "Chambre particulière",
     "properties": {"montant": "80€/jour", "plafond": "60 jours", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_optique_verres", "node_type": "guarantee", "label": "Verres optiques",
     "properties": {"montant": "150€/an par verre", "renouvellement": "2 ans", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_optique_monture", "node_type": "guarantee", "label": "Monture optique",
     "properties": {"montant": "100€/an", "renouvellement": "2 ans", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_optique_lentilles", "node_type": "guarantee", "label": "Lentilles",
     "properties": {"montant": "150€/an", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_dentaire_soins", "node_type": "guarantee", "label": "Soins dentaires",
     "properties": {"montant": "125% BR", "franchise": "0€", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_dentaire_protheses", "node_type": "guarantee", "label": "Prothèses dentaires",
     "properties": {"montant": "200% BR", "plafond": "1500€/an", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_dentaire_ortho", "node_type": "guarantee", "label": "Orthodontie",
     "properties": {"montant": "400€/an", "age_limite": "16 ans", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_consult_gen", "node_type": "guarantee", "label": "Consultation généraliste",
     "properties": {"montant": "100% BR", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_consult_spec", "node_type": "guarantee", "label": "Consultation spécialiste",
     "properties": {"montant": "150% BR", "produit": "CCN52"}},
    {"node_id": "gar_ccn52_pharmacie", "node_type": "guarantee", "label": "Pharmacie",
     "properties": {"montant": "100% BR", "produit": "CCN52"}},
    
    # Garanties ODA
    {"node_id": "gar_oda_hospit", "node_type": "guarantee", "label": "Hospitalisation (ODA)",
     "properties": {"montant": "100% FR", "chambre_part": "60€/jour", "produit": "ODA"}},
    {"node_id": "gar_oda_optique", "node_type": "guarantee", "label": "Optique (ODA)",
     "properties": {"montant": "200€/an", "verres_progressifs": "+50€", "produit": "ODA"}},
    {"node_id": "gar_oda_dentaire", "node_type": "guarantee", "label": "Dentaire (ODA)",
     "properties": {"montant": "150% BR", "implants": "400€/implant", "produit": "ODA"}},
    {"node_id": "gar_oda_consult", "node_type": "guarantee", "label": "Consultations (ODA)",
     "properties": {"montant": "130% BR", "produit": "ODA"}},
    
    # Exclusions
    {"node_id": "excl_chirurgie_esthetique", "node_type": "exclusion", "label": "Chirurgie esthétique",
     "properties": {"description": "Non remboursée sauf reconstruction post-traumatique ou cancer"}},
    {"node_id": "excl_medecine_douce", "node_type": "exclusion", "label": "Médecines douces non reconnues",
     "properties": {"description": "Hors nomenclature Sécurité Sociale (magnétisme, etc.)"}},
    {"node_id": "excl_sport_pro", "node_type": "exclusion", "label": "Accidents sport professionnel",
     "properties": {"description": "Couvert par régime spécifique des sportifs pro"}},
    {"node_id": "excl_guerre", "node_type": "exclusion", "label": "Faits de guerre",
     "properties": {"description": "Exclusion légale standard"}},
    
    # Conditions
    {"node_id": "cond_carence_hospit", "node_type": "condition", "label": "Délai de carence hospitalisation",
     "properties": {"duree_jours": 90, "applicable": "hospitalisation programmée"}},
    {"node_id": "cond_carence_dentaire", "node_type": "condition", "label": "Délai de carence dentaire",
     "properties": {"duree_jours": 180, "applicable": "prothèses dentaires"}},
    {"node_id": "cond_age_max", "node_type": "condition", "label": "Âge maximum adhésion",
     "properties": {"age_max": 65, "derogation_possible": True}},
    {"node_id": "cond_residence", "node_type": "condition", "label": "Résidence en France",
     "properties": {"obligatoire": True}},
]

# Knowledge Graph - Relations
KG_EDGES = [
    # Produit -> Garanties (CCN52)
    {"source": "prod_ccn52", "target": "gar_ccn52_hospit", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_hospit_chir", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_chambre", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_optique_verres", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_optique_monture", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_optique_lentilles", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_dentaire_soins", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_dentaire_protheses", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_dentaire_ortho", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_consult_gen", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_consult_spec", "relation": "covers"},
    {"source": "prod_ccn52", "target": "gar_ccn52_pharmacie", "relation": "covers"},
    
    # Produit -> Garanties (ODA)
    {"source": "prod_oda", "target": "gar_oda_hospit", "relation": "covers"},
    {"source": "prod_oda", "target": "gar_oda_optique", "relation": "covers"},
    {"source": "prod_oda", "target": "gar_oda_dentaire", "relation": "covers"},
    {"source": "prod_oda", "target": "gar_oda_consult", "relation": "covers"},
    
    # Garanties -> Catégories
    {"source": "gar_ccn52_hospit", "target": "cat_hospitalisation", "relation": "belongs_to"},
    {"source": "gar_ccn52_hospit_chir", "target": "cat_hospitalisation", "relation": "belongs_to"},
    {"source": "gar_ccn52_chambre", "target": "cat_hospitalisation", "relation": "belongs_to"},
    {"source": "gar_ccn52_optique_verres", "target": "cat_optique", "relation": "belongs_to"},
    {"source": "gar_ccn52_optique_monture", "target": "cat_optique", "relation": "belongs_to"},
    {"source": "gar_ccn52_optique_lentilles", "target": "cat_optique", "relation": "belongs_to"},
    {"source": "gar_ccn52_dentaire_soins", "target": "cat_dentaire", "relation": "belongs_to"},
    {"source": "gar_ccn52_dentaire_protheses", "target": "cat_dentaire", "relation": "belongs_to"},
    {"source": "gar_ccn52_dentaire_ortho", "target": "cat_dentaire", "relation": "belongs_to"},
    {"source": "gar_ccn52_consult_gen", "target": "cat_consultation", "relation": "belongs_to"},
    {"source": "gar_ccn52_consult_spec", "target": "cat_consultation", "relation": "belongs_to"},
    {"source": "gar_ccn52_pharmacie", "target": "cat_sante", "relation": "belongs_to"},
    {"source": "gar_oda_hospit", "target": "cat_hospitalisation", "relation": "belongs_to"},
    {"source": "gar_oda_optique", "target": "cat_optique", "relation": "belongs_to"},
    {"source": "gar_oda_dentaire", "target": "cat_dentaire", "relation": "belongs_to"},
    {"source": "gar_oda_consult", "target": "cat_consultation", "relation": "belongs_to"},
    
    # Catégories -> Parent
    {"source": "cat_optique", "target": "cat_sante", "relation": "part_of"},
    {"source": "cat_dentaire", "target": "cat_sante", "relation": "part_of"},
    {"source": "cat_hospitalisation", "target": "cat_sante", "relation": "part_of"},
    {"source": "cat_consultation", "target": "cat_sante", "relation": "part_of"},
    
    # Produit -> Exclusions
    {"source": "prod_ccn52", "target": "excl_chirurgie_esthetique", "relation": "excludes"},
    {"source": "prod_ccn52", "target": "excl_medecine_douce", "relation": "excludes"},
    {"source": "prod_ccn52", "target": "excl_guerre", "relation": "excludes"},
    {"source": "prod_oda", "target": "excl_chirurgie_esthetique", "relation": "excludes"},
    {"source": "prod_oda", "target": "excl_sport_pro", "relation": "excludes"},
    
    # Garanties -> Conditions
    {"source": "gar_ccn52_hospit", "target": "cond_carence_hospit", "relation": "requires"},
    {"source": "gar_ccn52_dentaire_protheses", "target": "cond_carence_dentaire", "relation": "requires"},
    {"source": "prod_ccn52", "target": "cond_age_max", "relation": "requires"},
    {"source": "prod_ccn52", "target": "cond_residence", "relation": "requires"},
    {"source": "prod_oda", "target": "cond_age_max", "relation": "requires"},
    {"source": "prod_oda", "target": "cond_residence", "relation": "requires"},
    
    # Relations inter-garanties
    {"source": "gar_ccn52_hospit_chir", "target": "gar_ccn52_hospit", "relation": "complements"},
    {"source": "gar_ccn52_chambre", "target": "gar_ccn52_hospit", "relation": "complements"},
    {"source": "gar_ccn52_optique_monture", "target": "gar_ccn52_optique_verres", "relation": "complements"},
]

# Decision Tree
DT_TREE = {
    "root": {
        "id": "root", "type": "root", "label": "Accueil", "parent": None,
        "question": "Bienvenue ! 👋 Je suis votre conseiller en assurance virtuel AGRICA. Comment puis-je vous aider aujourd'hui ?",
        "options": [
            {"label": "📋 Consulter mes garanties", "next": "q_product"},
            {"label": "🔍 Vérifier un remboursement", "next": "q_category"},
            {"label": "📝 Faire une simulation", "next": "simulation"},
            {"label": "❓ Questions fréquentes", "next": "faq"},
            {"label": "📞 Contacter un conseiller", "next": "escalation"}
        ]
    },
    "q_product": {
        "id": "q_product", "type": "question", "label": "Choix du produit", "parent": "root",
        "question": "Quel est votre contrat d'assurance santé ?",
        "options": [
            {"label": "CCN 52 - Santé Prévoyance", "next": "menu_ccn52"},
            {"label": "ODA - Santé", "next": "menu_oda"},
            {"label": "🤔 Je ne sais pas", "next": "help_product"}
        ]
    },
    "q_category": {
        "id": "q_category", "type": "question", "label": "Catégorie de soins", "parent": "root",
        "question": "Pour quel type de soins souhaitez-vous vérifier votre remboursement ?",
        "options": [
            {"label": "🏨 Hospitalisation", "next": "cat_hospit"},
            {"label": "👓 Optique (lunettes, lentilles)", "next": "cat_optique"},
            {"label": "🦷 Dentaire", "next": "cat_dentaire"},
            {"label": "🩺 Consultations médicales", "next": "cat_consult"},
            {"label": "💊 Pharmacie / Médicaments", "next": "cat_pharma"},
            {"label": "Autre type de soin", "next": "escalation"}
        ]
    },
    "menu_ccn52": {
        "id": "menu_ccn52", "type": "question", "label": "Menu CCN52", "parent": "q_product",
        "question": "Voici les garanties de votre contrat **CCN 52 - Santé Prévoyance**. Que souhaitez-vous consulter ?",
        "options": [
            {"label": "🏨 Hospitalisation", "next": "ccn52_hospit"},
            {"label": "👓 Optique", "next": "ccn52_optique"},
            {"label": "🦷 Dentaire", "next": "ccn52_dentaire"},
            {"label": "🩺 Consultations", "next": "ccn52_consult"},
            {"label": "📄 Voir toutes les garanties", "next": "ccn52_all"},
            {"label": "⚠️ Exclusions & Conditions", "next": "ccn52_excl"},
            {"label": "🔙 Retour", "next": "q_product"}
        ]
    },
    "ccn52_hospit": {
        "id": "ccn52_hospit", "type": "answer", "label": "Hospitalisation CCN52", "parent": "menu_ccn52",
        "answer": """## 🏨 Vos garanties Hospitalisation (CCN 52)

| Garantie | Remboursement | Détails |
|----------|---------------|---------|
| **Hospitalisation médicale** | 100% des frais réels | Sans plafond |
| **Hospitalisation chirurgicale** | 150% de la base SS | Sans plafond |
| **Chambre particulière** | 80€/jour | Max 60 jours |
| **Lit accompagnant** | 40€/jour | Enfant < 16 ans |

### ⏳ Délai de carence
- **3 mois** pour hospitalisation programmée
- **0 jour** pour urgence/accident

### 💡 Conseils
- Demandez une **prise en charge préalable** avant toute hospitalisation programmée
- Présentez votre carte de tiers payant à l'admission
- Les dépassements d'honoraires sont couverts jusqu'à 150% BR""",
        "options": [
            {"label": "💰 Simuler un remboursement", "next": "sim_hospit"},
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "ccn52_optique": {
        "id": "ccn52_optique", "type": "answer", "label": "Optique CCN52", "parent": "menu_ccn52",
        "answer": """## 👓 Vos garanties Optique (CCN 52)

| Garantie | Remboursement | Renouvellement |
|----------|---------------|----------------|
| **Verres simples** | 150€/verre | Tous les 2 ans |
| **Verres progressifs** | 200€/verre | Tous les 2 ans |
| **Monture** | 100€ | Tous les 2 ans |
| **Lentilles** | 150€/an | Annuel |

### 🔄 Renouvellement anticipé
Possible après **1 an** si :
- Changement de correction ≥ 0.5 dioptrie
- Ordonnance médicale justificative

### 💡 Conseils
- Privilégiez les opticiens du **réseau partenaire** pour un reste à charge réduit
- Les verres antireflet et amincis sont inclus
- Gardez votre ancienne monture si elle est en bon état !""",
        "options": [
            {"label": "📍 Trouver un opticien partenaire", "next": "reseau_optique"},
            {"label": "💰 Simuler un remboursement", "next": "sim_optique"},
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "ccn52_dentaire": {
        "id": "ccn52_dentaire", "type": "answer", "label": "Dentaire CCN52", "parent": "menu_ccn52",
        "answer": """## 🦷 Vos garanties Dentaire (CCN 52)

| Garantie | Remboursement | Plafond |
|----------|---------------|---------|
| **Soins dentaires** | 125% BR | Sans plafond |
| **Prothèses dentaires** | 200% BR | 1 500€/an |
| **Orthodontie** | 400€/an | < 16 ans |
| **Implants** | ❌ Non couvert | - |

### ⏳ Délai de carence
- **6 mois** pour les prothèses dentaires
- **0** pour les soins courants

### 💡 Conseils
- Demandez toujours un **devis détaillé** avant des soins importants
- Le 100% Santé vous garantit un reste à charge nul sur certaines prothèses
- Les soins préventifs (détartrage) sont remboursés à 100%""",
        "options": [
            {"label": "📍 Trouver un dentiste partenaire", "next": "reseau_dentaire"},
            {"label": "💰 Simuler un remboursement", "next": "sim_dentaire"},
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "ccn52_consult": {
        "id": "ccn52_consult", "type": "answer", "label": "Consultations CCN52", "parent": "menu_ccn52",
        "answer": """## 🩺 Vos garanties Consultations (CCN 52)

| Type de praticien | Secteur 1 | Secteur 2 |
|-------------------|-----------|-----------|
| **Généraliste** | 100% BR | 150% BR |
| **Spécialiste** | 100% BR | 150% BR |
| **Psychiatre** | 100% BR | 150% BR |

### 📍 Parcours de soins coordonné
Pour être bien remboursé, passez par votre **médecin traitant** qui vous orientera si besoin.

### 💡 Conseils
- Déclarez un médecin traitant pour optimiser vos remboursements
- Les téléconsultations sont remboursées dans les mêmes conditions
- Conservez vos factures pour les praticiens non conventionnés""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "ccn52_all": {
        "id": "ccn52_all", "type": "answer", "label": "Toutes garanties CCN52", "parent": "menu_ccn52",
        "answer": """## 📄 Récapitulatif complet CCN 52

### 🏨 Hospitalisation
- Frais de séjour : 100% FR
- Honoraires : 150% BR
- Chambre particulière : 80€/j

### 👓 Optique
- Verres : 150-200€/verre
- Monture : 100€
- Lentilles : 150€/an

### 🦷 Dentaire
- Soins : 125% BR
- Prothèses : 200% BR (max 1500€/an)
- Orthodontie : 400€/an (<16 ans)

### 🩺 Consultations
- Secteur 1 : 100% BR
- Secteur 2 : 150% BR

### 💊 Pharmacie
- 100% BR sur ordonnance

📥 **Téléchargez le tableau de garanties complet** sur votre espace personnel.""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "ccn52_excl": {
        "id": "ccn52_excl", "type": "answer", "label": "Exclusions CCN52", "parent": "menu_ccn52",
        "answer": """## ⚠️ Exclusions et Conditions (CCN 52)

### ❌ Exclusions de garantie
- Chirurgie esthétique (sauf reconstruction)
- Médecines non reconnues par la SS
- Faits de guerre
- Cures thermales non prescrites

### ⏳ Délais de carence
| Garantie | Délai |
|----------|-------|
| Hospitalisation programmée | 3 mois |
| Prothèses dentaires | 6 mois |
| Optique | Aucun |
| Soins courants | Aucun |

### 📋 Conditions d'adhésion
- Résidence en France obligatoire
- Âge maximum : 65 ans (sauf dérogation)
- Questionnaire de santé : Non requis""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_ccn52"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "menu_oda": {
        "id": "menu_oda", "type": "question", "label": "Menu ODA", "parent": "q_product",
        "question": "Voici les garanties de votre contrat **ODA - Santé**. Que souhaitez-vous consulter ?",
        "options": [
            {"label": "🏨 Hospitalisation", "next": "oda_hospit"},
            {"label": "👓 Optique", "next": "oda_optique"},
            {"label": "🦷 Dentaire", "next": "oda_dentaire"},
            {"label": "🩺 Consultations", "next": "oda_consult"},
            {"label": "🔙 Retour", "next": "q_product"}
        ]
    },
    "oda_hospit": {
        "id": "oda_hospit", "type": "answer", "label": "Hospitalisation ODA", "parent": "menu_oda",
        "answer": """## 🏨 Vos garanties Hospitalisation (ODA)

| Garantie | Remboursement |
|----------|---------------|
| **Frais de séjour** | 100% des frais réels |
| **Chambre particulière** | 60€/jour |
| **Lit accompagnant** | 30€/jour |

Contactez le service gestion pour une prise en charge préalable.""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_oda"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "oda_optique": {
        "id": "oda_optique", "type": "answer", "label": "Optique ODA", "parent": "menu_oda",
        "answer": """## 👓 Vos garanties Optique (ODA)

| Garantie | Remboursement |
|----------|---------------|
| **Équipement complet** | 200€/an |
| **Supplément verres progressifs** | +50€ |
| **Lentilles** | Inclus dans le forfait |

Valable dans tous les opticiens.""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_oda"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "oda_dentaire": {
        "id": "oda_dentaire", "type": "answer", "label": "Dentaire ODA", "parent": "menu_oda",
        "answer": """## 🦷 Vos garanties Dentaire (ODA)

| Garantie | Remboursement |
|----------|---------------|
| **Soins courants** | 150% BR |
| **Prothèses** | 200% BR |
| **Implants** | 400€/implant (max 2/an) |

Demandez un devis pour les travaux importants.""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_oda"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "oda_consult": {
        "id": "oda_consult", "type": "answer", "label": "Consultations ODA", "parent": "menu_oda",
        "answer": """## 🩺 Vos garanties Consultations (ODA)

| Praticien | Remboursement |
|-----------|---------------|
| **Généraliste** | 130% BR |
| **Spécialiste** | 130% BR |

Pensez à déclarer votre médecin traitant.""",
        "options": [
            {"label": "🔙 Retour au menu", "next": "menu_oda"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "help_product": {
        "id": "help_product", "type": "clarification", "label": "Aide identification produit", "parent": "q_product",
        "question": """### 🔍 Comment identifier votre contrat ?

Vérifiez l'un de ces documents :
1. **Carte de tiers payant** - Le nom du contrat est indiqué
2. **Attestation d'affiliation** - Reçue à l'adhésion
3. **Bulletin de salaire** - Rubrique cotisations santé
4. **Espace personnel** - Rubrique "Mon contrat"

Avez-vous trouvé l'information ?""",
        "options": [
            {"label": "✅ J'ai trouvé : CCN 52", "next": "menu_ccn52"},
            {"label": "✅ J'ai trouvé : ODA", "next": "menu_oda"},
            {"label": "❌ Je n'ai pas trouvé", "next": "escalation"}
        ]
    },
    "simulation": {
        "id": "simulation", "type": "action", "label": "Simulation", "parent": "root",
        "question": "Quel type de simulation souhaitez-vous effectuer ?",
        "options": [
            {"label": "🏨 Simulation hospitalisation", "next": "sim_hospit"},
            {"label": "👓 Simulation optique", "next": "sim_optique"},
            {"label": "🦷 Simulation dentaire", "next": "sim_dentaire"},
            {"label": "🔙 Retour", "next": "root"}
        ]
    },
    "sim_hospit": {
        "id": "sim_hospit", "type": "answer", "label": "Simulation hospitalisation", "parent": "simulation",
        "answer": """## 💰 Simulation Hospitalisation

Pour estimer votre reste à charge, j'ai besoin de :
1. Le type d'hospitalisation (médicale/chirurgicale)
2. La durée estimée du séjour
3. Si vous souhaitez une chambre particulière

📱 **Utilisez notre simulateur en ligne** sur l'app mobile ou votre espace personnel pour un calcul précis.

En moyenne, avec votre contrat :
- **Chambre double** : Reste à charge ≈ 0€
- **Chambre particulière** : Reste à charge ≈ 20€/jour""",
        "options": [
            {"label": "🔙 Retour", "next": "simulation"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "sim_optique": {
        "id": "sim_optique", "type": "answer", "label": "Simulation optique", "parent": "simulation",
        "answer": """## 💰 Simulation Optique

**Exemple de remboursement CCN52 :**

| Élément | Prix opticien | SS | Mutuelle | Reste |
|---------|--------------|-----|----------|-------|
| Monture | 150€ | 3€ | 100€ | 47€ |
| Verre 1 | 200€ | 5€ | 150€ | 45€ |
| Verre 2 | 200€ | 5€ | 150€ | 45€ |
| **Total** | **550€** | 13€ | 400€ | **137€** |

💡 Avec un opticien partenaire, économisez jusqu'à 40% !""",
        "options": [
            {"label": "📍 Trouver un opticien partenaire", "next": "reseau_optique"},
            {"label": "🔙 Retour", "next": "simulation"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "sim_dentaire": {
        "id": "sim_dentaire", "type": "answer", "label": "Simulation dentaire", "parent": "simulation",
        "answer": """## 💰 Simulation Dentaire

**Exemple : Couronne céramo-métallique**

| | Montant |
|---|---------|
| Prix praticien | 500€ |
| Base SS | 120€ |
| Remboursement SS (70%) | 84€ |
| Remboursement mutuelle (200% BR) | 240€ |
| **Reste à charge** | **176€** |

💡 Avec le **100% Santé**, certaines prothèses sont intégralement remboursées !""",
        "options": [
            {"label": "📍 Trouver un dentiste partenaire", "next": "reseau_dentaire"},
            {"label": "🔙 Retour", "next": "simulation"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "faq": {
        "id": "faq", "type": "question", "label": "FAQ", "parent": "root",
        "question": "Voici les questions les plus fréquentes. Laquelle vous intéresse ?",
        "options": [
            {"label": "📄 Comment obtenir ma carte de tiers payant ?", "next": "faq_carte"},
            {"label": "💳 Comment me faire rembourser ?", "next": "faq_remboursement"},
            {"label": "📝 Comment modifier mon contrat ?", "next": "faq_modif"},
            {"label": "👨‍👩‍👧 Comment ajouter un ayant droit ?", "next": "faq_ayant_droit"},
            {"label": "🔙 Retour", "next": "root"}
        ]
    },
    "faq_carte": {
        "id": "faq_carte", "type": "answer", "label": "FAQ Carte TP", "parent": "faq",
        "answer": """## 📄 Votre carte de tiers payant

### Obtenir votre carte
- **Automatique** : Envoyée sous 15 jours après adhésion
- **Téléchargement** : Disponible sur votre espace personnel
- **App mobile** : Version dématérialisée toujours à jour

### En cas de perte
1. Connectez-vous à votre espace personnel
2. Rubrique "Ma carte de tiers payant"
3. Cliquez sur "Demander un duplicata"

🕐 Délai de réception : 5-7 jours ouvrés""",
        "options": [
            {"label": "Autre question", "next": "faq"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "faq_remboursement": {
        "id": "faq_remboursement", "type": "answer", "label": "FAQ Remboursement", "parent": "faq",
        "answer": """## 💳 Comment être remboursé ?

### Automatiquement (télétransmission)
La plupart de vos soins sont remboursés automatiquement en 48h grâce à la télétransmission avec la Sécurité Sociale.

### Envoi de factures (hors télétransmission)
1. **App mobile** : Prenez en photo votre facture
2. **Espace personnel** : Téléversez le document
3. **Courrier** : AGRICA Santé - TSA 10001 - 75001 Paris

### Délai de remboursement
- Télétransmission : 48h
- Envoi facture : 5-7 jours""",
        "options": [
            {"label": "Autre question", "next": "faq"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "faq_modif": {
        "id": "faq_modif", "type": "answer", "label": "FAQ Modification contrat", "parent": "faq",
        "answer": """## 📝 Modifier votre contrat

### Contrat collectif (employeur)
Contactez votre service RH pour :
- Changement de formule
- Ajout d'options
- Radiation

### Options individuelles
Connectez-vous à votre espace personnel ou contactez-nous pour :
- Surcomplémentaire
- Extension de garanties
- Portabilité des droits""",
        "options": [
            {"label": "📞 Contacter un conseiller", "next": "escalation"},
            {"label": "Autre question", "next": "faq"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "faq_ayant_droit": {
        "id": "faq_ayant_droit", "type": "answer", "label": "FAQ Ayant droit", "parent": "faq",
        "answer": """## 👨‍👩‍👧 Ajouter un ayant droit

### Qui peut être ayant droit ?
- Conjoint(e) / Partenaire PACS / Concubin(e)
- Enfants < 26 ans (ou sans limite si handicap)

### Documents nécessaires
- Livret de famille ou acte de naissance
- Attestation de droits Sécurité Sociale

### Comment faire ?
1. Espace personnel > "Mes ayants droit"
2. Cliquez sur "Ajouter"
3. Téléversez les justificatifs

🕐 Prise en compte sous 5 jours ouvrés""",
        "options": [
            {"label": "Autre question", "next": "faq"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    },
    "escalation": {
        "id": "escalation", "type": "escalation", "label": "Contact conseiller", "parent": None,
        "answer": """## 📞 Contacter un conseiller

### Par téléphone
**01 71 21 00 00**
Lundi - Vendredi : 8h30 - 18h00

### Par email
**contact@agrica.fr**
Réponse sous 48h ouvrées

### Par chat
Un conseiller est disponible sur votre espace personnel.

### En agence
Trouvez l'agence la plus proche sur **agrica.fr/agences**

---
Un conseiller reviendra vers vous très rapidement ! 😊""",
        "options": [
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "reseau_optique": {
        "id": "reseau_optique", "type": "answer", "label": "Réseau opticiens", "parent": None,
        "answer": """## 📍 Réseau Opticiens Partenaires

Bénéficiez de **tarifs négociés** et d'un **tiers payant intégral** chez nos partenaires.

### Comment trouver un opticien ?
1. App mobile > "Trouver un pro de santé"
2. Site web > agrica.fr/reseau
3. Appeler le 01 71 21 00 00

### Avantages réseau
- ✅ Tiers payant intégral
- ✅ -20% sur les montures
- ✅ Garantie casse 2 ans offerte""",
        "options": [
            {"label": "🔙 Retour", "next": "root"}
        ]
    },
    "reseau_dentaire": {
        "id": "reseau_dentaire", "type": "answer", "label": "Réseau dentistes", "parent": None,
        "answer": """## 📍 Réseau Dentistes Partenaires

Bénéficiez de **tarifs maîtrisés** et d'un **reste à charge réduit**.

### Avantages réseau
- ✅ Devis transparents
- ✅ Tarifs négociés sur les prothèses
- ✅ Tiers payant

### Trouver un dentiste
Consultez l'annuaire sur l'app mobile ou sur agrica.fr/reseau""",
        "options": [
            {"label": "🔙 Retour", "next": "root"}
        ]
    },
    "cat_hospit": {
        "id": "cat_hospit", "type": "question", "label": "Catégorie hospitalisation", "parent": "q_category",
        "question": "Pour l'hospitalisation, quel est votre contrat ?",
        "options": [
            {"label": "CCN 52", "next": "ccn52_hospit"},
            {"label": "ODA", "next": "oda_hospit"},
            {"label": "Je ne sais pas", "next": "help_product"}
        ]
    },
    "cat_optique": {
        "id": "cat_optique", "type": "question", "label": "Catégorie optique", "parent": "q_category",
        "question": "Pour l'optique, quel est votre contrat ?",
        "options": [
            {"label": "CCN 52", "next": "ccn52_optique"},
            {"label": "ODA", "next": "oda_optique"},
            {"label": "Je ne sais pas", "next": "help_product"}
        ]
    },
    "cat_dentaire": {
        "id": "cat_dentaire", "type": "question", "label": "Catégorie dentaire", "parent": "q_category",
        "question": "Pour le dentaire, quel est votre contrat ?",
        "options": [
            {"label": "CCN 52", "next": "ccn52_dentaire"},
            {"label": "ODA", "next": "oda_dentaire"},
            {"label": "Je ne sais pas", "next": "help_product"}
        ]
    },
    "cat_consult": {
        "id": "cat_consult", "type": "question", "label": "Catégorie consultations", "parent": "q_category",
        "question": "Pour les consultations, quel est votre contrat ?",
        "options": [
            {"label": "CCN 52", "next": "ccn52_consult"},
            {"label": "ODA", "next": "oda_consult"},
            {"label": "Je ne sais pas", "next": "help_product"}
        ]
    },
    "cat_pharma": {
        "id": "cat_pharma", "type": "answer", "label": "Pharmacie", "parent": "q_category",
        "answer": """## 💊 Remboursement Pharmacie

Les médicaments sur ordonnance sont remboursés à **100% de la base Sécurité Sociale**.

### Bon à savoir
- Le tiers payant est automatique en pharmacie
- Les médicaments non remboursés par la SS ne sont pas pris en charge
- L'automédication n'est pas remboursée""",
        "options": [
            {"label": "🔙 Retour", "next": "q_category"},
            {"label": "🏠 Accueil", "next": "root"}
        ]
    }
}


# =============================================================================
# GÉNÉRATION DE LA VISUALISATION
# =============================================================================

def generate_visualization():
    """Génère la page HTML de visualisation"""
    
    # Préparer les nœuds pour vis.js
    colors = {
        "product": "#e74c3c",
        "category": "#3498db", 
        "guarantee": "#2ecc71",
        "exclusion": "#e67e22",
        "condition": "#9b59b6",
    }
    
    vis_nodes = []
    for n in KG_NODES:
        vis_nodes.append({
            "id": n["node_id"],
            "label": n["label"][:25] + ("..." if len(n["label"]) > 25 else ""),
            "title": f"<b>{n['label']}</b><br>Type: {n['node_type']}<br><pre>{json.dumps(n.get('properties', {}), indent=2, ensure_ascii=False)}</pre>",
            "color": colors.get(n["node_type"], "#95a5a6"),
            "group": n["node_type"],
            "shape": "dot" if n["node_type"] != "product" else "diamond",
            "size": 30 if n["node_type"] == "product" else 20
        })
    
    vis_edges = []
    for e in KG_EDGES:
        vis_edges.append({
            "from": e["source"],
            "to": e["target"],
            "label": e["relation"],
            "arrows": "to",
            "color": {"color": "#999", "highlight": "#3498db"}
        })
    
    html = f'''<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🏦 AGRICA - Visualisation KG & Chatbot</title>
    <script src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    <style>
        :root {{
            --primary: #2c5e1a;
            --secondary: #4a8c2a;
            --accent: #8bc34a;
        }}
        body {{ 
            font-family: 'Segoe UI', system-ui, sans-serif; 
            background: linear-gradient(135deg, #f5f7fa 0%, #e4e8eb 100%);
            min-height: 100vh;
        }}
        .header {{ 
            background: linear-gradient(135deg, var(--primary), var(--secondary)); 
            color: white; 
            padding: 25px 20px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.15);
        }}
        .header h1 {{ font-weight: 700; margin: 0; }}
        .header p {{ opacity: 0.9; margin: 5px 0 0 0; }}
        .graph-container {{ 
            height: 550px; 
            border: none;
            background: white; 
            border-radius: 12px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.08);
        }}
        .card {{ 
            border: none;
            border-radius: 12px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.08);
            transition: transform 0.2s, box-shadow 0.2s;
        }}
        .card:hover {{ transform: translateY(-2px); box-shadow: 0 6px 20px rgba(0,0,0,0.12); }}
        .stats-card {{ text-align: center; padding: 25px 15px; }}
        .stats-number {{ 
            font-size: 2.8em; 
            font-weight: 700; 
            background: linear-gradient(135deg, var(--primary), var(--secondary));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        .stats-label {{ color: #666; font-size: 0.9em; margin-top: 5px; }}
        .nav-tabs {{ border-bottom: 2px solid #dee2e6; }}
        .nav-tabs .nav-link {{ 
            border: none; 
            color: #666; 
            font-weight: 500;
            padding: 15px 25px;
            transition: all 0.3s;
        }}
        .nav-tabs .nav-link:hover {{ color: var(--primary); background: rgba(44,94,26,0.05); }}
        .nav-tabs .nav-link.active {{ 
            color: var(--primary); 
            border-bottom: 3px solid var(--primary);
            background: transparent;
        }}
        .tab-content {{ padding: 25px; background: white; border-radius: 0 0 12px 12px; }}
        
        /* Chat Styles */
        .chat-container {{ 
            max-width: 700px; 
            margin: 0 auto;
            background: #f8f9fa;
            border-radius: 16px;
            padding: 20px;
        }}
        .chat-messages {{ 
            max-height: 400px; 
            overflow-y: auto;
            padding-right: 10px;
        }}
        .chat-bubble {{ 
            padding: 18px 22px; 
            margin: 12px 0; 
            border-radius: 18px;
            max-width: 90%;
            animation: fadeIn 0.3s ease;
        }}
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(10px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        .bot-bubble {{ 
            background: linear-gradient(135deg, var(--primary), var(--secondary));
            color: white; 
            border-bottom-left-radius: 4px;
            box-shadow: 0 3px 12px rgba(44,94,26,0.2);
        }}
        .bot-bubble h2, .bot-bubble h3 {{ color: white; border-bottom: 1px solid rgba(255,255,255,0.3); padding-bottom: 8px; }}
        .bot-bubble table {{ background: rgba(255,255,255,0.1); border-radius: 8px; }}
        .bot-bubble th, .bot-bubble td {{ border-color: rgba(255,255,255,0.2) !important; padding: 8px 12px; }}
        .bot-bubble th {{ background: rgba(255,255,255,0.15); }}
        .bot-bubble code {{ background: rgba(255,255,255,0.2); color: #fff; padding: 2px 6px; border-radius: 4px; }}
        .chat-options {{ margin-top: 15px; }}
        .option-btn {{ 
            display: block; 
            width: 100%; 
            text-align: left; 
            margin: 8px 0; 
            padding: 14px 20px;
            border: 2px solid var(--primary);
            border-radius: 25px;
            background: white;
            color: var(--primary);
            font-weight: 500;
            cursor: pointer;
            transition: all 0.3s;
        }}
        .option-btn:hover {{ 
            background: var(--primary);
            color: white;
            transform: translateX(5px);
            box-shadow: 0 4px 12px rgba(44,94,26,0.3);
        }}
        
        /* Legend */
        .legend {{ display: flex; flex-wrap: wrap; gap: 15px; padding: 15px; background: #f8f9fa; border-radius: 8px; }}
        .legend-item {{ display: flex; align-items: center; }}
        .legend-color {{ width: 16px; height: 16px; border-radius: 50%; margin-right: 8px; }}
        
        /* DT Structure */
        .dt-node {{ 
            padding: 12px 16px; 
            margin: 8px 0; 
            border-radius: 8px; 
            border-left: 4px solid;
            background: white;
            transition: all 0.2s;
        }}
        .dt-node:hover {{ box-shadow: 0 2px 8px rgba(0,0,0,0.1); }}
        .dt-root {{ border-color: #e74c3c; }}
        .dt-question {{ border-color: #3498db; }}
        .dt-answer {{ border-color: #2ecc71; }}
        .dt-action {{ border-color: #f39c12; }}
        .dt-escalation {{ border-color: #e67e22; }}
        .dt-clarification {{ border-color: #9b59b6; }}
        
        /* Scrollbar */
        ::-webkit-scrollbar {{ width: 6px; }}
        ::-webkit-scrollbar-track {{ background: #f1f1f1; border-radius: 3px; }}
        ::-webkit-scrollbar-thumb {{ background: #ccc; border-radius: 3px; }}
        ::-webkit-scrollbar-thumb:hover {{ background: #aaa; }}
    </style>
</head>
<body>
    <div class="header text-center">
        <h1><i class="fas fa-seedling"></i> AGRICA - Conseiller Virtuel</h1>
        <p>Visualisation du Knowledge Graph et de l'Arbre de Décision</p>
    </div>
    
    <div class="container-fluid py-4">
        <!-- Stats Row -->
        <div class="row g-3 mb-4">
            <div class="col-6 col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(KG_NODES)}</div>
                    <div class="stats-label"><i class="fas fa-circle-nodes"></i> Nœuds KG</div>
                </div>
            </div>
            <div class="col-6 col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(KG_EDGES)}</div>
                    <div class="stats-label"><i class="fas fa-link"></i> Relations</div>
                </div>
            </div>
            <div class="col-6 col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">{len(DT_TREE)}</div>
                    <div class="stats-label"><i class="fas fa-sitemap"></i> Nœuds DT</div>
                </div>
            </div>
            <div class="col-6 col-md-3">
                <div class="card stats-card">
                    <div class="stats-number">2</div>
                    <div class="stats-label"><i class="fas fa-file-contract"></i> Produits</div>
                </div>
            </div>
        </div>
        
        <!-- Main Tabs -->
        <div class="card">
            <ul class="nav nav-tabs px-3 pt-2" id="mainTabs">
                <li class="nav-item">
                    <button class="nav-link active" data-bs-toggle="tab" data-bs-target="#chat-tab">
                        <i class="fas fa-comments"></i> Chatbot Demo
                    </button>
                </li>
                <li class="nav-item">
                    <button class="nav-link" data-bs-toggle="tab" data-bs-target="#kg-tab">
                        <i class="fas fa-project-diagram"></i> Knowledge Graph
                    </button>
                </li>
                <li class="nav-item">
                    <button class="nav-link" data-bs-toggle="tab" data-bs-target="#dt-tab">
                        <i class="fas fa-sitemap"></i> Decision Tree
                    </button>
                </li>
            </ul>
            
            <div class="tab-content">
                <!-- Chat Tab -->
                <div class="tab-pane fade show active" id="chat-tab">
                    <div class="chat-container">
                        <div class="text-center mb-4">
                            <img src="https://www.agrica.com/assets/img/logo-agrica.svg" alt="AGRICA" style="height: 40px;" onerror="this.style.display='none'">
                            <h5 class="mt-2"><i class="fas fa-robot"></i> Testez le conseiller virtuel</h5>
                        </div>
                        <div id="chat-messages" class="chat-messages"></div>
                        <div id="chat-options" class="chat-options"></div>
                        <div class="text-center mt-3">
                            <button class="btn btn-outline-secondary btn-sm" onclick="resetChat()">
                                <i class="fas fa-redo"></i> Recommencer
                            </button>
                        </div>
                    </div>
                </div>
                
                <!-- KG Tab -->
                <div class="tab-pane fade" id="kg-tab">
                    <div class="legend mb-3">
                        <div class="legend-item"><span class="legend-color" style="background:#e74c3c"></span> Produit</div>
                        <div class="legend-item"><span class="legend-color" style="background:#3498db"></span> Catégorie</div>
                        <div class="legend-item"><span class="legend-color" style="background:#2ecc71"></span> Garantie</div>
                        <div class="legend-item"><span class="legend-color" style="background:#e67e22"></span> Exclusion</div>
                        <div class="legend-item"><span class="legend-color" style="background:#9b59b6"></span> Condition</div>
                    </div>
                    <div id="kg-graph" class="graph-container"></div>
                    <div class="mt-3">
                        <button class="btn btn-primary btn-sm" onclick="resetKGView()"><i class="fas fa-expand"></i> Réinitialiser</button>
                        <button class="btn btn-secondary btn-sm" onclick="togglePhysics()"><i class="fas fa-atom"></i> Toggle Physics</button>
                        <button class="btn btn-info btn-sm" onclick="filterNodes('guarantee')"><i class="fas fa-filter"></i> Garanties</button>
                        <button class="btn btn-info btn-sm" onclick="filterNodes('all')"><i class="fas fa-layer-group"></i> Tout</button>
                    </div>
                </div>
                
                <!-- DT Tab -->
                <div class="tab-pane fade" id="dt-tab">
                    <div class="row">
                        <div class="col-lg-5">
                            <h5><i class="fas fa-list-tree"></i> Structure</h5>
                            <div id="dt-structure" style="max-height: 500px; overflow-y: auto;"></div>
                        </div>
                        <div class="col-lg-7">
                            <h5><i class="fas fa-diagram-project"></i> Graphe</h5>
                            <div id="dt-graph" class="graph-container"></div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        
        <footer class="text-center mt-4 text-muted">
            <small>Généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')} | AGRICA Conseiller Virtuel v2.0</small>
        </footer>
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    <script>
        // Data
        const kgNodes = {json.dumps(vis_nodes, ensure_ascii=False)};
        const kgEdges = {json.dumps(vis_edges, ensure_ascii=False)};
        const dtTree = {json.dumps(DT_TREE, ensure_ascii=False)};
        
        // KG Network
        let kgNetwork = null;
        let physicsEnabled = true;
        let allNodes = null;
        let allEdges = null;
        
        function initKG() {{
            const container = document.getElementById('kg-graph');
            allNodes = new vis.DataSet(kgNodes);
            allEdges = new vis.DataSet(kgEdges);
            const data = {{ nodes: allNodes, edges: allEdges }};
            const options = {{
                nodes: {{
                    font: {{ size: 11, color: '#333' }},
                    borderWidth: 2,
                    shadow: true
                }},
                edges: {{
                    font: {{ size: 9, align: 'middle', color: '#666' }},
                    smooth: {{ type: 'continuous' }},
                    width: 1.5
                }},
                physics: {{
                    stabilization: {{ iterations: 150 }},
                    barnesHut: {{ gravitationalConstant: -3000, springLength: 150 }}
                }},
                interaction: {{ 
                    hover: true, 
                    tooltipDelay: 50,
                    navigationButtons: true,
                    keyboard: true
                }}
            }};
            kgNetwork = new vis.Network(container, data, options);
            
            kgNetwork.on('click', function(params) {{
                if (params.nodes.length > 0) {{
                    const nodeId = params.nodes[0];
                    const node = allNodes.get(nodeId);
                    console.log('Selected:', node);
                }}
            }});
        }}
        
        function resetKGView() {{ kgNetwork.fit(); }}
        function togglePhysics() {{
            physicsEnabled = !physicsEnabled;
            kgNetwork.setOptions({{ physics: physicsEnabled }});
        }}
        
        function filterNodes(type) {{
            if (type === 'all') {{
                allNodes.forEach(n => allNodes.update({{id: n.id, hidden: false}}));
            }} else {{
                allNodes.forEach(n => {{
                    allNodes.update({{id: n.id, hidden: n.group !== type}});
                }});
            }}
        }}
        
        // DT Network
        function initDT() {{
            const nodes = [];
            const edges = [];
            const colors = {{
                root: '#e74c3c', question: '#3498db', answer: '#2ecc71',
                action: '#f39c12', clarification: '#9b59b6', escalation: '#e67e22'
            }};
            
            Object.values(dtTree).forEach(n => {{
                nodes.push({{
                    id: n.id,
                    label: n.label.substring(0, 20),
                    color: colors[n.type] || '#95a5a6',
                    title: n.question || n.answer || n.label,
                    shape: n.type === 'root' ? 'diamond' : 'box'
                }});
                if (n.parent) edges.push({{ from: n.parent, to: n.id, arrows: 'to' }});
            }});
            
            const container = document.getElementById('dt-graph');
            new vis.Network(container, {{
                nodes: new vis.DataSet(nodes),
                edges: new vis.DataSet(edges)
            }}, {{
                layout: {{ hierarchical: {{ direction: 'UD', sortMethod: 'directed', levelSeparation: 80 }} }},
                nodes: {{ shape: 'box', font: {{ size: 10 }}, margin: 8 }},
                edges: {{ smooth: true }}
            }});
            
            renderDTStructure();
        }}
        
        function renderDTStructure() {{
            const container = document.getElementById('dt-structure');
            let html = '';
            
            function renderNode(node, depth = 0) {{
                const indent = depth * 20;
                const icon = {{root: '🏠', question: '❓', answer: '✅', action: '⚡', escalation: '📞', clarification: '💡'}}[node.type] || '📌';
                html += '<div class="dt-node dt-' + node.type + '" style="margin-left:' + indent + 'px">';
                html += '<strong>' + icon + ' ' + node.label + '</strong>';
                if (node.options) html += ' <small class="text-muted">(' + node.options.length + ' options)</small>';
                html += '</div>';
                
                const children = Object.values(dtTree).filter(n => n.parent === node.id);
                children.forEach(c => renderNode(c, depth + 1));
            }}
            
            const roots = Object.values(dtTree).filter(n => !n.parent || n.id === 'root');
            roots.forEach(r => renderNode(r));
            container.innerHTML = html;
        }}
        
        // Chat
        let currentNode = 'root';
        let chatHistory = [];
        
        function initChat() {{
            currentNode = 'root';
            chatHistory = [];
            renderChat();
        }}
        
        function renderChat() {{
            const node = dtTree[currentNode];
            if (!node) return;
            
            const messagesDiv = document.getElementById('chat-messages');
            const optionsDiv = document.getElementById('chat-options');
            
            let content = node.question || node.answer || '';
            let msgHtml = '<div class="chat-bubble bot-bubble">' + marked.parse(content) + '</div>';
            messagesDiv.innerHTML = msgHtml;
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
            
            let optHtml = '';
            if (node.options && node.options.length) {{
                node.options.forEach(o => {{
                    optHtml += '<button class="option-btn" onclick="selectOption(\\'' + o.next + '\\')">' + o.label + '</button>';
                }});
            }}
            optionsDiv.innerHTML = optHtml;
        }}
        
        function selectOption(nextId) {{
            chatHistory.push(currentNode);
            currentNode = nextId;
            renderChat();
        }}
        
        function resetChat() {{ initChat(); }}
        
        // Init on load
        document.addEventListener('DOMContentLoaded', () => {{
            initKG();
            initDT();
            initChat();
        }});
        
        document.querySelectorAll('[data-bs-toggle="tab"]').forEach(tab => {{
            tab.addEventListener('shown.bs.tab', () => {{ if (kgNetwork) kgNetwork.fit(); }});
        }});
    </script>
</body>
</html>'''
    
    return html


def main():
    print("\n" + "🤖" * 30)
    print("   AGRICA - Génération Visualisation KG & DT")
    print("🤖" * 30)
    
    # Générer le HTML
    html = generate_visualization()
    
    # Sauvegarder
    output_path = Path(__file__).parent.parent / "visualization.html"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    
    print(f"\n✅ Visualisation générée: {output_path}")
    print(f"📊 Knowledge Graph: {len(KG_NODES)} nœuds, {len(KG_EDGES)} relations")
    print(f"🌳 Decision Tree: {len(DT_TREE)} nœuds")
    
    # Ouvrir dans le navigateur
    print("\n🌐 Ouverture dans le navigateur...")
    webbrowser.open(f"file://{output_path}")
    
    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
