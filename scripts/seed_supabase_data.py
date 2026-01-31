#!/usr/bin/env python3
"""
Script de seed pour insérer les données de test dans Supabase
==============================================================
Utilise la clé service_role pour bypasser RLS

Usage:
    python scripts/seed_supabase_data.py
"""

import os
import sys
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Ajouter le dossier parent au path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

# =============================================================================
# Configuration avec SERVICE ROLE KEY (bypass RLS)
# =============================================================================

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
    print("❌ SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY requis dans .env")
    sys.exit(1)

print(f"🔗 Connexion à Supabase: {SUPABASE_URL}")
print(f"🔑 Utilisation de la clé SERVICE_ROLE (bypass RLS)")

supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# =============================================================================
# Données de test
# =============================================================================

# Organisation existante ou à créer
ORG_ID = None  # Sera récupéré ou créé

# Knowledge Graph - Nœuds
KG_NODES = [
    # Produits
    {"id": "prod_ccn52", "type": "Produit", "name": "CCN 52", "properties": {"description": "Convention Collective Nationale 52 - Agriculture", "famille": "Prévoyance et Santé", "secteur": "Agriculture"}},
    {"id": "prod_oda", "type": "Produit", "name": "ODA Santé", "properties": {"description": "Offre D'Assurance Santé CCPMA", "famille": "Santé", "formules": ["AM", "HAM"]}},
    {"id": "prod_ref125", "type": "Produit", "name": "Réf125 Prévoyance", "properties": {"description": "Barème Prévoyance Santé Retraite Supplémentaire", "type": "Barème"}},
    
    # Garanties CCN52
    {"id": "gar_deces", "type": "Garantie", "name": "Décès", "properties": {"description": "Capital décès toutes causes", "categorie": "Prévoyance"}},
    {"id": "gar_iad", "type": "Garantie", "name": "IAD", "properties": {"description": "Invalidité Absolue et Définitive", "categorie": "Prévoyance"}},
    {"id": "gar_incapacite", "type": "Garantie", "name": "Incapacité Temporaire", "properties": {"description": "Indemnités journalières en cas d'arrêt de travail", "categorie": "Prévoyance"}},
    {"id": "gar_invalidite", "type": "Garantie", "name": "Invalidité", "properties": {"description": "Rente d'invalidité", "categorie": "Prévoyance"}},
    {"id": "gar_rente_educ", "type": "Garantie", "name": "Rente Éducation", "properties": {"description": "Rente pour les enfants à charge", "categorie": "Prévoyance"}},
    
    # Garanties ODA Santé
    {"id": "gar_hospi", "type": "Garantie", "name": "Hospitalisation", "properties": {"description": "Frais d'hospitalisation médicale et chirurgicale", "categorie": "Santé"}},
    {"id": "gar_optique", "type": "Garantie", "name": "Optique", "properties": {"description": "Montures et verres correcteurs", "categorie": "Santé"}},
    {"id": "gar_dentaire", "type": "Garantie", "name": "Dentaire", "properties": {"description": "Soins et prothèses dentaires", "categorie": "Santé"}},
    {"id": "gar_consult", "type": "Garantie", "name": "Consultations", "properties": {"description": "Consultations et visites médecins", "categorie": "Santé"}},
    {"id": "gar_pharma", "type": "Garantie", "name": "Pharmacie", "properties": {"description": "Médicaments remboursés", "categorie": "Santé"}},
    
    # Formules ODA
    {"id": "formule_am", "type": "Formule", "name": "AM - Adhésion Minimale", "properties": {"niveau": "Base", "description": "Formule d'adhésion minimale"}},
    {"id": "formule_ham", "type": "Formule", "name": "HAM - Hors Adhésion Minimale", "properties": {"niveau": "Étendue", "description": "Formule hors adhésion minimale avec garanties étendues"}},
    
    # Taux et cotisations
    {"id": "taux_ta", "type": "Taux", "name": "Tranche A", "properties": {"plafond": "1 PSS", "description": "Salaire jusqu'au plafond SS"}},
    {"id": "taux_tb", "type": "Taux", "name": "Tranche B", "properties": {"plafond": "4 PSS", "description": "Salaire entre 1 et 4 PSS"}},
    {"id": "taux_tc", "type": "Taux", "name": "Tranche C", "properties": {"plafond": "8 PSS", "description": "Salaire entre 4 et 8 PSS"}},
    
    # Populations
    {"id": "pop_cadres", "type": "Population", "name": "Cadres", "properties": {"description": "Personnel cadre et assimilé"}},
    {"id": "pop_noncadres", "type": "Population", "name": "Non-Cadres", "properties": {"description": "Personnel non cadre"}},
    {"id": "pop_agricole", "type": "Population", "name": "Salariés Agricoles", "properties": {"secteur": "Agriculture"}},
    
    # Bénéficiaires
    {"id": "benef_assure", "type": "Bénéficiaire", "name": "Assuré", "properties": {"description": "Titulaire du contrat"}},
    {"id": "benef_conjoint", "type": "Bénéficiaire", "name": "Conjoint", "properties": {"description": "Conjoint, concubin, partenaire PACS"}},
    {"id": "benef_enfants", "type": "Bénéficiaire", "name": "Enfants", "properties": {"description": "Enfants à charge", "age_limite": 26}},
    
    # Conditions
    {"id": "cond_anciennete", "type": "Condition", "name": "Ancienneté", "properties": {"description": "Conditions d'ancienneté pour bénéficier des garanties"}},
    {"id": "cond_carence", "type": "Condition", "name": "Délai de Carence", "properties": {"description": "Période avant prise en charge"}},
    {"id": "cond_franchise", "type": "Condition", "name": "Franchise", "properties": {"description": "Période de franchise avant indemnisation"}},
    
    # Documents
    {"id": "doc_cg_ccn52", "type": "Document", "name": "CG CCN52", "properties": {"type": "Conditions Générales", "reference": "Ref314"}},
    {"id": "doc_tg_ccn52", "type": "Document", "name": "TG CCN52", "properties": {"type": "Tableau de Garanties", "reference": "Ref131"}},
    {"id": "doc_ni_ccn52", "type": "Document", "name": "NI CCN52", "properties": {"type": "Notice d'Information", "reference": "Ref31"}},
    {"id": "doc_bareme_ref125", "type": "Document", "name": "Barème Ref125", "properties": {"type": "Barème de cotisations"}},
]

# Knowledge Graph - Relations
KG_EDGES = [
    # Produit -> Garanties
    {"source": "prod_ccn52", "target": "gar_deces", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_ccn52", "target": "gar_iad", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_ccn52", "target": "gar_incapacite", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_ccn52", "target": "gar_invalidite", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_ccn52", "target": "gar_rente_educ", "relation": "CONTIENT_GARANTIE"},
    
    {"source": "prod_oda", "target": "gar_hospi", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_oda", "target": "gar_optique", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_oda", "target": "gar_dentaire", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_oda", "target": "gar_consult", "relation": "CONTIENT_GARANTIE"},
    {"source": "prod_oda", "target": "gar_pharma", "relation": "CONTIENT_GARANTIE"},
    
    # Produit -> Formules
    {"source": "prod_oda", "target": "formule_am", "relation": "PROPOSE_FORMULE"},
    {"source": "prod_oda", "target": "formule_ham", "relation": "PROPOSE_FORMULE"},
    
    # Produit -> Taux
    {"source": "prod_ccn52", "target": "taux_ta", "relation": "APPLIQUE_TAUX"},
    {"source": "prod_ccn52", "target": "taux_tb", "relation": "APPLIQUE_TAUX"},
    {"source": "prod_ref125", "target": "taux_ta", "relation": "APPLIQUE_TAUX"},
    {"source": "prod_ref125", "target": "taux_tb", "relation": "APPLIQUE_TAUX"},
    {"source": "prod_ref125", "target": "taux_tc", "relation": "APPLIQUE_TAUX"},
    
    # Produit -> Populations
    {"source": "prod_ccn52", "target": "pop_cadres", "relation": "CIBLE_POPULATION"},
    {"source": "prod_ccn52", "target": "pop_noncadres", "relation": "CIBLE_POPULATION"},
    {"source": "prod_ccn52", "target": "pop_agricole", "relation": "CIBLE_POPULATION"},
    {"source": "prod_oda", "target": "pop_agricole", "relation": "CIBLE_POPULATION"},
    
    # Garanties -> Bénéficiaires
    {"source": "gar_deces", "target": "benef_conjoint", "relation": "BENEFICIE_A"},
    {"source": "gar_deces", "target": "benef_enfants", "relation": "BENEFICIE_A"},
    {"source": "gar_rente_educ", "target": "benef_enfants", "relation": "BENEFICIE_A"},
    {"source": "gar_hospi", "target": "benef_assure", "relation": "BENEFICIE_A"},
    {"source": "gar_hospi", "target": "benef_conjoint", "relation": "BENEFICIE_A"},
    {"source": "gar_hospi", "target": "benef_enfants", "relation": "BENEFICIE_A"},
    
    # Garanties -> Conditions
    {"source": "gar_incapacite", "target": "cond_carence", "relation": "SOUMIS_A"},
    {"source": "gar_incapacite", "target": "cond_franchise", "relation": "SOUMIS_A"},
    {"source": "gar_invalidite", "target": "cond_anciennete", "relation": "SOUMIS_A"},
    
    # Formules -> Garanties (niveaux)
    {"source": "formule_am", "target": "gar_hospi", "relation": "COUVRE", "properties": {"niveau": "100% BR"}},
    {"source": "formule_am", "target": "gar_optique", "relation": "COUVRE", "properties": {"niveau": "100€/an"}},
    {"source": "formule_ham", "target": "gar_hospi", "relation": "COUVRE", "properties": {"niveau": "200% BR"}},
    {"source": "formule_ham", "target": "gar_optique", "relation": "COUVRE", "properties": {"niveau": "200€/an"}},
    {"source": "formule_ham", "target": "gar_dentaire", "relation": "COUVRE", "properties": {"niveau": "150% BR"}},
    
    # Documents -> Produits
    {"source": "doc_cg_ccn52", "target": "prod_ccn52", "relation": "DOCUMENTE"},
    {"source": "doc_tg_ccn52", "target": "prod_ccn52", "relation": "DOCUMENTE"},
    {"source": "doc_ni_ccn52", "target": "prod_ccn52", "relation": "DOCUMENTE"},
    {"source": "doc_bareme_ref125", "target": "prod_ref125", "relation": "DOCUMENTE"},
    
    # Liens Ref125 -> CCN52
    {"source": "prod_ref125", "target": "prod_ccn52", "relation": "REFERENCE"},
    
    # Taux -> Populations
    {"source": "taux_ta", "target": "pop_cadres", "relation": "APPLICABLE_A"},
    {"source": "taux_ta", "target": "pop_noncadres", "relation": "APPLICABLE_A"},
    {"source": "taux_tb", "target": "pop_cadres", "relation": "APPLICABLE_A"},
    {"source": "taux_tc", "target": "pop_cadres", "relation": "APPLICABLE_A"},
]

# Decision Tree
DT_TREE = {
    "root": {
        "id": "root",
        "question": "# 👋 Bienvenue chez AGRICA !\n\nJe suis votre **conseiller virtuel** en assurance. Comment puis-je vous aider aujourd'hui ?",
        "options": [
            {"label": "📋 Je veux connaître mes garanties", "next": "garanties_type"},
            {"label": "💰 J'ai une question sur les cotisations", "next": "cotisations_menu"},
            {"label": "📝 Je souhaite faire une demande de remboursement", "next": "remboursement_menu"},
            {"label": "❓ Autre question", "next": "autre_question"}
        ]
    },
    "garanties_type": {
        "id": "garanties_type",
        "question": "## 📋 Vos Garanties\n\nQuel type de garantie souhaitez-vous consulter ?",
        "options": [
            {"label": "🏥 Santé (hospitalisation, optique, dentaire...)", "next": "garanties_sante"},
            {"label": "🛡️ Prévoyance (décès, invalidité, incapacité...)", "next": "garanties_prevoyance"},
            {"label": "👨‍👩‍👧‍👦 Garanties pour ma famille", "next": "garanties_famille"},
            {"label": "⬅️ Retour", "next": "root"}
        ]
    },
    "garanties_sante": {
        "id": "garanties_sante",
        "question": "## 🏥 Garanties Santé\n\nChoisissez le domaine qui vous intéresse :",
        "options": [
            {"label": "🏨 Hospitalisation", "next": "detail_hospitalisation"},
            {"label": "👓 Optique", "next": "detail_optique"},
            {"label": "🦷 Dentaire", "next": "detail_dentaire"},
            {"label": "💊 Pharmacie et soins courants", "next": "detail_pharmacie"},
            {"label": "⬅️ Retour", "next": "garanties_type"}
        ]
    },
    "detail_hospitalisation": {
        "id": "detail_hospitalisation",
        "answer": "## 🏨 Garantie Hospitalisation\n\n### Couverture selon votre formule :\n\n| Prestation | Formule AM | Formule HAM |\n|------------|------------|-------------|\n| Frais de séjour | 100% BR | 200% BR |\n| Honoraires chirurgicaux | 150% BR | 300% BR |\n| Chambre particulière | 50€/jour | 80€/jour |\n| Forfait hospitalier | 100% | 100% |\n\n**💡 Bon à savoir :**\n- Pas de délai de carence pour l'hospitalisation d'urgence\n- Prise en charge directe possible avec notre réseau de soins\n- Accompagnant pris en charge pour les enfants < 16 ans",
        "options": [
            {"label": "📄 Voir les conditions détaillées", "next": "conditions_hospi"},
            {"label": "🔙 Autres garanties santé", "next": "garanties_sante"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_optique": {
        "id": "detail_optique",
        "answer": "## 👓 Garantie Optique\n\n### Couverture selon votre formule :\n\n| Équipement | Formule AM | Formule HAM |\n|------------|------------|-------------|\n| Monture | 100€ | 150€ |\n| Verres simples | 60€/verre | 100€/verre |\n| Verres progressifs | 150€/verre | 250€/verre |\n| Lentilles | 100€/an | 200€/an |\n\n**📅 Renouvellement :**\n- Tous les 2 ans (1 an si évolution de la vue)\n- Annuel pour les enfants < 16 ans",
        "options": [
            {"label": "🔙 Autres garanties santé", "next": "garanties_sante"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_dentaire": {
        "id": "detail_dentaire",
        "answer": "## 🦷 Garantie Dentaire\n\n### Couverture selon votre formule :\n\n| Soin | Formule AM | Formule HAM |\n|------|------------|-------------|\n| Soins conservateurs | 100% BR | 125% BR |\n| Prothèses dentaires | 125% BR | 200% BR |\n| Orthodontie (-16 ans) | 150€/semestre | 300€/semestre |\n| Implants | Non couvert | 400€/implant |\n\n**💡 Conseils :**\n- Pensez au 100% Santé pour les prothèses sans reste à charge",
        "options": [
            {"label": "🔙 Autres garanties santé", "next": "garanties_sante"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_pharmacie": {
        "id": "detail_pharmacie",
        "answer": "## 💊 Pharmacie et Soins Courants\n\n### Couverture :\n\n| Type | Remboursement |\n|------|---------------|\n| Médicaments vignette blanche | 100% BR |\n| Médicaments vignette bleue | 100% BR |\n| Consultations généralistes | 100% BR |\n| Consultations spécialistes | 150% BR |\n| Analyses et examens | 100% BR |",
        "options": [
            {"label": "🔙 Autres garanties santé", "next": "garanties_sante"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "garanties_prevoyance": {
        "id": "garanties_prevoyance",
        "question": "## 🛡️ Garanties Prévoyance\n\nQuelle garantie souhaitez-vous consulter ?",
        "options": [
            {"label": "⚰️ Garantie Décès", "next": "detail_deces"},
            {"label": "🏥 Incapacité de travail", "next": "detail_incapacite"},
            {"label": "♿ Invalidité", "next": "detail_invalidite"},
            {"label": "👶 Rente éducation", "next": "detail_rente_educ"},
            {"label": "⬅️ Retour", "next": "garanties_type"}
        ]
    },
    "detail_deces": {
        "id": "detail_deces",
        "answer": "## ⚰️ Garantie Décès\n\n### Capital décès selon statut :\n\n| Statut | Capital TA | Capital TB |\n|--------|------------|------------|\n| Non-Cadres | 100% RASS | - |\n| Cadres | 300% RASS | 300% RASS |\n\n### Majorations :\n- +50% par enfant à charge\n- Doublement en cas d'accident\n- IAD (Invalidité Absolue et Définitive) = versement anticipé\n\n**Bénéficiaires :**\n1. Conjoint ou partenaire PACS\n2. À défaut, enfants à parts égales\n3. À défaut, ascendants",
        "options": [
            {"label": "🔙 Autres garanties prévoyance", "next": "garanties_prevoyance"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_incapacite": {
        "id": "detail_incapacite",
        "answer": "## 🏥 Incapacité Temporaire de Travail\n\n### Indemnités journalières :\n\n| Tranche | Maintien salaire | Après franchise |\n|---------|------------------|------------------|\n| TA | 90% puis 66,66% | Dès J1 (accident) ou J4 (maladie) |\n| TB | 90% puis 66,66% | Dès J1 (accident) ou J4 (maladie) |\n\n**⏱️ Franchise :**\n- Accident/Hospitalisation : Aucune\n- Maladie : 3 jours\n\n**📅 Durée maximale :** 1095 jours (3 ans)",
        "options": [
            {"label": "🔙 Autres garanties prévoyance", "next": "garanties_prevoyance"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_invalidite": {
        "id": "detail_invalidite",
        "answer": "## ♿ Garantie Invalidité\n\n### Rente d'invalidité :\n\n| Catégorie | Taux IP | Rente TA | Rente TB |\n|-----------|---------|----------|----------|\n| 1ère catégorie | 33-66% | 45% RASS | 45% RASS |\n| 2ème catégorie | 66-100% | 75% RASS | 75% RASS |\n| 3ème catégorie | 100% + assistance | 75% RASS + majoration | 75% RASS + majoration |\n\n**Conditions :**\n- Reconnaissance SS obligatoire\n- Versée jusqu'à la liquidation de la retraite",
        "options": [
            {"label": "🔙 Autres garanties prévoyance", "next": "garanties_prevoyance"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "detail_rente_educ": {
        "id": "detail_rente_educ",
        "answer": "## 👶 Rente Éducation\n\n### Montant par enfant :\n\n| Âge de l'enfant | Rente annuelle |\n|-----------------|----------------|\n| < 11 ans | 8% RASS |\n| 11-17 ans | 10% RASS |\n| 18-26 ans (études) | 15% RASS |\n\n**💡 Conditions :**\n- En cas de décès ou IAD du salarié\n- Versée jusqu'à 26 ans si poursuite d'études\n- Doublement si orphelin de père et mère",
        "options": [
            {"label": "🔙 Autres garanties prévoyance", "next": "garanties_prevoyance"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "garanties_famille": {
        "id": "garanties_famille",
        "answer": "## 👨‍👩‍👧‍👦 Garanties Famille\n\n### Bénéficiaires couverts :\n\n| Bénéficiaire | Santé | Prévoyance |\n|--------------|-------|------------|\n| Conjoint/Partenaire PACS | ✅ Oui | Capital décès |\n| Enfants < 26 ans | ✅ Oui | Rente éducation |\n| Ascendants | ❌ Non | Bénéficiaires 3ème rang |\n\n**📋 Conditions enfants :**\n- À charge fiscalement\n- Jusqu'à 26 ans si études\n- Sans limite si handicap",
        "options": [
            {"label": "⬅️ Retour", "next": "garanties_type"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "conditions_hospi": {
        "id": "conditions_hospi",
        "answer": "## 📄 Conditions Hospitalisation\n\n### Conditions de prise en charge :\n\n1. **Hospitalisation programmée :**\n   - Entente préalable recommandée\n   - Délai de réponse : 48h\n\n2. **Hospitalisation d'urgence :**\n   - Déclaration dans les 48h\n   - Prise en charge immédiate\n\n3. **Exclusions :**\n   - Chirurgie esthétique (hors reconstruction)\n   - Cures thermales (sauf prescription)",
        "options": [
            {"label": "🔙 Retour hospitalisation", "next": "detail_hospitalisation"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "cotisations_menu": {
        "id": "cotisations_menu",
        "question": "## 💰 Cotisations\n\nQue souhaitez-vous savoir sur vos cotisations ?",
        "options": [
            {"label": "📊 Voir mes taux de cotisation", "next": "cotisations_taux"},
            {"label": "💳 Modes de paiement", "next": "cotisations_paiement"},
            {"label": "📅 Échéances", "next": "cotisations_echeances"},
            {"label": "⬅️ Retour", "next": "root"}
        ]
    },
    "cotisations_taux": {
        "id": "cotisations_taux",
        "answer": "## 📊 Taux de Cotisation\n\n### Répartition employeur/salarié :\n\n| Garantie | Part Employeur | Part Salarié | Total |\n|----------|----------------|--------------|-------|\n| Prévoyance TA | 0.80% | 0.40% | 1.20% |\n| Prévoyance TB | 1.20% | 0.60% | 1.80% |\n| Santé (isolé) | 50% | 50% | ~80€/mois |\n| Santé (famille) | 50% | 50% | ~160€/mois |\n\n*TA = Tranche A (jusqu'au PSS)*\n*TB = Tranche B (de 1 à 4 PSS)*",
        "options": [
            {"label": "🔙 Retour cotisations", "next": "cotisations_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "cotisations_paiement": {
        "id": "cotisations_paiement",
        "answer": "## 💳 Modes de Paiement\n\n### Options disponibles :\n\n- **Prélèvement automatique** (recommandé)\n  - Mensuel ou trimestriel\n  - -2% sur cotisation annuelle\n\n- **Virement bancaire**\n  - RIB fourni sur demande\n\n- **Prélèvement sur salaire**\n  - Part salariale uniquement\n  - Géré par l'employeur",
        "options": [
            {"label": "🔙 Retour cotisations", "next": "cotisations_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "cotisations_echeances": {
        "id": "cotisations_echeances",
        "answer": "## 📅 Échéances de Cotisation\n\n### Calendrier :\n\n| Fréquence | Date de prélèvement |\n|-----------|---------------------|\n| Mensuelle | 5 du mois |\n| Trimestrielle | 5 janvier, avril, juillet, octobre |\n| Annuelle | 5 janvier |\n\n**⚠️ En cas d'impayé :**\n- Relance à J+15\n- Mise en demeure à J+30\n- Suspension garanties à J+45",
        "options": [
            {"label": "🔙 Retour cotisations", "next": "cotisations_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "remboursement_menu": {
        "id": "remboursement_menu",
        "question": "## 📝 Demande de Remboursement\n\nQue souhaitez-vous faire ?",
        "options": [
            {"label": "📤 Comment soumettre une demande", "next": "remboursement_comment"},
            {"label": "📋 Documents nécessaires", "next": "remboursement_docs"},
            {"label": "⏱️ Délais de remboursement", "next": "remboursement_delais"},
            {"label": "🔍 Suivre ma demande", "next": "remboursement_suivi"},
            {"label": "⬅️ Retour", "next": "root"}
        ]
    },
    "remboursement_comment": {
        "id": "remboursement_comment",
        "answer": "## 📤 Soumettre une Demande\n\n### 3 façons de soumettre :\n\n1. **Application mobile** (recommandé)\n   - Photo des justificatifs\n   - Suivi en temps réel\n\n2. **Espace adhérent web**\n   - Scan des documents\n   - Téléchargement factures\n\n3. **Courrier postal**\n   - AGRICA - Service Remboursements\n   - 21 rue de la Bienfaisance\n   - 75008 Paris",
        "options": [
            {"label": "📋 Documents nécessaires", "next": "remboursement_docs"},
            {"label": "🔙 Retour remboursement", "next": "remboursement_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "remboursement_docs": {
        "id": "remboursement_docs",
        "answer": "## 📋 Documents Nécessaires\n\n### Selon le type de soin :\n\n| Type | Documents requis |\n|------|------------------|\n| Soins courants | Décompte SS |\n| Hospitalisation | Facture + décompte SS |\n| Optique | Facture détaillée + ordonnance |\n| Dentaire | Devis + facture + décompte SS |\n| Prévoyance | Certificat médical + justificatifs |",
        "options": [
            {"label": "📤 Comment soumettre", "next": "remboursement_comment"},
            {"label": "🔙 Retour remboursement", "next": "remboursement_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "remboursement_delais": {
        "id": "remboursement_delais",
        "answer": "## ⏱️ Délais de Remboursement\n\n### Délais moyens :\n\n| Canal | Délai moyen |\n|-------|-------------|\n| Télétransmission (NOEMIE) | 48-72h |\n| Application/Web | 5-7 jours |\n| Courrier | 10-15 jours |\n\n**💡 Astuce :** Activez la télétransmission pour des remboursements automatiques !",
        "options": [
            {"label": "🔍 Suivre ma demande", "next": "remboursement_suivi"},
            {"label": "🔙 Retour remboursement", "next": "remboursement_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "remboursement_suivi": {
        "id": "remboursement_suivi",
        "answer": "## 🔍 Suivi de Demande\n\n### Comment suivre votre remboursement :\n\n1. **Espace adhérent**\n   - Rubrique \"Mes remboursements\"\n   - Historique complet\n\n2. **Application mobile**\n   - Notifications push\n   - Statut en temps réel\n\n3. **Service client**\n   - ☎️ 01 71 21 00 00\n   - Du lundi au vendredi, 8h30-18h00",
        "options": [
            {"label": "🔙 Retour remboursement", "next": "remboursement_menu"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "autre_question": {
        "id": "autre_question",
        "question": "## ❓ Autre Question\n\nQuel est le sujet de votre question ?",
        "options": [
            {"label": "📞 Contacter un conseiller", "next": "contact_conseiller"},
            {"label": "📄 Obtenir une attestation", "next": "attestation"},
            {"label": "🔄 Modifier mes informations", "next": "modifier_infos"},
            {"label": "⬅️ Retour", "next": "root"}
        ]
    },
    "contact_conseiller": {
        "id": "contact_conseiller",
        "answer": "## 📞 Contacter un Conseiller\n\n### Nos canaux de contact :\n\n| Canal | Coordonnées | Horaires |\n|-------|-------------|----------|\n| ☎️ Téléphone | 01 71 21 00 00 | Lun-Ven 8h30-18h |\n| 📧 Email | contact@agrica.com | Réponse sous 48h |\n| 💬 Chat | Espace adhérent | Lun-Ven 9h-17h |\n| 📍 Agence | Prendre RDV en ligne | Sur RDV |\n\n**🚨 Urgence sinistre :** 01 71 21 00 01 (24h/24)",
        "options": [
            {"label": "🔙 Retour", "next": "autre_question"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "attestation": {
        "id": "attestation",
        "answer": "## 📄 Obtenir une Attestation\n\n### Attestations disponibles :\n\n- **Attestation de droits** : Espace adhérent > Documents\n- **Attestation mutuelle** : Téléchargeable immédiatement\n- **Attestation fiscale** : Disponible en janvier (N-1)\n- **Carte de tiers payant** : Version numérique dans l'app\n\n**📱 Conseil :** Téléchargez l'app pour accès instantané !",
        "options": [
            {"label": "🔙 Retour", "next": "autre_question"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    },
    "modifier_infos": {
        "id": "modifier_infos",
        "answer": "## 🔄 Modifier mes Informations\n\n### Modifications possibles en ligne :\n\n✅ Adresse postale\n✅ Téléphone / Email\n✅ RIB pour remboursements\n✅ Bénéficiaires santé\n\n### Modifications nécessitant un justificatif :\n\n📋 Situation familiale (mariage, naissance)\n📋 Ajout/retrait bénéficiaire\n📋 Changement de formule\n\n**🔗 Accès :** Espace adhérent > Mon profil",
        "options": [
            {"label": "🔙 Retour", "next": "autre_question"},
            {"label": "🏠 Retour à l'accueil", "next": "root"}
        ]
    }
}

# Documents de test
DOCUMENTS = [
    {"filename": "202201_BAREME_CCN52_Ref125.pdf", "document_type": "Barème", "pipeline_status": "completed", "file_path": "/documents/ccn52/bareme_ref125.pdf"},
    {"filename": "202201_CG_CCN52_Ref314.pdf", "document_type": "Conditions Générales", "pipeline_status": "completed", "file_path": "/documents/ccn52/cg_ref314.pdf"},
    {"filename": "82470_ODA_TableauGaranties_AM.pdf", "document_type": "Tableau de Garanties", "pipeline_status": "completed", "file_path": "/documents/oda/tg_am.pdf"},
    {"filename": "82471_ODA_TableauGaranties_HAM.pdf", "document_type": "Tableau de Garanties", "pipeline_status": "completed", "file_path": "/documents/oda/tg_ham.pdf"},
]

# Garanties de test
GUARANTEES = [
    {"name": "Décès Toutes Causes", "type": "Prévoyance", "coverage_level": "300% RASS", "conditions": "Pas de délai de carence"},
    {"name": "Invalidité Absolue et Définitive", "type": "Prévoyance", "coverage_level": "300% RASS", "conditions": "Reconnaissance SS requise"},
    {"name": "Incapacité Temporaire", "type": "Prévoyance", "coverage_level": "90% puis 66.66%", "conditions": "Franchise 3 jours maladie"},
    {"name": "Hospitalisation", "type": "Santé", "coverage_level": "200% BR", "conditions": "Pas de délai de carence"},
    {"name": "Optique", "type": "Santé", "coverage_level": "200€/an", "conditions": "Renouvellement tous les 2 ans"},
    {"name": "Dentaire", "type": "Santé", "coverage_level": "150% BR", "conditions": "100% Santé applicable"},
]

# =============================================================================
# Fonctions d'insertion
# =============================================================================

def get_or_create_organization():
    """Récupère ou crée l'organisation de test"""
    global ORG_ID
    
    print("\n📁 Vérification de l'organisation...")
    
    # Chercher une organisation existante
    result = supabase.table("organizations").select("*").limit(1).execute()
    
    if result.data:
        ORG_ID = result.data[0]["id"]
        print(f"   ✅ Organisation existante trouvée: {result.data[0]['name']} (ID: {ORG_ID})")
        return result.data[0]
    
    # Créer une nouvelle organisation
    org_data = {
        "name": "AGRICA Demo",
        "slug": "agrica-demo",
        "description": "Organisation de démonstration AGRICA",
        "primary_color": "#2c5e1a",
        "conventions_collectives": ["CCN52", "ODA"],
        "is_active": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat()
    }
    
    result = supabase.table("organizations").insert(org_data).execute()
    ORG_ID = result.data[0]["id"]
    print(f"   ✅ Organisation créée: AGRICA Demo (ID: {ORG_ID})")
    return result.data[0]


def insert_kg_nodes():
    """Insère les nœuds du Knowledge Graph"""
    print("\n🔵 Insertion des nœuds KG...")
    
    # Supprimer les anciennes données
    supabase.table("kg_nodes").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    
    nodes_data = []
    for node in KG_NODES:
        nodes_data.append({
            "organization_id": ORG_ID,
            "node_id": node["id"],
            "node_type": node["type"].lower(),  # "produit", "garantie", etc.
            "label": node["name"],
            "description": node.get("properties", {}).get("description", ""),
            "properties": node.get("properties", {}),
            "source_document_id": None,
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        })
    
    result = supabase.table("kg_nodes").insert(nodes_data).execute()
    print(f"   ✅ {len(result.data)} nœuds KG insérés")
    return result.data


def insert_kg_edges():
    """Insère les relations du Knowledge Graph"""
    print("\n🔗 Insertion des relations KG...")
    
    # Supprimer les anciennes données
    supabase.table("kg_edges").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    
    edges_data = []
    for edge in KG_EDGES:
        edges_data.append({
            "organization_id": ORG_ID,
            "source_node_id": edge["source"],
            "target_node_id": edge["target"],
            "relation_type": edge["relation"].lower(),
            "properties": edge.get("properties", {}),
            "weight": 1.0,
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
    
    result = supabase.table("kg_edges").insert(edges_data).execute()
    print(f"   ✅ {len(result.data)} relations KG insérées")
    return result.data


def insert_decision_tree():
    """Insère les nœuds de l'arbre de décision"""
    print("\n🌳 Insertion de l'arbre de décision...")
    
    # Supprimer les anciennes données
    supabase.table("decision_tree_nodes").delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
    
    nodes_data = []
    for node_id, node in DT_TREE.items():
        node_type = "root" if node_id == "root" else ("question" if "question" in node else "answer")
        content = node.get("question") or node.get("answer", "")
        
        nodes_data.append({
            "organization_id": ORG_ID,
            "node_id": node_id,
            "parent_node_id": None,
            "node_type": node_type,
            "label": content[:300] if content else node_id,
            "description": content[:500] if len(content) > 300 else None,
            "question_text": node.get("question"),
            "answer_text": node.get("answer"),
            "priority": 0,
            "sort_order": 0,
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        })
    
    result = supabase.table("decision_tree_nodes").insert(nodes_data).execute()
    print(f"   ✅ {len(result.data)} nœuds DT insérés")
    return result.data


def insert_documents():
    """Insère les documents de test"""
    print("\n📄 Insertion des documents...")
    
    docs_data = []
    for doc in DOCUMENTS:
        docs_data.append({
            "organization_id": ORG_ID,
            "filename": doc["filename"],
            "file_path": doc["file_path"],
            "file_size": 1024000,  # 1MB fictif
            "mime_type": "application/pdf",
            "product_name": "CCN52" if "CCN52" in doc["filename"] else "ODA",
            "document_type": doc["document_type"].lower(),
            "insurer": "AGRICA",
            "convention_collective": "CCN52" if "CCN52" in doc["filename"] else "ODA",
            "status": doc["pipeline_status"],  # La colonne s'appelle 'status' dans la DB actuelle
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        })
    
    result = supabase.table("documents").insert(docs_data).execute()
    print(f"   ✅ {len(result.data)} documents insérés")
    return result.data


def insert_guarantees():
    """Insère les garanties de test"""
    print("\n🛡️ Insertion des garanties...")
    
    guarantees_data = []
    for g in GUARANTEES:
        guarantees_data.append({
            "organization_id": ORG_ID,
            "name": g["name"],
            "description": g["conditions"],
            "coverage_type": g["type"],
            "amount": g["coverage_level"],
            "conditions": [g["conditions"]],
            "keywords": [g["type"].lower(), g["name"].lower()],
            "created_at": datetime.now(timezone.utc).isoformat()
        })
    
    result = supabase.table("guarantees").insert(guarantees_data).execute()
    print(f"   ✅ {len(result.data)} garanties insérées")
    return result.data


def insert_test_sessions():
    """Insère des sessions de test"""
    print("\n💬 Insertion des sessions de test...")
    
    # Récupérer un utilisateur existant
    users = supabase.table("users").select("id").limit(1).execute()
    user_id = users.data[0]["id"] if users.data else None
    
    sessions_data = []
    now = datetime.now(timezone.utc)
    
    for i in range(5):
        session_id = str(uuid.uuid4())
        started = now - timedelta(hours=i*2)
        status = "completed" if i > 0 else "active"
        
        sessions_data.append({
            "id": session_id,
            "organization_id": ORG_ID,
            "user_id": user_id,
            "topic": f"Consultation garanties #{i+1}",
            "detected_intent": "information_garanties",
            "status": status,
            "total_messages": 5 + i * 2,
            "user_feedback": "positive" if i % 2 == 0 else None,
            "feedback_comment": "Très utile !" if i % 2 == 0 else None,
            "started_at": started.isoformat(),
            "ended_at": (started + timedelta(minutes=15)).isoformat() if i > 0 else None,
            "last_activity_at": started.isoformat()
        })
    
    result = supabase.table("conversation_sessions").insert(sessions_data).execute()
    print(f"   ✅ {len(result.data)} sessions insérées")
    return result.data


def insert_pipeline_jobs():
    """Insère des jobs pipeline de test"""
    print("\n⚙️ Insertion des jobs pipeline...")
    
    # Récupérer les documents
    docs = supabase.table("documents").select("id").eq("organization_id", ORG_ID).execute()
    
    if not docs.data:
        print("   ⚠️ Pas de documents trouvés, skip pipeline jobs")
        return []
    
    # Note: La table pipeline_jobs n'existe peut-être pas, on essaie quand même
    try:
        jobs_data = []
        for i, doc in enumerate(docs.data[:3]):
            jobs_data.append({
                "organization_id": ORG_ID,
                "document_id": doc["id"],
                "job_type": "extraction",
                "status": "completed",
                "progress_percent": 100,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "completed_at": datetime.now(timezone.utc).isoformat()
            })
        
        result = supabase.table("pipeline_jobs").insert(jobs_data).execute()
        print(f"   ✅ {len(result.data)} jobs pipeline insérés")
        return result.data
    except Exception as e:
        print(f"   ⚠️ Table pipeline_jobs non trouvée ou erreur: {e}")
        return []


# =============================================================================
# Main
# =============================================================================

def main():
    print("=" * 60)
    print("🚀 SEED SUPABASE - Insertion des données de test")
    print("=" * 60)
    
    try:
        # 1. Organisation
        get_or_create_organization()
        
        # 2. Knowledge Graph
        insert_kg_nodes()
        insert_kg_edges()
        
        # 3. Decision Tree
        insert_decision_tree()
        
        # 4. Documents
        insert_documents()
        
        # 5. Garanties
        insert_guarantees()
        
        # 6. Sessions de test
        insert_test_sessions()
        
        # 7. Pipeline jobs (optionnel)
        insert_pipeline_jobs()
        
        print("\n" + "=" * 60)
        print("✅ SEED TERMINÉ AVEC SUCCÈS !")
        print("=" * 60)
        
        # Résumé
        print("\n📊 Résumé des données insérées:")
        print(f"   • KG Nodes: {len(KG_NODES)}")
        print(f"   • KG Edges: {len(KG_EDGES)}")
        print(f"   • DT Nodes: {len(DT_TREE)}")
        print(f"   • Documents: {len(DOCUMENTS)}")
        print(f"   • Garanties: {len(GUARANTEES)}")
        print(f"   • Sessions: 5")
        
    except Exception as e:
        print(f"\n❌ ERREUR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
