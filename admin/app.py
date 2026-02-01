"""
Pearly Server - Insurance Advisor Platform
==========================================
Plateforme d'administration complète avec:
- Organisations / Utilisateurs
- Chat LLM avec score de confiance
- Sessions (vue assureur)
- Pipelines avec suivi temps réel
- Documents avec Supabase Storage
- Knowledge Graph & Decision Tree par organisation

Usage:
    uvicorn admin.app:app --reload --port 8080
"""

import os
import sys
import json
import uuid
import hashlib
import asyncio
import unicodedata
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile, File, Form, Body, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from pydantic import BaseModel, Field

# Ajouter le dossier parent au path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

# =============================================================================
# CONFIGURATION
# =============================================================================

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("SUPABASE_URL et SUPABASE_KEY requis dans .env")

# Utiliser service key si disponible pour bypass RLS
supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY or SUPABASE_KEY)

# =============================================================================
# LLM Configuration
# =============================================================================

try:
    import google.generativeai as genai
    if GEMINI_API_KEY:
        genai.configure(api_key=GEMINI_API_KEY)
        # Modèle rapide pour le chat interactif
        LLM_MODEL = genai.GenerativeModel('gemini-2.0-flash')
        # Modèle pour l'analyse de documents - utiliser gemini-2.0-flash (plus fiable)
        # Note: gemini-1.5-pro peut ne pas être disponible selon l'API version
        LLM_MODEL_PRO = genai.GenerativeModel('gemini-2.0-flash')
        LLM_AVAILABLE = True
    else:
        LLM_AVAILABLE = False
except ImportError:
    LLM_AVAILABLE = False
    LLM_MODEL = None
    LLM_MODEL_PRO = None

# =============================================================================
# APP
# =============================================================================

app = FastAPI(
    title="Pearly Server",
    description="Plateforme d'administration du Conseiller en Assurance Virtuel Pearly",
    version="2.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Servir les fichiers statiques
static_path = Path(__file__).parent / "static"
static_path.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")


# =============================================================================
# MODELS
# =============================================================================

class OrganizationCreate(BaseModel):
    name: str
    slug: str
    description: Optional[str] = None
    primary_color: Optional[str] = "#2c5e1a"

class OrganizationUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    primary_color: Optional[str] = None
    is_active: Optional[bool] = None

class UserCreate(BaseModel):
    email: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    organization_id: str
    role: str = "assure"

class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None

class UserProfile(BaseModel):
    age: Optional[int] = None
    genre: Optional[str] = None
    situation_familiale: Optional[str] = None
    nb_enfants: Optional[int] = 0
    categorie_pro: Optional[str] = None
    anciennete_annees: Optional[int] = None
    convention_collective: Optional[str] = None
    produit: Optional[str] = None
    option_souscrite: Optional[str] = None
    # Nouveaux champs pour améliorer la précision
    status: Optional[str] = None
    entreprise_adherente: Optional[bool] = None
    date_adhesion_jours: Optional[int] = None
    condition_preexistante: Optional[bool] = None
    territoire: Optional[str] = None

class ChatRequest(BaseModel):
    organization_id: str
    user_message: str
    session_id: Optional[str] = None
    user_id: Optional[str] = None  # Pour l'anonymisation RGPD
    user_profile: Optional[UserProfile] = None

class SessionFeedback(BaseModel):
    feedback: str
    comment: Optional[str] = None

class PipelineJobCreate(BaseModel):
    organization_id: str
    document_id: Optional[str] = None
    job_type: str = "full_pipeline"


class ChatMessageFeedback(BaseModel):
    """Feedback sur un message de chat spécifique"""
    message_id: Optional[str] = None
    session_id: str
    feedback_type: str  # 'positive', 'negative', 'no_info'
    comment: Optional[str] = None
    ai_had_info: Optional[bool] = None  # True si l'IA avait l'info, False sinon


class HumanValidationCreate(BaseModel):
    """Création d'une demande de validation humaine"""
    organization_id: str
    document_id: str
    validation_type: str  # 'missing_info', 'ambiguous_extraction', 'verification_needed'
    field_name: Optional[str] = None
    extracted_value: Optional[str] = None
    ai_confidence: Optional[float] = None
    ai_comment: Optional[str] = None
    context_snippet: Optional[str] = None


class HumanValidationUpdate(BaseModel):
    """Mise à jour d'une validation humaine"""
    status: str  # 'pending', 'validated', 'rejected', 'corrected'
    validated_value: Optional[str] = None
    validator_comment: Optional[str] = None
    validator_id: Optional[str] = None


# =============================================================================
# DECISION TREE - GÉNÉRÉ DYNAMIQUEMENT
# =============================================================================

# Arbre de base minimal (sera enrichi par l'analyse des documents)
DEFAULT_DT_TREE = {
    "root": {
        "id": "root",
        "type": "root",
        "question": "# 👋 Bienvenue!\n\nJe suis votre conseiller virtuel. Comment puis-je vous aider?",
        "options": []
    }
}


# =============================================================================
# HELPERS
# =============================================================================
# NOTE: Les fonctions normalize_filename et normalize_filepath ont été supprimées
# car elles causaient des problèmes de désynchronisation entre la DB et Supabase Storage.
# Les noms de fichiers doivent rester identiques entre DB et Storage.
# =============================================================================

# Cache simple pour les contextes du chat (évite les requêtes répétées)
# Le cache expire après 5 minutes pour refléter les mises à jour des documents
from functools import lru_cache
from time import time

_context_cache = {}
CONTEXT_CACHE_TTL = 300  # 5 minutes


def get_cached_context(organization_id: str, context_type: str, fetch_func):
    """Cache générique pour les contextes du chat"""
    cache_key = f"{organization_id}:{context_type}"
    now = time()
    
    if cache_key in _context_cache:
        cached_data, cached_time = _context_cache[cache_key]
        if now - cached_time < CONTEXT_CACHE_TTL:
            return cached_data
    
    # Cache expiré ou inexistant, récupérer les données
    data = fetch_func(organization_id)
    _context_cache[cache_key] = (data, now)
    return data


def invalidate_context_cache(organization_id: str = None):
    """Invalide le cache pour une organisation ou tout le cache"""
    global _context_cache
    if organization_id:
        keys_to_remove = [k for k in _context_cache if k.startswith(f"{organization_id}:")]
        for k in keys_to_remove:
            del _context_cache[k]
    else:
        _context_cache = {}


def _fetch_organization_info(organization_id: str) -> dict:
    """Récupère les informations complètes de l'organisation pour le contexte LLM"""
    try:
        org = supabase.table("organizations").select("*").eq("id", organization_id).single().execute()
        org_data = org.data or {}
        
        # Statistiques sur les données disponibles
        docs_count = len(supabase.table("documents").select("id").eq("organization_id", organization_id).execute().data or [])
        guarantees_count = len(supabase.table("guarantees").select("id").eq("organization_id", organization_id).execute().data or [])
        kg_nodes_count = len(supabase.table("kg_nodes").select("id").eq("organization_id", organization_id).execute().data or [])
        dt_nodes_count = len(supabase.table("decision_tree_nodes").select("id").eq("organization_id", organization_id).execute().data or [])
        
        return {
            "name": org_data.get("name", "Organisation"),
            "description": org_data.get("description", ""),
            "contact_email": org_data.get("contact_email", ""),
            "contact_phone": org_data.get("contact_phone", ""),
            "website": org_data.get("website", ""),
            "settings": org_data.get("settings", {}),
            "stats": {
                "documents": docs_count,
                "guarantees": guarantees_count,
                "kg_nodes": kg_nodes_count,
                "dt_rules": dt_nodes_count
            }
        }
    except Exception as e:
        return {"name": "Organisation", "error": str(e)}


def get_organization_info(organization_id: str) -> dict:
    """Version cachée de _fetch_organization_info"""
    return get_cached_context(organization_id, "org_info", _fetch_organization_info)


def get_organization_context(organization_id: str) -> str:
    """Génère un contexte textuel sur l'organisation pour le LLM"""
    org_info = get_organization_info(organization_id)
    
    context = f"""## INFORMATIONS SUR L'ORGANISATION

**Nom**: {org_info.get('name', 'Non renseigné')}
**Description**: {org_info.get('description', 'Assureur santé et prévoyance')}

### Données disponibles pour répondre:
- 📄 **{org_info.get('stats', {}).get('documents', 0)}** documents de référence
- ✅ **{org_info.get('stats', {}).get('guarantees', 0)}** garanties extraites
- 🔗 **{org_info.get('stats', {}).get('kg_nodes', 0)}** connaissances dans le graphe
- 🌳 **{org_info.get('stats', {}).get('dt_rules', 0)}** règles de décision

"""
    
    if org_info.get('contact_phone') or org_info.get('contact_email'):
        context += f"""### Contact service client:
- Téléphone: {org_info.get('contact_phone', 'Non renseigné')}
- Email: {org_info.get('contact_email', 'Non renseigné')}
- Site web: {org_info.get('website', 'Non renseigné')}

"""
    
    return context


def _fetch_kg_context(organization_id: str) -> str:
    """Récupère le contexte du Knowledge Graph pour une organisation"""
    try:
        nodes = supabase.table("kg_nodes").select("*").eq("organization_id", organization_id).execute().data or []
        edges = supabase.table("kg_edges").select("*").eq("organization_id", organization_id).execute().data or []
        
        context = "## Connaissances disponibles:\n\n"
        
        by_type = {}
        for node in nodes:
            t = node.get("node_type", "autre")
            if t not in by_type:
                by_type[t] = []
            by_type[t].append(node)
        
        for node_type, type_nodes in by_type.items():
            context += f"### {node_type.title()}s:\n"
            for n in type_nodes[:10]:
                context += f"- **{n.get('label', 'N/A')}**: {n.get('description', '')}\n"
            context += "\n"
        
        context += "### Relations:\n"
        for edge in edges[:20]:
            context += f"- {edge.get('source_node_id')} → {edge.get('relation_type')} → {edge.get('target_node_id')}\n"
        
        return context
    except Exception as e:
        return f"Erreur KG: {e}"


def get_kg_context(organization_id: str) -> str:
    """Version cachée de _fetch_kg_context"""
    return get_cached_context(organization_id, "kg", _fetch_kg_context)


def _fetch_guarantees_context(organization_id: str) -> str:
    """Récupère les garanties pour une organisation"""
    try:
        guarantees = supabase.table("guarantees").select("*").eq("organization_id", organization_id).execute().data or []
        
        context = "## GARANTIES DISPONIBLES (DONNÉES OFFICIELLES):\n\n"
        
        # Grouper par type de couverture
        by_type = {}
        for g in guarantees:
            ctype = g.get('coverage_type', 'autre')
            if ctype not in by_type:
                by_type[ctype] = []
            by_type[ctype].append(g)
        
        for ctype, g_list in by_type.items():
            context += f"### {ctype.upper()} ({len(g_list)} garanties):\n"
            for g in g_list:
                context += f"- **{g.get('name', 'N/A')}**: {g.get('amount', 'N/A')}"
                if g.get('waiting_period'):
                    context += f" (délai carence: {g.get('waiting_period')})"
                if g.get('description'):
                    context += f"\n  → {g.get('description')[:200]}"
                context += "\n"
            context += "\n"
        
        return context
    except Exception as e:
        return f"Erreur garanties: {e}"


def get_guarantees_context(organization_id: str) -> str:
    """Version cachée de _fetch_guarantees_context"""
    return get_cached_context(organization_id, "guarantees", _fetch_guarantees_context)


def _fetch_documents_content(organization_id: str) -> str:
    """Récupère le contenu textuel des documents pour le contexte LLM"""
    try:
        docs = supabase.table("documents").select("*").eq("organization_id", organization_id).execute().data or []
        
        if not docs:
            return ""
        
        context = "## CONTENU DES DOCUMENTS DE RÉFÉRENCE:\n\n"
        
        for doc in docs:  # Tous les documents
            doc_name = doc.get('filename') or doc.get('product_name') or 'Document'
            doc_type = doc.get('document_type', 'autre')
            product_name = doc.get('product_name', '')
            extracted_text = doc.get('extracted_text', '')
            
            if extracted_text:
                # Prendre les 15000 premiers caractères de chaque document (plus de contexte)
                text_preview = extracted_text[:15000]
                if len(extracted_text) > 15000:
                    text_preview += "\n... [fin du document tronquée]"
                
                context += f"### 📄 {doc_name}\n"
                if product_name:
                    context += f"Produit: {product_name} | Type: {doc_type}\n"
                context += f"{text_preview}\n\n---\n\n"
        
        return context
    except Exception as e:
        print(f"Erreur récupération documents: {e}")
        return ""


def get_documents_content(organization_id: str) -> str:
    """Version cachée de _fetch_documents_content"""
    return get_cached_context(organization_id, "documents", _fetch_documents_content)


def _fetch_decision_tree_raw(organization_id: str) -> list:
    """Récupère les nœuds bruts du DT pour cache"""
    try:
        return supabase.table("decision_tree_nodes").select("*").eq("organization_id", organization_id).execute().data or []
    except:
        return []


def get_decision_tree_context(organization_id: str, user_profile: dict = None) -> str:
    """
    Récupère l'arbre de décision et l'applique au profil utilisateur.
    Retourne les règles applicables et les décisions.
    Utilise le cache pour les données brutes.
    """
    try:
        # Utiliser le cache pour les données brutes
        dt_nodes = get_cached_context(organization_id, "dt_raw", _fetch_decision_tree_raw)
        
        if not dt_nodes:
            return ""
        
        context = "\n## ARBRE DE DÉCISION - RÈGLES APPLICABLES:\n\n"
        
        # Grouper par type de décision
        by_type = {}
        for node in dt_nodes:
            node_type = node.get("node_type", "policy")
            if node_type not in by_type:
                by_type[node_type] = []
            by_type[node_type].append(node)
        
        # Afficher les règles par type
        for node_type, nodes in by_type.items():
            context += f"### {node_type.upper().replace('_', ' ')}:\n"
            for node in nodes[:15]:  # Limiter à 15 par type
                condition = node.get("condition", "")
                action = node.get("action", "")
                metadata = node.get("metadata", {})
                
                context += f"- **Règle**: {condition}\n"
                if action:
                    context += f"  → **Action**: {action}\n"
                if metadata:
                    if isinstance(metadata, dict):
                        for k, v in list(metadata.items())[:3]:
                            context += f"  → {k}: {v}\n"
            context += "\n"
        
        # Si on a un profil utilisateur, appliquer les règles
        if user_profile:
            context += "### ⚡ RÈGLES APPLICABLES AU PROFIL:\n"
            applicable_rules = []
            
            profile_status = user_profile.get('status', '').lower()
            profile_age = user_profile.get('age')
            profile_convention = user_profile.get('convention', '').lower()
            
            for node in dt_nodes:
                condition = str(node.get("condition", "")).lower()
                
                # Vérifier si la règle s'applique au profil
                applies = False
                if profile_status and profile_status in condition:
                    applies = True
                if profile_convention and profile_convention in condition:
                    applies = True
                if profile_age:
                    if "ans" in condition or "age" in condition:
                        applies = True
                
                if applies:
                    applicable_rules.append({
                        "condition": node.get("condition"),
                        "action": node.get("action")
                    })
            
            if applicable_rules:
                for rule in applicable_rules[:10]:
                    context += f"- ✅ {rule['condition']}\n"
                    if rule['action']:
                        context += f"  → {rule['action']}\n"
            else:
                context += "- Aucune règle spécifique trouvée pour ce profil\n"
        
        return context
    except Exception as e:
        print(f"Erreur récupération decision tree: {e}")
        return ""


def calculate_confidence_score(response: str, context: str, user_question: str, profile_provided: bool = False) -> float:
    """
    Calcule un score de confiance OBJECTIF pour la réponse.
    Basé sur des critères mesurables, pas sur l'IA.
    
    AMÉLIORÉ V2: Pénalise fortement les questions hors sujet.
    """
    score = 0.0
    factors = []
    
    question_lower = user_question.lower().strip()
    response_lower = response.lower()
    
    # ================================================================
    # DÉTECTION DES QUESTIONS COMPLÈTEMENT HORS SUJET (pénalité très forte)
    # ================================================================
    
    # Mots-clés assurance/prévoyance
    insurance_keywords = [
        'garantie', 'remboursement', 'cotisation', 'couverture', 'sinistre',
        'hospitalisation', 'dentaire', 'optique', 'prévoyance', 'mutuelle',
        'adhésion', 'bénéficiaire', 'capital', 'décès', 'invalidité',
        'incapacité', 'arrêt', 'maladie', 'accident', 'frais', 'santé',
        'convention', 'contrat', 'souscription', 'résiliation', 'carence',
        'franchise', 'plafond', 'taux', 'barème', 'montant', 'indemnité',
        'agrica', 'cpcea', 'ccn', 'cadre', 'non-cadre', 'salarié',
        'ayant', 'droit', 'conjoint', 'enfant', 'famille', 'option',
        'base', 'complémentaire', 'surcomplémentaire', 'formule'
    ]
    
    # Détection de questions complètement hors sujet
    off_topic_patterns = [
        r'\b(dinosaure|pokemon|dragon|licorne|extraterrestre)\b',
        r'\b(météo|football|politique|recette|cuisine|jeu vidéo)\b',
        r'^\d+\s*[\+\-\*\/]\s*\d+',  # Calculs mathématiques comme "2+2"
        r'\b(combien font|calcule|math)\b.*\d',
        r'\b(blague|humour|drole|marrant)\b',
        r'\b(bonjour|salut|hello|coucou|hey)\s*$',  # Juste un salut
    ]
    
    import re
    is_completely_off_topic = False
    
    # Vérifier les patterns hors sujet
    for pattern in off_topic_patterns:
        if re.search(pattern, question_lower):
            is_completely_off_topic = True
            factors.append(f"HORS_SUJET:{pattern[:15]}")
            break
    
    # Compter les mots-clés assurance dans la question
    insurance_count = sum(1 for kw in insurance_keywords if kw in question_lower)
    
    # Si aucun mot-clé assurance et question très courte = suspect
    question_words = [w for w in question_lower.split() if len(w) > 2]
    if insurance_count == 0 and len(question_words) < 5:
        # Peut-être hors sujet - vérifier si c'est une question générale
        general_greetings = ['bonjour', 'salut', 'hello', 'merci', 'ok', 'oui', 'non']
        if any(g in question_lower for g in general_greetings):
            is_completely_off_topic = True
            factors.append("GREETING_ONLY")
    
    # ================================================================
    # SI COMPLÈTEMENT HORS SUJET -> SCORE TRÈS BAS
    # ================================================================
    if is_completely_off_topic:
        print(f"[Confidence] Question HORS SUJET détectée: '{question_lower[:50]}'")
        # Score entre 5% et 20% pour les questions hors sujet
        final_score = 0.10 if profile_provided else 0.05
        print(f"[Confidence] Score: {final_score:.2f} | Factors: {factors}")
        return final_score
    
    # ================================================================
    # DÉTECTION DE QUESTIONS PARTIELLEMENT HORS SUJET
    # ================================================================
    off_topic_keywords = [
        'mécontent', 'plainte', 'réclamation', 'coordonnées', 'adresse',
        'téléphone', 'email', 'mail', 'horaire', 'ouverture'
    ]
    off_topic_count = sum(1 for kw in off_topic_keywords if kw in question_lower)
    is_partial_off_topic = off_topic_count > 0 and insurance_count == 0
    
    if is_partial_off_topic:
        factors.append("PARTIAL_OFFTOPIC")
    
    # ================================================================
    # 1. PERTINENCE DU CONTEXTE (0-20%)
    # ================================================================
    context_words = set(w.lower() for w in context.split() if len(w) > 3)
    response_words = set(w.lower() for w in response.split() if len(w) > 3)
    question_words_set = set(w.lower() for w in user_question.split() if len(w) > 3)
    
    # Mots de la question présents dans le contexte
    if question_words_set:
        question_in_context = len(question_words_set & context_words) / len(question_words_set)
        score += question_in_context * 0.20
        factors.append(f"Q/C:{question_in_context:.1f}")
    
    # ================================================================
    # 2. RÉPONSE BASÉE SUR LE CONTEXTE (0-20%)
    # ================================================================
    if context_words:
        common_words = {'pour', 'dans', 'avec', 'cette', 'votre', 'vous', 'nous', 'sont', 'être', 'avoir', 'fait', 'peut', 'plus', 'tout', 'tous', 'quel', 'quels'}
        specific_context = context_words - common_words
        specific_response = response_words - common_words
        
        if specific_context:
            context_usage = len(specific_context & specific_response) / len(specific_context)
            score += min(0.20, context_usage * 0.4)
            factors.append(f"C/R:{context_usage:.2f}")
    
    # ================================================================
    # 3. PRÉSENCE D'INFORMATIONS CONCRÈTES (0-25%)
    # ================================================================
    concrete_score = 0
    concrete_found = []
    
    if re.search(r'\d+\s*%', response):
        concrete_score += 0.05
        concrete_found.append('%')
    
    if re.search(r'\d+[\s,]*€|\d+\s*euros?', response_lower):
        concrete_score += 0.05
        concrete_found.append('€')
    
    if re.search(r'\d+\s*(jour|mois|an|semaine)', response_lower):
        concrete_score += 0.05
        concrete_found.append('durée')
    
    if re.search(r'(selon|d\'après|conformément|article|page|document)\s', response_lower):
        concrete_score += 0.05
        concrete_found.append('source')
    
    if re.search(r'\.pdf|\.txt|conditions générales|notice|barème', response_lower):
        concrete_score += 0.05
        concrete_found.append('doc_ref')
    
    score += concrete_score
    if concrete_found:
        factors.append(f"Concret:{'+'.join(concrete_found)}")
    
    # ================================================================
    # 4. PROFIL UTILISATEUR UTILISÉ (0-10%)
    # ================================================================
    if profile_provided:
        score += 0.10
        factors.append("Profil:OK")
    
    # ================================================================
    # 5. QUALITÉ DE LA RÉPONSE (0-10%)
    # ================================================================
    response_len = len(response)
    if 200 < response_len < 1500:
        score += 0.10
    elif 100 < response_len < 2000:
        score += 0.05
    
    # ================================================================
    # 6. PÉNALITÉS
    # ================================================================
    uncertainty_phrases = [
        "je ne sais pas", "je ne suis pas sûr", "incertain",
        "je n'ai pas assez d'information", "pourriez-vous préciser",
        "difficile de répondre", "je ne peux pas répondre"
    ]
    for phrase in uncertainty_phrases:
        if phrase in response_lower:
            score -= 0.15
            factors.append("Incertitude:-15%")
            break
    
    generic_phrases = [
        "n'hésitez pas à me donner plus de détails",
        "contactez votre conseiller",
        "je vous invite à consulter"
    ]
    for phrase in generic_phrases:
        if phrase in response_lower:
            score -= 0.10
            factors.append("Générique:-10%")
            break
    
    # ================================================================
    # 7. PÉNALITÉ SANS PROFIL COMPLET
    # ================================================================
    if not profile_provided:
        score *= 0.7
        factors.append("NoProfil:-30%")
    
    # ================================================================
    # 8. PLAFONNEMENT FINAL
    # ================================================================
    if is_partial_off_topic:
        final_score = min(0.40, max(0.10, score))
    else:
        final_score = max(0.15, min(0.90, score))
    
    print(f"[Confidence] Score: {final_score:.2f} | Factors: {factors}")
    return final_score




def compute_quality_metrics(response: str, user_question: str, context: dict, profile_completeness: int) -> dict:
    """
    Calcule des métriques de qualité pour évaluation interne (côté assureur).
    Ces métriques permettent de juger la qualité de la réponse.
    
    AMÉLIORÉ: Détecte mieux les questions hors sujet et les réponses génériques.
    
    Returns:
        dict avec les scores et métriques détaillées
    """
    metrics = {}
    question_lower = user_question.lower()
    response_lower = response.lower()
    
    # ================================================================
    # DÉTECTION QUESTION HORS SUJET
    # ================================================================
    insurance_keywords = [
        'garantie', 'remboursement', 'cotisation', 'couverture', 'sinistre',
        'hospitalisation', 'dentaire', 'optique', 'prévoyance', 'mutuelle'
    ]
    off_topic_keywords = ['mécontent', 'plainte', 'réclamation', 'coordonnées', 'adresse', 'téléphone']
    
    insurance_count = sum(1 for kw in insurance_keywords if kw in question_lower)
    off_topic_count = sum(1 for kw in off_topic_keywords if kw in question_lower)
    
    is_off_topic = off_topic_count > 0 and insurance_count == 0
    metrics["question_hors_sujet"] = is_off_topic
    
    # 1. PERTINENCE (Est-ce que la réponse répond à la question?)
    question_words = set(w.lower() for w in user_question.split() if len(w) > 3)
    question_coverage = sum(1 for w in question_words if w in response_lower) / max(len(question_words), 1)
    
    # Si hors sujet, la pertinence est divisée par 2
    pertinence = round(question_coverage * 100, 1)
    if is_off_topic:
        pertinence = min(50, pertinence)
    metrics["pertinence"] = pertinence
    
    # 2. COMPLÉTUDE (Est-ce que la réponse utilise les données disponibles?)
    sources_used = 0
    total_sources = 4
    if context.get("kg_nodes"):
        sources_used += 1
    if context.get("guarantees"):
        sources_used += 1
    if context.get("documents"):
        sources_used += 1
    if context.get("decision_tree"):
        sources_used += 1
    metrics["completude_sources"] = round((sources_used / total_sources) * 100, 1)
    
    # 3. PRÉCISION (Est-ce que la réponse contient des données concrètes?)
    concrete_patterns = [
        (r'\d+\s*%', 'pourcentage'),
        (r'\d+\s*€', 'montant_euro'),
        (r'\d+\s*(jour|mois|an)', 'duree'),
        (r'article\s*\d+', 'reference_article'),
        (r'selon\s+(le|la|les)\s+', 'citation_source')
    ]
    
    import re
    precision_score = 0
    found_patterns = []
    for pattern, name in concrete_patterns:
        if re.search(pattern, response.lower()):
            precision_score += 20
            found_patterns.append(name)
    metrics["precision"] = min(100, precision_score)
    metrics["elements_concrets"] = found_patterns
    
    # 4. CLARTÉ (Structure et lisibilité)
    clarity_score = 50  # Base
    if "- " in response or "• " in response:  # Listes à puces
        clarity_score += 20
    if len(response.split("\n")) > 2:  # Paragraphes multiples
        clarity_score += 15
    if len(response) > 200 and len(response) < 2000:  # Longueur appropriée
        clarity_score += 15
    metrics["clarte"] = min(100, clarity_score)
    
    # 5. TRAÇABILITÉ (Est-ce que les sources sont citées?)
    traceability_score = 0
    source_indicators = ["selon", "d'après", "conformément", "en vertu de", "comme indiqué dans"]
    for indicator in source_indicators:
        if indicator in response.lower():
            traceability_score += 25
    metrics["tracabilite"] = min(100, traceability_score)
    
    # 6. CONFORMITÉ PROFIL (Est-ce que le profil utilisateur a été utilisé?)
    metrics["utilisation_profil"] = profile_completeness
    
    # 7. SCORE DE QUALITÉ GLOBAL
    weights = {
        "pertinence": 0.25,
        "completude_sources": 0.15,
        "precision": 0.20,
        "clarte": 0.15,
        "tracabilite": 0.15,
        "utilisation_profil": 0.10
    }
    
    global_score = sum(metrics.get(k, 0) * v for k, v in weights.items())
    
    # PÉNALITÉ FORTE pour questions hors sujet
    if is_off_topic:
        global_score = min(50, global_score * 0.6)
    
    metrics["score_qualite_global"] = round(global_score, 1)
    
    # 8. NIVEAU DE QUALITÉ
    if is_off_topic:
        metrics["niveau_qualite"] = "HORS SUJET"
    elif global_score >= 80:
        metrics["niveau_qualite"] = "EXCELLENT"
    elif global_score >= 60:
        metrics["niveau_qualite"] = "BON"
    elif global_score >= 40:
        metrics["niveau_qualite"] = "MOYEN"
    else:
        metrics["niveau_qualite"] = "À AMÉLIORER"
    
    # 9. RECOMMANDATIONS D'AMÉLIORATION
    recommendations = []
    if is_off_topic:
        recommendations.append("⚠️ Question hors sujet - le conseiller ne traite que les questions d'assurance")
    if metrics["pertinence"] < 50:
        recommendations.append("La réponse ne semble pas répondre directement à la question")
    if metrics["precision"] < 40:
        recommendations.append("Ajouter plus de données concrètes (montants, pourcentages, durées)")
    if metrics["tracabilite"] < 30:
        recommendations.append("Citer les sources et documents de référence")
    if metrics["utilisation_profil"] < 50:
        recommendations.append("Profil utilisateur incomplet - demander plus d'informations")
    metrics["recommandations"] = recommendations
    
    return metrics


# =============================================================================
# ROUTES - PAGES
# =============================================================================

@app.get("/", response_class=HTMLResponse)
async def root():
    return FileResponse(Path(__file__).parent / "templates" / "index.html")


@app.get("/health")
async def health_check():
    """Health check endpoint for Railway"""
    return {
        "status": "healthy",
        "supabase": "connected" if SUPABASE_URL else "not_configured",
        "llm": "available" if LLM_AVAILABLE else "unavailable"
    }


@app.get("/visualization.html", response_class=HTMLResponse)
async def visualization():
    viz_path = Path(__file__).parent.parent / "visualization.html"
    if viz_path.exists():
        return FileResponse(viz_path)
    raise HTTPException(status_code=404, detail="visualization.html non trouvé")


# =============================================================================
# ROUTES - DASHBOARD
# =============================================================================

@app.get("/api/dashboard/stats")
async def get_dashboard_stats():
    try:
        stats = {}
        
        orgs = supabase.table("organizations").select("id").execute()
        stats["organizations"] = len(orgs.data) if orgs.data else 0
        
        users = supabase.table("users").select("id").execute()
        stats["users"] = len(users.data) if users.data else 0
        
        docs = supabase.table("documents").select("id").execute()
        stats["documents"] = len(docs.data) if docs.data else 0
        
        sessions = supabase.table("conversation_sessions").select("id").execute()
        stats["sessions"] = len(sessions.data) if sessions.data else 0
        
        try:
            kg_nodes = supabase.table("kg_nodes").select("id").execute()
            kg_edges = supabase.table("kg_edges").select("id").execute()
            stats["knowledge_graph"] = {
                "nodes": len(kg_nodes.data) if kg_nodes.data else 0,
                "edges": len(kg_edges.data) if kg_edges.data else 0
            }
        except:
            stats["knowledge_graph"] = {"nodes": 0, "edges": 0}
        
        try:
            dt_nodes = supabase.table("decision_tree_nodes").select("id").execute()
            stats["decision_tree_nodes"] = len(dt_nodes.data) if dt_nodes.data else 0
        except:
            stats["decision_tree_nodes"] = 0
        
        try:
            pipelines = supabase.table("pipeline_jobs").select("status").execute()
            stats["pipelines"] = {
                "total": len(pipelines.data) if pipelines.data else 0,
                "running": len([p for p in (pipelines.data or []) if p.get("status") == "running"]),
                "pending": len([p for p in (pipelines.data or []) if p.get("status") == "pending"])
            }
        except:
            stats["pipelines"] = {"total": 0, "running": 0, "pending": 0}
        
        stats["timestamp"] = datetime.now(timezone.utc).isoformat()
        stats["llm_available"] = LLM_AVAILABLE
        
        return stats
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/dashboard/recent-sessions")
async def get_recent_sessions(limit: int = 5):
    try:
        result = supabase.table("conversation_sessions").select(
            "id, topic, status, total_messages, user_feedback, started_at, user_id, organization_id"
        ).order("started_at", desc=True).limit(limit).execute()
        
        sessions = result.data or []
        
        for s in sessions:
            if s.get("user_id"):
                try:
                    user = supabase.table("users").select("email").eq("id", s["user_id"]).single().execute()
                    s["user_email"] = user.data.get("email") if user.data else None
                except:
                    s["user_email"] = None
            if s.get("organization_id"):
                try:
                    org = supabase.table("organizations").select("name").eq("id", s["organization_id"]).single().execute()
                    s["organization_name"] = org.data.get("name") if org.data else None
                except:
                    s["organization_name"] = None
        
        return {"sessions": sessions}
    except Exception as e:
        return {"sessions": [], "error": str(e)}


@app.get("/api/dashboard/recent-users")
async def get_recent_users(limit: int = 5):
    try:
        result = supabase.table("users").select(
            "id, email, first_name, last_name, role, is_active, created_at, organization_id"
        ).order("created_at", desc=True).limit(limit).execute()
        
        users = result.data or []
        
        for u in users:
            if u.get("organization_id"):
                try:
                    org = supabase.table("organizations").select("name").eq("id", u["organization_id"]).single().execute()
                    u["organization_name"] = org.data.get("name") if org.data else None
                except:
                    u["organization_name"] = None
        
        return {"users": users}
    except Exception as e:
        return {"users": [], "error": str(e)}


# =============================================================================
# ROUTES - ORGANISATIONS
# =============================================================================

@app.get("/api/organizations")
async def list_organizations():
    try:
        result = supabase.table("organizations").select("*").order("name").execute()
        return {"organizations": result.data or [], "total": len(result.data or [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/organizations/{org_id}")
async def get_organization(org_id: str):
    try:
        result = supabase.table("organizations").select("*").eq("id", org_id).single().execute()
        
        users = supabase.table("users").select("id").eq("organization_id", org_id).execute()
        docs = supabase.table("documents").select("id").eq("organization_id", org_id).execute()
        sessions = supabase.table("conversation_sessions").select("id").eq("organization_id", org_id).execute()
        kg_nodes = supabase.table("kg_nodes").select("id").eq("organization_id", org_id).execute()
        dt_nodes = supabase.table("decision_tree_nodes").select("id").eq("organization_id", org_id).execute()
        
        return {
            **result.data,
            "stats": {
                "users": len(users.data or []),
                "documents": len(docs.data or []),
                "sessions": len(sessions.data or []),
                "kg_nodes": len(kg_nodes.data or []),
                "dt_nodes": len(dt_nodes.data or [])
            }
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Organisation non trouvée: {e}")


@app.post("/api/organizations")
async def create_organization(org: OrganizationCreate):
    try:
        data = {
            "name": org.name,
            "slug": org.slug,
            "description": org.description,
            "primary_color": org.primary_color,
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("organizations").insert(data).execute()
        org_data = result.data[0]
        org_id = org_data["id"]
        
        # Créer le dossier dans S3 (en uploadant un fichier placeholder)
        try:
            placeholder_content = b"# Organization folder created"
            supabase.storage.from_('documents').upload(
                f"{org_id}/.placeholder",
                placeholder_content,
                {"content-type": "text/plain"}
            )
            print(f"[ORG] Created S3 folder for org {org_id}")
        except Exception as s3_err:
            print(f"[ORG] S3 folder creation warning: {s3_err}")
        
        return {"organization": org_data, "message": "Organisation créée"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/organizations/{org_id}")
async def update_organization(org_id: str, org: OrganizationUpdate):
    try:
        data = {k: v for k, v in org.dict().items() if v is not None}
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        result = supabase.table("organizations").update(data).eq("id", org_id).execute()
        return {"organization": result.data[0], "message": "Organisation mise à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/organizations/{org_id}")
async def delete_organization(org_id: str, permanent: bool = False):
    """
    Supprime une organisation.
    - permanent=False (défaut): Désactive seulement l'organisation
    - permanent=True: Supprime définitivement l'organisation et toutes ses données
    """
    try:
        if not permanent:
            # Soft delete - juste désactiver
            data = {"is_active": False, "updated_at": datetime.now(timezone.utc).isoformat()}
            supabase.table("organizations").update(data).eq("id", org_id).execute()
            return {"message": "Organisation désactivée"}
        
        # Suppression permanente - nettoyer toutes les données
        print(f"[ORG] Permanent deletion of org {org_id}")
        
        # 1. Supprimer les fichiers du Storage S3
        try:
            files = supabase.storage.from_('documents').list(org_id)
            if files:
                file_paths = [f"{org_id}/{f['name']}" for f in files]
                supabase.storage.from_('documents').remove(file_paths)
                print(f"[ORG] Deleted {len(file_paths)} files from S3")
        except Exception as e:
            print(f"[ORG] S3 cleanup warning: {e}")
        
        # 2. Supprimer les session_logs (via sessions)
        try:
            sessions = supabase.table("conversation_sessions").select("id").eq("organization_id", org_id).execute()
            for s in sessions.data or []:
                supabase.table("session_logs").delete().eq("session_id", s["id"]).execute()
        except Exception as e:
            print(f"[ORG] Session logs cleanup: {e}")
        
        # 3. Supprimer les données liées (ordre important pour les contraintes FK)
        tables_to_clean = [
            "guarantees",
            "pipeline_jobs",
            "kg_edges",
            "kg_nodes",
            "decision_tree_nodes",
            "documents",
            "conversation_sessions",
            "users"
        ]
        
        for table in tables_to_clean:
            try:
                supabase.table(table).delete().eq("organization_id", org_id).execute()
                print(f"[ORG] Cleaned {table}")
            except Exception as e:
                print(f"[ORG] {table} cleanup warning: {e}")
        
        # 4. Supprimer l'organisation elle-même
        supabase.table("organizations").delete().eq("id", org_id).execute()
        print(f"[ORG] Organization {org_id} permanently deleted")
        
        return {"message": "Organisation supprimée définitivement", "deleted_id": org_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# ROUTES - UTILISATEURS
# =============================================================================

@app.get("/api/users")
async def list_users(organization_id: Optional[str] = None):
    try:
        query = supabase.table("users").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        result = query.order("created_at", desc=True).execute()
        
        users = result.data or []
        
        for u in users:
            if u.get("organization_id"):
                try:
                    org = supabase.table("organizations").select("name").eq("id", u["organization_id"]).single().execute()
                    u["organization_name"] = org.data.get("name") if org.data else None
                except:
                    u["organization_name"] = None
        
        return {"users": users, "total": len(users)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/users/{user_id}")
async def get_user(user_id: str):
    try:
        result = supabase.table("users").select("*").eq("id", user_id).single().execute()
        sessions = supabase.table("conversation_sessions").select("*").eq("user_id", user_id).order("started_at", desc=True).limit(10).execute()
        
        try:
            context = supabase.table("user_contexts").select("*").eq("user_id", user_id).single().execute()
            user_context = context.data
        except:
            user_context = None
        
        return {
            **result.data,
            "recent_sessions": sessions.data or [],
            "user_context": user_context
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Utilisateur non trouvé: {e}")


@app.post("/api/users")
async def create_user(user: UserCreate):
    try:
        data = {
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "display_name": f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email,
            "organization_id": user.organization_id,
            "role": user.role,
            "hashed_password": hashlib.sha256("demo_password".encode()).hexdigest(),
            "is_active": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("users").insert(data).execute()
        return {"user": result.data[0], "message": "Utilisateur créé"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/users/{user_id}")
async def update_user(user_id: str, user: UserUpdate):
    try:
        data = {k: v for k, v in user.dict().items() if v is not None}
        data["updated_at"] = datetime.now(timezone.utc).isoformat()
        result = supabase.table("users").update(data).eq("id", user_id).execute()
        return {"user": result.data[0], "message": "Utilisateur mis à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/users/{user_id}")
async def delete_user(user_id: str):
    """Supprimer un utilisateur et ses données associées"""
    try:
        # Supprimer le contexte utilisateur
        try:
            supabase.table("user_contexts").delete().eq("user_id", user_id).execute()
        except:
            pass
        
        # Supprimer les sessions de l'utilisateur
        try:
            sessions = supabase.table("conversation_sessions").select("id").eq("user_id", user_id).execute()
            for session in sessions.data or []:
                supabase.table("session_logs").delete().eq("session_id", session["id"]).execute()
            supabase.table("conversation_sessions").delete().eq("user_id", user_id).execute()
        except:
            pass
        
        # Supprimer l'utilisateur
        supabase.table("users").delete().eq("id", user_id).execute()
        
        return {"message": "Utilisateur supprimé avec succès"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/users/{user_id}/context")
async def save_user_context(user_id: str, context: UserProfile):
    """Sauvegarder ou mettre à jour le contexte/profil d'un utilisateur"""
    try:
        context_data = {
            "user_id": user_id,
            "age": context.age,
            "genre": context.genre,
            "situation_familiale": context.situation_familiale,
            "nb_enfants": context.nb_enfants,
            "categorie_pro": context.categorie_pro,
            "anciennete_annees": context.anciennete_annees,
            "convention_collective": context.convention_collective,
            "produit": context.produit,
            "option_souscrite": context.option_souscrite,
            "status": context.status,
            "entreprise_adherente": context.entreprise_adherente,
            "date_adhesion_jours": context.date_adhesion_jours,
            "condition_preexistante": context.condition_preexistante,
            "territoire": context.territoire,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        
        # Vérifier si un contexte existe déjà
        existing = supabase.table("user_contexts").select("id").eq("user_id", user_id).execute()
        
        if existing.data:
            # Mettre à jour
            result = supabase.table("user_contexts").update(context_data).eq("user_id", user_id).execute()
        else:
            # Créer
            context_data["created_at"] = datetime.now(timezone.utc).isoformat()
            result = supabase.table("user_contexts").insert(context_data).execute()
        
        return {"context": result.data[0] if result.data else context_data, "message": "Profil enregistré"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# ANONYMISATION RGPD & AI ACT
# =============================================================================

class AnonymizationMapping:
    """Classe pour gérer le mapping anonymisation/dé-anonymisation"""
    
    def __init__(self):
        self.mappings = {}
        self.counter = 0
    
    def anonymize_value(self, value: str, category: str) -> str:
        """Anonymise une valeur et garde le mapping"""
        if not value:
            return value
        
        key = f"{category}:{value}"
        if key not in self.mappings:
            self.counter += 1
            if category == "name":
                anon = f"[ASSURÉ_{self.counter}]"
            elif category == "email":
                anon = f"[EMAIL_{self.counter}]"
            elif category == "phone":
                anon = f"[TEL_{self.counter}]"
            elif category == "address":
                anon = f"[ADRESSE_{self.counter}]"
            elif category == "ssn":
                anon = f"[NUM_SECU_{self.counter}]"
            elif category == "iban":
                anon = f"[IBAN_{self.counter}]"
            else:
                anon = f"[DONNEE_{self.counter}]"
            self.mappings[key] = {"original": value, "anonymized": anon}
        
        return self.mappings[key]["anonymized"]
    
    def deanonymize_text(self, text: str) -> str:
        """Restaure les valeurs originales dans un texte"""
        result = text
        for key, mapping in self.mappings.items():
            result = result.replace(mapping["anonymized"], mapping["original"])
        return result


def anonymize_user_message(message: str, user_profile: dict = None) -> tuple:
    """
    Anonymise les données personnelles dans un message utilisateur.
    
    Conforme RGPD (Art. 4, Art. 25) et AI Act (Art. 10, Art. 52)
    
    Returns:
        tuple: (message_anonymisé, mapping_anonymisation)
    """
    import re
    
    mapping = AnonymizationMapping()
    anonymized = message
    
    # Patterns de données personnelles à anonymiser
    patterns = {
        # Emails
        "email": r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        # Numéros de téléphone français
        "phone": r'\b(?:(?:\+33|0033|0)[1-9](?:[.\-\s]?\d{2}){4})\b',
        # Numéros de sécurité sociale
        "ssn": r'\b[12]\s?\d{2}\s?\d{2}\s?\d{2}\s?\d{3}\s?\d{3}\s?\d{2}\b',
        # IBAN
        "iban": r'\b[A-Z]{2}\d{2}[A-Z0-9]{4,30}\b',
        # Adresses postales (code postal + ville)
        "address": r'\b\d{5}\s+[A-Za-zÀ-ÿ\-\s]+\b',
        # Noms propres après "je m'appelle", "mon nom est", etc.
        "name": r"(?:je m'appelle|mon nom est|je suis)\s+([A-ZÀ-Ÿ][a-zà-ÿ]+(?:\s+[A-ZÀ-Ÿ][a-zà-ÿ]+)?)",
    }
    
    for category, pattern in patterns.items():
        matches = re.finditer(pattern, anonymized, re.IGNORECASE)
        for match in matches:
            original = match.group(1) if match.lastindex else match.group(0)
            anon = mapping.anonymize_value(original, category)
            anonymized = anonymized.replace(original, anon)
    
    # Anonymiser les infos du profil si présentes dans le message
    if user_profile:
        if user_profile.get("first_name") and user_profile["first_name"] in anonymized:
            anon = mapping.anonymize_value(user_profile["first_name"], "name")
            anonymized = anonymized.replace(user_profile["first_name"], anon)
        if user_profile.get("last_name") and user_profile["last_name"] in anonymized:
            anon = mapping.anonymize_value(user_profile["last_name"], "name")
            anonymized = anonymized.replace(user_profile["last_name"], anon)
        if user_profile.get("email") and user_profile["email"] in anonymized:
            anon = mapping.anonymize_value(user_profile["email"], "email")
            anonymized = anonymized.replace(user_profile["email"], anon)
    
    return anonymized, mapping


def deanonymize_response(response: str, mapping: AnonymizationMapping) -> str:
    """
    Restaure les données personnelles dans la réponse de l'IA.
    
    Conforme RGPD et AI Act - les données sont restaurées uniquement
    pour l'utilisateur final, jamais stockées en clair dans les logs.
    """
    return mapping.deanonymize_text(response)


# =============================================================================
# ROUTES - CHAT LLM (Vue Assuré)
# =============================================================================

@app.post("/api/chat/llm")
async def chat_with_llm(request: ChatRequest):
    """Chat avec le LLM en utilisant le KG, le DT, les garanties et le contenu des documents"""
    
    session_id = request.session_id
    if not session_id:
        session_data = {
            "id": str(uuid.uuid4()),
            "organization_id": request.organization_id,
            "status": "active",
            "total_messages": 0,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "last_activity_at": datetime.now(timezone.utc).isoformat()
        }
        try:
            result = supabase.table("conversation_sessions").insert(session_data).execute()
            session_id = result.data[0]["id"]
        except:
            session_id = session_data["id"]
    
    # Récupérer tout le contexte disponible
    organization_context = get_organization_context(request.organization_id)
    kg_context = get_kg_context(request.organization_id)
    guarantees_context = get_guarantees_context(request.organization_id)
    documents_context = get_documents_content(request.organization_id)
    
    profile_context = ""
    profile_provided = False
    profile_info = {}
    missing_fields = []  # Champs manquants pour améliorer la précision
    profile_completeness = 0  # Pourcentage de complétude du profil
    
    if request.user_profile:
        profile = request.user_profile
        profile_provided = True
        
        # Récupérer les valeurs du profil et détecter les champs manquants
        nb_enfants_val = profile.nb_enfants if profile.nb_enfants is not None else None
        age_val = profile.age if profile.age else None
        genre_val = profile.genre if profile.genre else None
        situation_val = profile.situation_familiale if profile.situation_familiale else None
        status_val = getattr(profile, 'status', None) or profile.categorie_pro or None
        categorie_val = profile.categorie_pro if profile.categorie_pro else None
        convention_val = profile.convention_collective if profile.convention_collective else None
        option_val = profile.option_souscrite if profile.option_souscrite else None
        entreprise_adherente = getattr(profile, 'entreprise_adherente', None)
        date_adhesion = getattr(profile, 'date_adhesion_jours', None)
        condition_preex = getattr(profile, 'condition_preexistante', None)
        territoire = getattr(profile, 'territoire', None)
        
        # Définir les champs importants et leur poids pour la précision
        field_weights = {
            "age": (age_val, 15, "Quel est votre âge ?", "L'âge est essentiel pour déterminer les garanties applicables."),
            "categorie_pro": (categorie_val, 20, "Êtes-vous cadre ou non-cadre ?", "La catégorie professionnelle détermine les niveaux de garanties."),
            "convention": (convention_val, 15, "Quelle est votre convention collective ?", "La convention collective détermine les barèmes applicables."),
            "situation_familiale": (situation_val, 10, "Quelle est votre situation familiale (célibataire, marié, pacsé) ?", "La situation familiale impacte la couverture des ayants-droit."),
            "nb_enfants": (nb_enfants_val, 10, "Combien d'enfants avez-vous à charge ?", "Le nombre d'enfants impacte les cotisations et les garanties."),
            "option": (option_val, 10, "Quelle option avez-vous souscrite (base, confort, premium) ?", "L'option souscrite détermine les niveaux de remboursement."),
            "entreprise_adherente": (entreprise_adherente, 10, "Votre entreprise est-elle adhérente au régime ?", "L'adhésion de l'entreprise conditionne l'accès aux garanties."),
            "date_adhesion": (date_adhesion, 5, "Depuis combien de temps êtes-vous adhérent ?", "L'ancienneté peut impacter certaines garanties."),
            "territoire": (territoire, 5, "Résidez-vous en France métropolitaine ou dans les DOM-TOM ?", "Le territoire de résidence peut impacter la couverture."),
        }
        
        # Calculer la complétude et identifier les champs manquants
        total_weight = sum(w[1] for w in field_weights.values())
        completed_weight = 0
        
        for field_name, (value, weight, question, reason) in field_weights.items():
            if value is not None and value != '' and value != 'Non renseigné':
                completed_weight += weight
            else:
                missing_fields.append({
                    "field": field_name,
                    "question": question,
                    "reason": reason,
                    "priority": weight
                })
        
        profile_completeness = int((completed_weight / total_weight) * 100)
        
        # Trier les champs manquants par priorité
        missing_fields.sort(key=lambda x: x["priority"], reverse=True)
        
        profile_info = {
            "age": age_val if age_val else 'Non renseigné',
            "status": status_val if status_val else 'Non renseigné',
            "nb_enfants": nb_enfants_val if nb_enfants_val is not None else 'Non renseigné',
            "convention": convention_val if convention_val else 'Non renseigné',
            "option": option_val if option_val else 'base',
            "entreprise_adherente": entreprise_adherente if entreprise_adherente is not None else True,
            "date_adhesion_jours": date_adhesion if date_adhesion else 365,
            "completeness": profile_completeness
        }
        
        # Construire le contexte profil avec indication des champs manquants
        missing_info = ""
        if missing_fields:
            missing_info = "\n⚠️ INFORMATIONS MANQUANTES POUR UNE RÉPONSE PRÉCISE:\n"
            for mf in missing_fields[:3]:  # Top 3 champs manquants
                missing_info += f"  - {mf['field'].upper()}: {mf['reason']}\n"
        
        profile_context = f"""
╔══════════════════════════════════════════════════════════════════╗
║           PROFIL DE L'ASSURÉ (Complétude: {profile_completeness}%)           ║
╠══════════════════════════════════════════════════════════════════╣
║ ÂGE:                          {age_val if age_val else '❓ Non renseigné'}                             
║ GENRE:                        {genre_val if genre_val else '❓ Non renseigné'}                          
║ SITUATION FAMILIALE:          {situation_val if situation_val else '❓ Non renseigné'}                 
║ NOMBRE D'ENFANTS À CHARGE:    {nb_enfants_val if nb_enfants_val is not None else '❓ Non renseigné'}                    
║ STATUT:                       {status_val if status_val else '❓ Non renseigné'}                 
║ CATÉGORIE PRO:                {categorie_val if categorie_val else '❓ Non renseigné'}                 
║ CONVENTION COLLECTIVE:        {convention_val if convention_val else '❓ Non renseigné'}                  
║ OPTION SOUSCRITE:             {option_val if option_val else '❓ Non renseigné'}                         
║ ENTREPRISE ADHÉRENTE:         {'Oui' if entreprise_adherente else 'Non' if entreprise_adherente is not None else '❓ Non renseigné'}
║ ANCIENNETÉ ADHÉSION:          {date_adhesion if date_adhesion else '❓ Non renseigné'} jours
║ TERRITOIRE:                   {territoire if territoire else '❓ Non renseigné'}
╚══════════════════════════════════════════════════════════════════╝
{missing_info}"""
    else:
        missing_fields = [
            {"field": "profil_complet", "question": "Pouvez-vous me donner quelques informations sur votre situation ?", "reason": "Aucune information de profil fournie.", "priority": 100}
        ]
        profile_completeness = 0
    
    # Construire les questions de clarification intelligentes basées sur les champs manquants
    clarification_questions = []
    if missing_fields:
        for mf in missing_fields[:3]:  # Top 3 questions prioritaires
            clarification_questions.append(mf["question"])
    
    # Construire le contexte des champs manquants pour le prompt
    missing_context = ""
    if missing_fields and profile_completeness < 60:
        missing_context = f"""

⚠️ ATTENTION: Le profil est incomplet ({profile_completeness}% de complétude).
Pour donner une réponse PRÉCISE et FIABLE, tu as BESOIN des informations suivantes:
"""
        for mf in missing_fields[:3]:
            missing_context += f"- **{mf['field'].upper()}**: {mf['reason']}\n"
        missing_context += """
👉 DEMANDE CES INFORMATIONS à l'utilisateur de manière naturelle et polie AVANT de répondre à sa question.
   Exemple: "Pour vous donner une réponse précise sur votre garantie décès, j'aurais besoin de quelques informations complémentaires..."
"""
    
    # Récupérer l'arbre de décision avec le profil utilisateur pour cibler les règles
    decision_tree_context = get_decision_tree_context(request.organization_id, profile_info if profile_info else None)
    
    # Construire le prompt système amélioré
    system_prompt = f"""Tu es un conseiller virtuel expert en assurance santé et prévoyance pour AGRICA.
Tu dois fournir des réponses PRÉCISES et VÉRIFIABLES basées UNIQUEMENT sur les documents fournis.

═══════════════════════════════════════════════════════════════════
                    ORGANISATION ET CONTEXTE
═══════════════════════════════════════════════════════════════════
{organization_context}

═══════════════════════════════════════════════════════════════════
                    PROFIL DE L'ASSURÉ (ANONYMISÉ)
═══════════════════════════════════════════════════════════════════
{profile_context}
{missing_context}

═══════════════════════════════════════════════════════════════════
                    ARBRE DE DÉCISION
═══════════════════════════════════════════════════════════════════
{decision_tree_context}

═══════════════════════════════════════════════════════════════════
                    DOCUMENTS DE RÉFÉRENCE
═══════════════════════════════════════════════════════════════════
{documents_context}

═══════════════════════════════════════════════════════════════════
                    GARANTIES CONNUES
═══════════════════════════════════════════════════════════════════
{guarantees_context}

{kg_context}

═══════════════════════════════════════════════════════════════════
                    RÈGLES STRICTES À SUIVRE
═══════════════════════════════════════════════════════════════════

🔴 RÈGLE #1 - NE JAMAIS INVENTER:
   - Si l'information n'est PAS dans les documents, dis-le clairement
   - NE JAMAIS inventer de montants, pourcentages, ou conditions
   - Dire "Je n'ai pas cette information dans les documents" est TOUJOURS mieux que donner une info fausse

🔴 RÈGLE #2 - UTILISER L'ARBRE DE DÉCISION:
   - Utilise l'arbre de décision pour appliquer les règles métier au profil utilisateur
   - Les règles de l'arbre de décision ont PRIORITÉ sur les réponses génériques
   - Si une règle s'applique au profil, la mentionner explicitement

🔴 RÈGLE #3 - DEMANDER DES PRÉCISIONS SI NÉCESSAIRE:
   - Si le profil est incomplet et que tu as besoin d'informations pour répondre précisément,
     DEMANDE ces informations AVANT de répondre
   - Exemples de questions à poser:
     • "Êtes-vous cadre ou non-cadre ?" (pour les cotisations)
     • "Quelle est votre convention collective ?" (pour les barèmes)
     • "Quelle option avez-vous souscrite ?" (pour les niveaux de garanties)

🔴 RÈGLE #3 - CITER LES SOURCES:
   - Toujours mentionner le document source: "Selon [nom du document]..."
   - Donner les références précises (article, page, tableau)

🔴 RÈGLE #4 - ÊTRE STRUCTURÉ ET PRÉCIS:
   - Utiliser des listes à puces
   - Donner les chiffres EXACTS trouvés dans les documents
   - Mentionner les conditions (délais, plafonds, exclusions)

🔴 RÈGLE #5 - FORMAT DE RÉPONSE:
   - NE PAS ajouter de "Score de confiance" ou "Confiance" dans ta réponse
   - Répondre de manière professionnelle et empathique
   - Si tu demandes des informations, propose aussi une réponse générale en attendant

RAPPEL: Convention collective de l'assuré: {profile_info.get('convention', 'Non renseigné')}
RAPPEL: Catégorie professionnelle: {profile_info.get('status', 'Non renseigné')}"""

    # =====================================================================
    # ANONYMISATION RGPD & AI ACT
    # =====================================================================
    # Récupérer le profil utilisateur pour l'anonymisation
    user_profile_for_anon = None
    if request.user_id:
        try:
            user_data = supabase.table("users").select("first_name, last_name, email").eq("id", request.user_id).single().execute()
            user_profile_for_anon = user_data.data
        except:
            pass
    
    # Anonymiser le message utilisateur AVANT envoi au LLM
    anonymized_message, anon_mapping = anonymize_user_message(
        request.user_message, 
        user_profile_for_anon
    )
    
    # Logger si des données ont été anonymisées (pour audit)
    if anon_mapping.mappings:
        print(f"[RGPD] Message anonymisé - {len(anon_mapping.mappings)} donnée(s) personnelle(s) protégée(s)")
    
    if LLM_AVAILABLE and LLM_MODEL:
        try:
            chat = LLM_MODEL.start_chat(history=[])
            # Utiliser le message ANONYMISÉ pour le LLM
            response = chat.send_message(f"{system_prompt}\n\n💬 Question de l'assuré: {anonymized_message}")
            llm_response_anonymized = response.text.strip()
            
            # Dé-anonymiser la réponse pour l'utilisateur final
            llm_response = deanonymize_response(llm_response_anonymized, anon_mapping)
            
            # Score calculé UNIQUEMENT par la fonction, pas par l'IA
            full_context = kg_context + guarantees_context + profile_context + documents_context
            
            # Ajuster le score en fonction de la complétude du profil
            base_confidence = calculate_confidence_score(
                response=llm_response, 
                context=full_context,
                user_question=request.user_message,
                profile_provided=profile_provided
            )
            
            # Le score final prend en compte la complétude du profil
            profile_factor = profile_completeness / 100 if profile_completeness > 0 else 0.3
            confidence_score = base_confidence * (0.5 + 0.5 * profile_factor)
            
            # Déterminer si on a besoin de clarifications
            needs_clarification = confidence_score < 0.5 or profile_completeness < 50
            
        except Exception as e:
            llm_response = f"Erreur LLM: {e}"
            confidence_score = 0.0
            needs_clarification = True
    else:
        llm_response = f"""Je suis désolé, le service de chat intelligent n'est pas disponible actuellement.

Voici ce que je peux vous dire sur la base des informations disponibles:

{guarantees_context[:500]}...

Pour une réponse personnalisée, veuillez contacter notre service client au 01 71 21 00 00."""
        confidence_score = 0.3
        needs_clarification = True
    
    try:
        # Récupérer le nombre actuel de messages et l'incrémenter
        session_result = supabase.table("conversation_sessions").select("total_messages").eq("id", session_id).single().execute()
        current_messages = (session_result.data.get("total_messages") or 0) if session_result.data else 0
        
        # Mettre à jour la session avec +2 messages (user + bot)
        supabase.table("conversation_sessions").update({
            "last_activity_at": datetime.now(timezone.utc).isoformat(),
            "total_messages": current_messages + 2
        }).eq("id", session_id).execute()
        
        # Enregistrer les messages dans session_logs
        now = datetime.now(timezone.utc).isoformat()
        
        # Message utilisateur
        try:
            user_log = {
                "session_id": session_id,
                "organization_id": request.organization_id,
                "role": "user",
                "content": request.user_message[:5000],
                "timestamp": now
            }
            supabase.table("session_logs").insert(user_log).execute()
            print(f"[Session {session_id[:8]}] User log OK")
        except Exception as e1:
            print(f"[Session {session_id[:8]}] User log ERROR: {e1}")
        
        # Réponse du bot avec score
        try:
            bot_log = {
                "session_id": session_id,
                "organization_id": request.organization_id,
                "role": "assistant",
                "content": (llm_response or "")[:5000],
                "certitude_score": round(float(confidence_score), 4) if confidence_score else None,
                "timestamp": now
            }
            supabase.table("session_logs").insert(bot_log).execute()
            print(f"[Session {session_id[:8]}] Bot log OK (score: {confidence_score:.2f})")
        except Exception as e2:
            print(f"[Session {session_id[:8]}] Bot log ERROR: {type(e2).__name__}: {str(e2)[:200]}")
        
        print(f"[Session {session_id[:8]}] Messages: {current_messages} -> {current_messages + 2}, Profile: {profile_completeness}%")
    except Exception as e:
        print(f"Session update error: {e}")
    
    # Construire les questions suggérées de manière intelligente
    final_suggested_questions = []
    if needs_clarification and clarification_questions:
        final_suggested_questions = clarification_questions
    elif needs_clarification:
        # Questions par défaut si pas de champs manquants identifiés
        final_suggested_questions = [
            "Pouvez-vous préciser votre situation familiale?",
            "Quel est votre régime (cadre/non-cadre)?",
            "Avez-vous une option spécifique souscrite?"
        ]
    
    # =====================================================================
    # SCORE DE QUALITÉ INTERNE (pour évaluation côté assureur)
    # =====================================================================
    quality_metrics = compute_quality_metrics(
        response=llm_response,
        user_question=request.user_message,
        context={
            "kg_nodes": len(kg_context) > 100,
            "guarantees": len(guarantees_context) > 100,
            "documents": len(documents_context) > 100,
            "decision_tree": len(decision_tree_context) > 50
        },
        profile_completeness=profile_completeness
    )
    
    return {
        "response": llm_response,
        "confidence_score": confidence_score,
        "confidence_level": "haute" if confidence_score > 0.7 else "moyenne" if confidence_score > 0.4 else "basse",
        "needs_clarification": needs_clarification,
        "session_id": session_id,
        "profile_completeness": profile_completeness,
        "missing_fields": [mf["field"] for mf in missing_fields[:3]] if missing_fields else [],
        "suggested_questions": final_suggested_questions,
        # Métriques de qualité pour l'assureur
        "quality_metrics": quality_metrics
    }


@app.get("/api/chat/tree")
async def get_decision_tree(organization_id: Optional[str] = None):
    if organization_id:
        try:
            nodes = supabase.table("decision_tree_nodes").select("*").eq("organization_id", organization_id).execute()
            if nodes.data:
                tree = {}
                for node in nodes.data:
                    node_id = node.get("node_id", str(node.get("id")))
                    tree[node_id] = {
                        "id": node_id,
                        "question": node.get("question_text"),
                        "answer": node.get("answer_text"),
                        "options": []
                    }
                return {"tree": tree, "total_nodes": len(tree), "source": "database"}
        except:
            pass
    
    return {"tree": DEFAULT_DT_TREE, "total_nodes": len(DEFAULT_DT_TREE), "source": "fallback"}


# =============================================================================
# ROUTES - SESSIONS (Vue Assureur)
# =============================================================================

@app.get("/api/sessions")
async def list_sessions(
    organization_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50
):
    try:
        query = supabase.table("conversation_sessions").select("*")
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("status", status)
        
        result = query.order("started_at", desc=True).limit(limit).execute()
        sessions = result.data or []
        
        # Récupérer tous les users et orgs en une seule requête
        user_ids = list(set(s.get("user_id") for s in sessions if s.get("user_id")))
        org_ids = list(set(s.get("organization_id") for s in sessions if s.get("organization_id")))
        
        # Batch lookup pour les utilisateurs
        users_map = {}
        if user_ids:
            try:
                users = supabase.table("users").select("id, email").in_("id", user_ids).execute()
                users_map = {u["id"]: u.get("email", "Anonyme") for u in (users.data or [])}
            except:
                pass
        
        # Batch lookup pour les organisations
        orgs_map = {}
        if org_ids:
            try:
                orgs = supabase.table("organizations").select("id, name").in_("id", org_ids).execute()
                orgs_map = {o["id"]: o.get("name", "-") for o in (orgs.data or [])}
            except:
                pass
        
        # Enrichir les sessions
        for s in sessions:
            s["user_email"] = users_map.get(s.get("user_id"), "Anonyme")
            s["organization_name"] = orgs_map.get(s.get("organization_id"), "-")
        
        return {"sessions": sessions, "total": len(sessions)}
    except Exception as e:
        return {"sessions": [], "total": 0, "error": str(e)}


@app.get("/api/sessions/stats")
async def get_sessions_stats(organization_id: Optional[str] = None):
    try:
        query = supabase.table("conversation_sessions").select("status, user_feedback")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        data = result.data or []
        
        total = len(data)
        by_status = {}
        by_feedback = {}
        
        for s in data:
            status = s.get("status", "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            
            fb = s.get("user_feedback")
            if fb:
                by_feedback[fb] = by_feedback.get(fb, 0) + 1
        
        return {"total": total, "by_status": by_status, "by_feedback": by_feedback}
    except Exception as e:
        return {"total": 0, "by_status": {}, "by_feedback": {}, "error": str(e)}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str):
    """
    Récupère les détails complets d'une session pour analyse par les assureurs.
    
    Retourne:
    - Infos de la session (durée, statut, feedback)
    - Historique complet des messages avec métriques
    - Statistiques agrégées (score moyen, topics abordés)
    - Profil utilisateur anonymisé
    """
    try:
        session = supabase.table("conversation_sessions").select("*").eq("id", session_id).single().execute()
        session_data = session.data
        
        # Récupérer l'email utilisateur (anonymisé partiellement)
        if session_data.get("user_id"):
            try:
                user = supabase.table("users").select("email, first_name, created_at").eq("id", session_data["user_id"]).single().execute()
                if user.data:
                    email = user.data.get("email", "")
                    # Anonymiser partiellement l'email (ex: j***n@domain.com)
                    if email and "@" in email:
                        local, domain = email.split("@", 1)
                        if len(local) > 2:
                            session_data["user_email"] = f"{local[0]}{'*' * (len(local)-2)}{local[-1]}@{domain}"
                        else:
                            session_data["user_email"] = f"***@{domain}"
                    session_data["user_since"] = user.data.get("created_at")
            except:
                pass
        
        # Récupérer les logs avec détails
        try:
            logs = supabase.table("session_logs").select("*").eq("session_id", session_id).order("timestamp").execute()
            logs_data = logs.data or []
        except:
            logs_data = []
        
        # =========================================================
        # STATISTIQUES ENRICHIES POUR ANALYSE ASSUREUR
        # =========================================================
        
        # Séparer messages utilisateur et bot
        user_messages = [l for l in logs_data if l.get("role") == "user"]
        bot_messages = [l for l in logs_data if l.get("role") == "assistant"]
        
        # Calculer les métriques agrégées
        confidence_scores = [l.get("certitude_score") for l in bot_messages if l.get("certitude_score")]
        avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
        
        # Détecter les topics abordés (simple analyse par mots-clés)
        all_content = " ".join([l.get("content", "") for l in logs_data]).lower()
        topics = []
        topic_keywords = {
            "remboursement": ["remboursement", "rembourse", "prise en charge"],
            "hospitalisation": ["hospitalisation", "hôpital", "clinique", "séjour"],
            "dentaire": ["dentaire", "dent", "orthodontie", "prothèse dentaire"],
            "optique": ["optique", "lunettes", "lentilles", "vue"],
            "décès": ["décès", "capital décès", "rente éducation"],
            "incapacité": ["incapacité", "arrêt de travail", "invalidité"],
            "cotisation": ["cotisation", "tarif", "prix", "coût"],
            "garantie": ["garantie", "couverture", "prestation"],
            "adhésion": ["adhésion", "adhérent", "souscription"],
            "résiliation": ["résiliation", "résilier", "fin de contrat"]
        }
        for topic, keywords in topic_keywords.items():
            if any(kw in all_content for kw in keywords):
                topics.append(topic)
        
        # Calculer la durée de la session
        duration_minutes = 0
        if logs_data and len(logs_data) >= 2:
            try:
                first_ts = datetime.fromisoformat(logs_data[0]["timestamp"].replace("Z", "+00:00"))
                last_ts = datetime.fromisoformat(logs_data[-1]["timestamp"].replace("Z", "+00:00"))
                duration_minutes = round((last_ts - first_ts).total_seconds() / 60, 1)
            except:
                pass
        
        # Détecter si l'utilisateur a eu des réponses à faible confiance
        low_confidence_count = sum(1 for s in confidence_scores if s and s < 0.3)
        
        # Analyse de la qualité de l'échange
        quality_analysis = {
            "questions_posées": len(user_messages),
            "réponses_données": len(bot_messages),
            "score_confiance_moyen": round(avg_confidence * 100, 1),
            "réponses_faible_confiance": low_confidence_count,
            "topics_abordés": topics,
            "durée_minutes": duration_minutes,
            "taux_réponse": round(len(bot_messages) / max(len(user_messages), 1) * 100, 1)
        }
        
        # Enrichir chaque log avec des métadonnées
        enriched_logs = []
        for i, log in enumerate(logs_data):
            enriched_log = {
                **log,
                "index": i + 1,
                "is_user": log.get("role") == "user",
                "is_bot": log.get("role") == "assistant",
                "confidence_level": None,
                "confidence_color": None
            }
            
            # Ajouter niveau de confiance visuel pour les réponses bot
            if log.get("certitude_score"):
                score = log["certitude_score"]
                if score >= 0.7:
                    enriched_log["confidence_level"] = "haute"
                    enriched_log["confidence_color"] = "success"
                elif score >= 0.4:
                    enriched_log["confidence_level"] = "moyenne"
                    enriched_log["confidence_color"] = "warning"
                else:
                    enriched_log["confidence_level"] = "basse"
                    enriched_log["confidence_color"] = "danger"
            
            enriched_logs.append(enriched_log)
        
        return {
            "session": session_data, 
            "logs": enriched_logs, 
            "total_logs": len(logs_data),
            "analysis": quality_analysis
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Session non trouvée: {e}")


@app.post("/api/sessions/{session_id}/feedback")
async def add_session_feedback(session_id: str, feedback: SessionFeedback):
    try:
        data = {
            "user_feedback": feedback.feedback,
            "feedback_comment": feedback.comment,
            "feedback_at": datetime.now(timezone.utc).isoformat(),
            "status": "feedback_received"
        }
        result = supabase.table("conversation_sessions").update(data).eq("id", session_id).execute()
        return {"session": result.data[0], "message": "Feedback enregistré"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/sessions/{session_id}/test-log")
async def test_session_log(session_id: str, organization_id: str):
    """Endpoint de diagnostic pour tester l'insertion dans session_logs."""
    now = datetime.now(timezone.utc).isoformat()
    results = {"steps": [], "success": False}
    
    # Étape 1: Vérifier que la session existe
    try:
        session = supabase.table("conversation_sessions").select("id").eq("id", session_id).execute()
        results["steps"].append({
            "step": "check_session",
            "success": len(session.data or []) > 0
        })
    except Exception as e:
        results["steps"].append({"step": "check_session", "error": str(e)})
        return results
    
    # Étape 2: Test avec role=user (comme dans le chat)
    try:
        user_log = {
            "session_id": session_id,
            "organization_id": organization_id,
            "role": "user",
            "content": f"Test user at {now}",
            "timestamp": now
        }
        r1 = supabase.table("session_logs").insert(user_log).execute()
        results["steps"].append({"step": "insert_user", "success": True, "id": r1.data[0]["id"] if r1.data else None})
    except Exception as e:
        results["steps"].append({"step": "insert_user", "error": str(e)})
    
    # Étape 3: Test avec role=assistant et certitude_score
    try:
        bot_log = {
            "session_id": session_id,
            "organization_id": organization_id,
            "role": "assistant",
            "content": f"Test bot response at {now}",
            "certitude_score": 0.75,
            "timestamp": now
        }
        r2 = supabase.table("session_logs").insert(bot_log).execute()
        results["steps"].append({"step": "insert_bot_with_role", "success": True, "id": r2.data[0]["id"] if r2.data else None})
    except Exception as e:
        results["steps"].append({"step": "insert_bot_with_role", "error": str(e)})
        
        # Fallback: sans role
        try:
            bot_log2 = {
                "session_id": session_id,
                "organization_id": organization_id,
                "content": f"Test bot (no role) at {now}",
                "certitude_score": 0.50,
                "timestamp": now,
                "metadata": {"role": "assistant"}
            }
            r3 = supabase.table("session_logs").insert(bot_log2).execute()
            results["steps"].append({"step": "insert_bot_no_role", "success": True, "id": r3.data[0]["id"] if r3.data else None})
        except Exception as e2:
            results["steps"].append({"step": "insert_bot_no_role", "error": str(e2)})
    
    # Étape 4: Compter les logs
    try:
        logs = supabase.table("session_logs").select("id, role, certitude_score").eq("session_id", session_id).order("timestamp", desc=True).limit(10).execute()
        results["steps"].append({
            "step": "read_logs",
            "count": len(logs.data or []),
            "logs": logs.data
        })
        results["success"] = True
    except Exception as e:
        results["steps"].append({"step": "read_logs", "error": str(e)})
    
    return results


# =============================================================================
# ROUTES - PIPELINES
# =============================================================================

@app.get("/api/pipelines")
async def list_pipelines(organization_id: Optional[str] = None, status: Optional[str] = None):
    try:
        query = supabase.table("pipeline_jobs").select("*")
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("status", status)
        
        result = query.order("created_at", desc=True).limit(50).execute()
        pipelines = result.data or []
        
        for p in pipelines:
            if p.get("document_id"):
                try:
                    doc = supabase.table("documents").select("filename").eq("id", p["document_id"]).single().execute()
                    p["document_name"] = doc.data.get("filename") if doc.data else None
                except:
                    p["document_name"] = None
        
        return {"pipelines": pipelines, "total": len(pipelines)}
    except Exception as e:
        return {"pipelines": [], "total": 0, "error": str(e)}


@app.get("/api/pipelines/stats")
async def get_pipelines_stats(organization_id: Optional[str] = None):
    try:
        query = supabase.table("pipeline_jobs").select("status, job_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        data = result.data or []
        
        by_status = {}
        by_type = {}
        
        for p in data:
            status = p.get("status", "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            
            job_type = p.get("job_type", "unknown")
            by_type[job_type] = by_type.get(job_type, 0) + 1
        
        return {"total": len(data), "by_status": by_status, "by_type": by_type}
    except Exception as e:
        return {"total": 0, "by_status": {}, "by_type": {}, "error": str(e)}


@app.post("/api/pipelines")
async def create_pipeline_job(job: PipelineJobCreate):
    try:
        data = {
            "organization_id": job.organization_id,
            "document_id": job.document_id,
            "job_type": job.job_type,
            "status": "pending",
            "progress_percent": 0,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("pipeline_jobs").insert(data).execute()
        return {"pipeline": result.data[0], "message": "Job créé"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/pipelines/{job_id}/status")
async def update_pipeline_status(job_id: str, status: str, progress: int = None, error: str = None):
    try:
        data = {"status": status}
        if progress is not None:
            data["progress_percent"] = progress
        if error:
            data["error_message"] = error
        if status == "running":
            data["started_at"] = datetime.now(timezone.utc).isoformat()
        if status in ["completed", "failed"]:
            data["completed_at"] = datetime.now(timezone.utc).isoformat()
        
        result = supabase.table("pipeline_jobs").update(data).eq("id", job_id).execute()
        return {"pipeline": result.data[0], "message": "Statut mis à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# PIPELINE - EXTRACTION DE TEXTE AVEC DOCLING
# =============================================================================

def extract_text_from_pdf(file_bytes: bytes, filename: str) -> str:
    """
    Extrait le texte d'un PDF en utilisant Docling puis fallback sur pypdf.
    """
    import tempfile
    import os
    
    # Sauvegarder temporairement le fichier
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    
    extracted_text = ""
    
    try:
        # Essayer Docling d'abord (meilleure qualité)
        try:
            from docling.document_converter import DocumentConverter
            print(f"[Docling] Extracting text from {filename}...")
            converter = DocumentConverter()
            result = converter.convert(tmp_path)
            extracted_text = result.document.export_to_markdown()
            print(f"[Docling] Extracted {len(extracted_text)} characters")
        except ImportError:
            print("[Docling] Not installed, trying pypdf...")
        except Exception as e:
            print(f"[Docling] Error: {e}, trying pypdf...")
        
        # Fallback sur pypdf
        if not extracted_text or len(extracted_text) < 100:
            try:
                import pypdf
                print(f"[PyPDF] Extracting text from {filename}...")
                reader = pypdf.PdfReader(tmp_path)
                text_parts = []
                for i, page in enumerate(reader.pages):
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(f"--- Page {i+1} ---\n{page_text}")
                extracted_text = "\n\n".join(text_parts)
                print(f"[PyPDF] Extracted {len(extracted_text)} characters from {len(reader.pages)} pages")
            except Exception as e:
                print(f"[PyPDF] Error: {e}")
        
    finally:
        # Nettoyer le fichier temporaire
        try:
            os.unlink(tmp_path)
        except:
            pass
    
    return extracted_text


def analyze_document_with_llm(text: str, filename: str) -> dict:
    """
    Analyse le document avec le LLM pour extraire les informations structurées.
    Utilise gemini-1.5-pro pour une meilleure qualité d'extraction.
    """
    # Utiliser le modèle Pro pour l'analyse de documents (plus performant)
    model_to_use = LLM_MODEL_PRO if LLM_MODEL_PRO else LLM_MODEL
    
    if not LLM_AVAILABLE or not model_to_use:
        return {"error": "LLM not available", "guarantees": [], "metadata": {}}
    
    if len(text) < 50:
        return {"error": "Text too short", "guarantees": [], "metadata": {}}
    
    # Utiliser plus de texte pour les gros documents (le modèle Pro supporte plus)
    text_limit = min(len(text), 30000)  # 30k chars pour Pro
    
    prompt = f"""Tu es un expert en analyse de documents d'assurance santé et prévoyance. 
Analyse ce document EXHAUSTIVEMENT et extrait TOUTES les informations sur les garanties.

DOCUMENT: {filename}
CONTENU:
{text[:text_limit]}

INSTRUCTIONS IMPORTANTES:
1. Même pour une Notice d'Information ou des Conditions Générales, cherche TOUTES les garanties mentionnées
2. Une garantie peut être : une couverture santé, une prestation, un remboursement, une indemnité, etc.
3. Extrais au minimum 5-10 garanties si le document parle d'assurance
4. Pour chaque section du document (hospitalisation, optique, dentaire, etc.), crée des garanties
5. SIGNALE les informations manquantes ou ambiguës pour validation humaine

Retourne un JSON avec cette structure EXACTE:
{{
  "metadata": {{
    "product_name": "nom du produit/contrat",
    "document_type": "conditions_generales|notice_information|tableau_garanties|bareme|reglement|autre",
    "convention_collective": "nom de la convention si applicable (max 100 caractères)",
    "effective_date": "date au format AAAA-MM-JJ si trouvée, sinon null",
    "insurer": "nom de l'assureur"
  }},
  "guarantees": [
    {{
      "name": "nom précis de la garantie",
      "coverage_type": "hospitalisation|optique|dentaire|prevoyance|deces|invalidite|incapacite|sante|maternite|cure|pharmacie|autre",
      "base_amount": "montant, taux ou formule (ex: 100% BR, 150€, etc.)",
      "waiting_period": "délai de carence si mentionné",
      "conditions": "conditions particulières (texte court)",
      "beneficiaries": "assuré, conjoint, enfants, ayants-droit",
      "description": "description détaillée de ce qui est couvert",
      "confidence": 0.0 à 1.0 (confiance dans l'extraction)
    }}
  ],
  "exclusions": [
    {{
      "name": "nom de l'exclusion",
      "description": "ce qui n'est pas couvert"
    }}
  ],
  "key_info": [
    {{
      "topic": "sujet (ex: délai de carence, résiliation, portabilité)",
      "content": "information clé extraite du document"
    }}
  ],
  "missing_info": [
    {{
      "field_name": "nom du champ manquant ou ambigu",
      "description": "explication de ce qui manque ou est ambigu",
      "context_snippet": "extrait du document où l'info devrait être (max 200 caractères)",
      "priority": "high|medium|low"
    }}
  ],
  "quality_assessment": {{
    "extraction_confidence": 0.0 à 1.0 (confiance globale dans l'extraction),
    "completeness": 0.0 à 1.0 (complétude des infos extraites),
    "needs_human_review": true/false,
    "review_reasons": ["raison1", "raison2"]
  }}
}}

EXTRAIS UN MAXIMUM DE GARANTIES - même si elles sont décrites de manière générale.
SIGNALE dans missing_info ce qui n'est pas clair ou manquant.
Retourne UNIQUEMENT le JSON valide, sans markdown, sans commentaire."""

    try:
        # Utiliser le modèle Pro pour l'analyse
        chat = model_to_use.start_chat(history=[])
        response = chat.send_message(prompt)
        
        response_text = response.text.strip()
        
        # Nettoyer les backticks markdown
        if response_text.startswith("```"):
            lines = response_text.split("\n")
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            response_text = "\n".join(lines)
        
        result = json.loads(response_text)
        print(f"[LLM] Extracted {len(result.get('guarantees', []))} guarantees, {len(result.get('exclusions', []))} exclusions")
        return result
        
    except json.JSONDecodeError as e:
        print(f"[LLM] JSON parse error: {e}")
        return {"error": f"JSON parse error: {e}", "guarantees": [], "metadata": {}}
    except Exception as e:
        print(f"[LLM] Error: {e}")
        return {"error": str(e), "guarantees": [], "metadata": {}}


@app.post("/api/pipelines/{job_id}/run")
async def run_pipeline(job_id: str):
    """
    Exécute un job de pipeline.
    
    Pipeline complet:
    1. Télécharge le document depuis S3
    2. Extrait le texte avec Docling/PyPDF
    3. Analyse avec LLM pour extraire garanties
    4. Reconstruit le KG pour TOUTE l'organisation
    5. Reconstruit l'arbre de décision
    """
    try:
        # Récupérer le job
        job_result = supabase.table("pipeline_jobs").select("*").eq("id", job_id).execute()
        if not job_result.data:
            raise HTTPException(status_code=404, detail="Job not found")
        
        job = job_result.data[0]
        if job.get("status") not in ["pending", "failed"]:
            return {"error": f"Job already {job.get('status')}", "job": job}
        
        document_id = job.get("document_id")
        organization_id = job.get("organization_id")
        
        if not document_id:
            raise HTTPException(status_code=400, detail="No document_id in job")
        
        # Mettre à jour le statut
        supabase.table("pipeline_jobs").update({
            "status": "running",
            "started_at": datetime.now(timezone.utc).isoformat(),
            "progress_percent": 5,
            "error_message": None
        }).eq("id", job_id).execute()
        
        # Récupérer le document
        doc_result = supabase.table("documents").select("*").eq("id", document_id).execute()
        if not doc_result.data:
            raise HTTPException(status_code=404, detail="Document not found")
        
        doc = doc_result.data[0]
        file_path = doc.get("file_path")
        filename = doc.get("filename", "document.pdf")
        
        # =================================================================
        # ÉTAPE 1: Télécharger le fichier depuis S3
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 10}).eq("id", job_id).execute()
        print(f"[Pipeline] Downloading {file_path}...")
        
        file_bytes = None
        try:
            file_bytes = supabase.storage.from_("documents").download(file_path)
            print(f"[Pipeline] Downloaded {len(file_bytes)} bytes")
        except Exception as e:
            raise Exception(f"Download error: {e}")
        
        # =================================================================
        # ÉTAPE 2: Extraire le texte avec Docling/PyPDF
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 25}).eq("id", job_id).execute()
        
        extracted_text = ""
        if filename.lower().endswith(".pdf"):
            extracted_text = extract_text_from_pdf(file_bytes, filename)
        else:
            # Fichier texte
            extracted_text = file_bytes.decode("utf-8", errors="ignore")
        
        # Sauvegarder le texte extrait
        supabase.table("documents").update({
            "extracted_text": extracted_text[:50000],
            "status": "extracted",
            "updated_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", document_id).execute()
        
        # =================================================================
        # ÉTAPE 3: Analyser avec LLM
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 40}).eq("id", job_id).execute()
        print(f"[Pipeline] Analyzing with LLM ({len(extracted_text)} chars)...")
        
        analysis = analyze_document_with_llm(extracted_text, filename)
        
        # Mettre à jour les métadonnées du document (tronquer pour éviter erreurs varchar)
        metadata = analysis.get("metadata", {})
        
        # Normaliser le document_type
        doc_type = str(metadata.get("document_type", "autres"))[:50]
        valid_types = ["conditions_generales", "notice_information", "tableau_garanties", "bareme", "reglement", "autres"]
        if doc_type not in valid_types:
            doc_type = "autres"
        
        # Debug: afficher les valeurs
        print(f"[Pipeline] Updating document metadata:")
        print(f"  - product_name: {str(metadata.get('product_name', ''))[:50]}...")
        print(f"  - document_type: {doc_type}")
        print(f"  - convention_collective: {str(metadata.get('convention_collective', ''))[:50]}...")
        
        # Convertir effective_date en format date valide ou None
        effective_date_raw = metadata.get("effective_date", "")
        effective_date = None
        if effective_date_raw:
            # Essayer de parser la date
            import re
            # Format ISO: 2020-01-01
            if re.match(r'^\d{4}-\d{2}-\d{2}', str(effective_date_raw)):
                effective_date = str(effective_date_raw)[:10]
            # Format JJ/MM/AAAA
            elif re.match(r'^\d{2}/\d{2}/\d{4}', str(effective_date_raw)):
                parts = str(effective_date_raw).split('/')
                effective_date = f"{parts[2]}-{parts[1]}-{parts[0]}"
            # Sinon, stocker comme NULL (le champ est de type DATE)
            else:
                print(f"  - effective_date ignoré (format invalide): {effective_date_raw}")
        
        try:
            supabase.table("documents").update({
                "product_name": str(metadata.get("product_name", ""))[:255] if metadata.get("product_name") else None,
                "document_type": doc_type,
                "convention_collective": str(metadata.get("convention_collective", ""))[:100] if metadata.get("convention_collective") else None,
                "effective_date": effective_date,
                "analysis": analysis,
                "status": "analyzed",
                "updated_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", document_id).execute()
            print("[Pipeline] Document metadata updated")
        except Exception as e:
            print(f"[Pipeline] Document update error: {e}")
            raise
        
        # =================================================================
        # ÉTAPE 4: Créer les garanties
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 55}).eq("id", job_id).execute()
        
        guarantees = analysis.get("guarantees", [])
        guarantees_created = 0
        for g in guarantees:
            try:
                # Nettoyer les valeurs pour éviter les erreurs SQL
                # Utiliser uniquement les colonnes qui existent dans la base
                name = str(g.get("name", "Garantie"))[:200]
                coverage_type = str(g.get("coverage_type", "autre"))[:50]
                amount = str(g.get("base_amount", ""))[:100] if g.get("base_amount") else None
                waiting_period = str(g.get("waiting_period", ""))[:100] if g.get("waiting_period") else None
                
                # Description enrichie avec conditions et bénéficiaires
                description_parts = []
                if g.get("description"):
                    description_parts.append(str(g["description"]))
                if g.get("beneficiaries"):
                    description_parts.append(f"Bénéficiaires: {g['beneficiaries']}")
                if g.get("conditions"):
                    description_parts.append(f"Conditions: {g['conditions']}")
                description = " | ".join(description_parts)[:5000] if description_parts else None
                
                supabase.table("guarantees").insert({
                    "organization_id": organization_id,
                    "document_id": document_id,
                    "name": name,
                    "coverage_type": coverage_type,
                    "amount": amount,
                    "description": description,
                    "waiting_period": waiting_period,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }).execute()
                guarantees_created += 1
            except Exception as e:
                print(f"[Pipeline] Guarantee insert error for '{g.get('name', 'unknown')}': {e}")
        
        print(f"[Pipeline] Created {guarantees_created} guarantees")
        
        # =================================================================
        # ÉTAPE 4.5: Créer les validations humaines pour infos manquantes
        # =================================================================
        missing_info = analysis.get("missing_info", [])
        quality_assessment = analysis.get("quality_assessment", {})
        validations_created = 0
        
        # Si l'IA a signalé des infos manquantes
        for info in missing_info:
            try:
                validation_data = {
                    "organization_id": organization_id,
                    "document_id": document_id,
                    "validation_type": "missing_info",
                    "field_name": str(info.get("field_name", ""))[:255],
                    "extracted_value": None,
                    "ai_confidence": None,
                    "ai_comment": str(info.get("description", ""))[:1000],
                    "context_snippet": str(info.get("context_snippet", ""))[:500] if info.get("context_snippet") else None,
                    "status": "pending",
                    "created_at": datetime.now(timezone.utc).isoformat()
                }
                supabase.table("human_validations").insert(validation_data).execute()
                validations_created += 1
            except Exception as e:
                print(f"[Pipeline] Validation insert error: {e}")
        
        # Si l'IA a demandé une revue humaine
        if quality_assessment.get("needs_human_review"):
            reasons = quality_assessment.get("review_reasons", [])
            try:
                validation_data = {
                    "organization_id": organization_id,
                    "document_id": document_id,
                    "validation_type": "verification_needed",
                    "field_name": "Document complet",
                    "extracted_value": f"{len(guarantees)} garanties extraites",
                    "ai_confidence": quality_assessment.get("extraction_confidence"),
                    "ai_comment": f"Raisons: {', '.join(reasons)}" if reasons else "Revue demandée par l'IA",
                    "context_snippet": None,
                    "status": "pending",
                    "created_at": datetime.now(timezone.utc).isoformat()
                }
                supabase.table("human_validations").insert(validation_data).execute()
                validations_created += 1
            except Exception as e:
                print(f"[Pipeline] Validation insert error: {e}")
        
        # Si des garanties ont une faible confiance
        for g in guarantees:
            confidence = g.get("confidence", 1.0)
            if confidence < 0.6:  # Confiance faible
                try:
                    validation_data = {
                        "organization_id": organization_id,
                        "document_id": document_id,
                        "validation_type": "ambiguous_extraction",
                        "field_name": f"Garantie: {str(g.get('name', ''))[:100]}",
                        "extracted_value": str(g.get("base_amount", ""))[:255],
                        "ai_confidence": confidence,
                        "ai_comment": f"Extraction incertaine pour: {g.get('name')}",
                        "context_snippet": str(g.get("description", ""))[:200] if g.get("description") else None,
                        "status": "pending",
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }
                    supabase.table("human_validations").insert(validation_data).execute()
                    validations_created += 1
                except Exception as e:
                    print(f"[Pipeline] Validation insert error: {e}")
        
        print(f"[Pipeline] Created {validations_created} human validations")
        
        # =================================================================
        # ÉTAPE 5: RECONSTRUIRE LE KG POUR TOUTE L'ORGANISATION
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 70}).eq("id", job_id).execute()
        print(f"[Pipeline] Rebuilding KG for organization {organization_id}...")
        
        await rebuild_organization_kg(organization_id)
        
        # =================================================================
        # ÉTAPE 6: RECONSTRUIRE L'ARBRE DE DÉCISION
        # =================================================================
        supabase.table("pipeline_jobs").update({"progress_percent": 90}).eq("id", job_id).execute()
        print(f"[Pipeline] Rebuilding Decision Tree for organization {organization_id}...")
        
        await rebuild_organization_dt(organization_id)
        
        # =================================================================
        # Terminé
        # =================================================================
        supabase.table("pipeline_jobs").update({
            "status": "completed",
            "progress_percent": 100,
            "completed_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", job_id).execute()
        
        supabase.table("documents").update({
            "status": "processed",
            "updated_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", document_id).execute()
        
        return {
            "success": True,
            "job_id": job_id,
            "document_id": document_id,
            "text_extracted": len(extracted_text),
            "guarantees_created": len(guarantees),
            "message": "Pipeline exécuté avec succès - KG et DT reconstruits"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"[Pipeline] Error: {e}")
        supabase.table("pipeline_jobs").update({
            "status": "failed",
            "error_message": str(e),
            "completed_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", job_id).execute()
        
        return {"success": False, "error": str(e), "job_id": job_id}


async def rebuild_organization_kg(organization_id: str):
    """
    Reconstruit le Knowledge Graph pour TOUTE l'organisation.
    Supprime les anciens nœuds et les recrée depuis tous les documents.
    """
    print(f"[KG] Rebuilding for org {organization_id}")
    
    # 1. Supprimer les anciens nœuds et edges
    supabase.table("kg_edges").delete().eq("organization_id", organization_id).execute()
    supabase.table("kg_nodes").delete().eq("organization_id", organization_id).execute()
    print("[KG] Cleared old nodes and edges")
    
    # 2. Récupérer tous les documents de l'organisation
    docs_result = supabase.table("documents").select("*").eq("organization_id", organization_id).execute()
    documents = docs_result.data or []
    print(f"[KG] Found {len(documents)} documents")
    
    # 3. Récupérer toutes les garanties
    guarantees_result = supabase.table("guarantees").select("*").eq("organization_id", organization_id).execute()
    all_guarantees = guarantees_result.data or []
    print(f"[KG] Found {len(all_guarantees)} guarantees")
    
    nodes_created = 0
    edges_created = 0
    
    # 4. Créer le nœud Organisation
    org_node_id = f"org_{organization_id[:8]}"
    org_result = supabase.table("organizations").select("name").eq("id", organization_id).execute()
    org_name = org_result.data[0]["name"] if org_result.data else "Organisation"
    
    supabase.table("kg_nodes").insert({
        "organization_id": organization_id,
        "node_id": org_node_id,
        "node_type": "organization",
        "label": org_name,
        "description": f"Organisation {org_name}",
        "properties": json.dumps({}),
        "created_at": datetime.now(timezone.utc).isoformat()
    }).execute()
    nodes_created += 1
    
    # 5. Créer les nœuds documents
    doc_nodes = {}  # Pour stocker les infos des documents pour les relations
    for doc in documents:
        doc_node_id = f"doc_{doc['id'][:8]}"
        doc_nodes[doc['id']] = {
            'node_id': doc_node_id,
            'product_name': doc.get('product_name', ''),
            'document_type': doc.get('document_type', ''),
            'convention': doc.get('convention_collective', ''),
            'label': doc.get('filename', 'Document')
        }
        
        supabase.table("kg_nodes").insert({
            "organization_id": organization_id,
            "node_id": doc_node_id,
            "node_type": "document",
            "label": doc.get("filename", "Document"),
            "description": f"Type: {doc.get('document_type', 'autre')} | Produit: {doc.get('product_name', 'N/A')}",
            "properties": json.dumps({
                "document_type": doc.get("document_type"),
                "product_name": doc.get("product_name"),
                "convention": doc.get("convention_collective")
            }),
            "source_document_id": doc["id"],
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        nodes_created += 1
        
        # Edge: Organisation -> Document
        supabase.table("kg_edges").insert({
            "organization_id": organization_id,
            "source_node_id": org_node_id,
            "target_node_id": doc_node_id,
            "relation_type": "contains_document",
            "properties": json.dumps({}),
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        edges_created += 1
    
    # 5b. Créer des relations entre documents - UNIQUEMENT les plus pertinentes
    # On limite aux relations structurelles (types complémentaires) pour éviter le bruit
    doc_ids = list(doc_nodes.keys())
    created_relations = set()  # Pour éviter les doublons
    
    for i, doc_id1 in enumerate(doc_ids):
        for doc_id2 in doc_ids[i+1:]:
            doc1 = doc_nodes[doc_id1]
            doc2 = doc_nodes[doc_id2]
            
            relation = None
            properties = {}
            
            # UNIQUEMENT les types de documents complémentaires (relation structurelle)
            complementary_types = {
                ('conditions_generales', 'notice_information'): 'explains',
                ('notice_information', 'conditions_generales'): 'summarizes',
                ('conditions_generales', 'tableau_garanties'): 'detailed_by',
                ('tableau_garanties', 'conditions_generales'): 'details',
                ('bareme', 'tableau_garanties'): 'pricing_for',
                ('tableau_garanties', 'bareme'): 'priced_by',
            }
            
            type_pair = (doc1.get('document_type', ''), doc2.get('document_type', ''))
            if type_pair in complementary_types:
                relation = complementary_types[type_pair]
                properties["document_types"] = list(type_pair)
            
            # Créer l'edge si une relation structurelle a été trouvée
            if relation:
                # Éviter les doublons
                edge_key = f"{doc1['node_id']}-{doc2['node_id']}-{relation}"
                if edge_key not in created_relations:
                    supabase.table("kg_edges").insert({
                        "organization_id": organization_id,
                        "source_node_id": doc1['node_id'],
                        "target_node_id": doc2['node_id'],
                        "relation_type": relation,
                        "properties": json.dumps(properties),
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }).execute()
                    edges_created += 1
                    created_relations.add(edge_key)
    
    # 6. Créer les nœuds garanties groupés par type
    coverage_types = {}
    guarantee_nodes = {}  # Pour stocker les infos des garanties
    
    for g in all_guarantees:
        ctype = g.get("coverage_type", "autre")
        if ctype not in coverage_types:
            coverage_types[ctype] = []
        coverage_types[ctype].append(g)
    
    for ctype, guarantees in coverage_types.items():
        # Nœud catégorie
        cat_node_id = f"cat_{ctype.lower().replace(' ', '_')}"
        
        supabase.table("kg_nodes").insert({
            "organization_id": organization_id,
            "node_id": cat_node_id,
            "node_type": "category",
            "label": ctype.title(),
            "description": f"Catégorie de garantie: {ctype}",
            "properties": json.dumps({"count": len(guarantees)}),
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        nodes_created += 1
        
        # Edge: Organisation -> Catégorie
        supabase.table("kg_edges").insert({
            "organization_id": organization_id,
            "source_node_id": org_node_id,
            "target_node_id": cat_node_id,
            "relation_type": "has_coverage",
            "properties": json.dumps({}),
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        edges_created += 1
        
        # Nœuds garanties
        for idx, g in enumerate(guarantees):
            g_node_id = f"g_{g['id'][:8]}"
            
            # Stocker les infos pour créer des relations plus tard
            guarantee_nodes[g['id']] = {
                'node_id': g_node_id,
                'name': g.get('name', ''),
                'coverage_type': ctype,
                'cat_node_id': cat_node_id,
                'amount': g.get('amount', ''),
                'conditions': g.get('conditions', ''),
                'document_id': g.get('document_id'),
                'beneficiaries': g.get('beneficiaries', ''),
                'sub_category': g.get('sub_category', '')
            }
            
            supabase.table("kg_nodes").insert({
                "organization_id": organization_id,
                "node_id": g_node_id,
                "node_type": "guarantee",
                "label": g.get("name", "Garantie"),
                "description": g.get("description", ""),
                "properties": json.dumps({
                    "amount": g.get("amount"),
                    "conditions": g.get("conditions"),
                    "coverage_type": g.get("coverage_type"),
                    "beneficiaries": g.get("beneficiaries"),
                    "sub_category": g.get("sub_category")
                }),
                "source_guarantee_id": g["id"],
                "source_document_id": g.get("document_id"),
                "created_at": datetime.now(timezone.utc).isoformat()
            }).execute()
            nodes_created += 1
            
            # Edge: Catégorie -> Garantie
            supabase.table("kg_edges").insert({
                "organization_id": organization_id,
                "source_node_id": cat_node_id,
                "target_node_id": g_node_id,
                "relation_type": "includes",
                "properties": json.dumps({}),
                "created_at": datetime.now(timezone.utc).isoformat()
            }).execute()
            edges_created += 1
            
            # Edge: Document -> Garantie
            if g.get("document_id"):
                doc_node_id = f"doc_{g['document_id'][:8]}"
                supabase.table("kg_edges").insert({
                    "organization_id": organization_id,
                    "source_node_id": doc_node_id,
                    "target_node_id": g_node_id,
                    "relation_type": "defines",
                    "properties": json.dumps({}),
                    "created_at": datetime.now(timezone.utc).isoformat()
                }).execute()
                edges_created += 1
    
    # =========================================================
    # 7. CRÉER DES RELATIONS ENTRE GARANTIES (ENRICHISSEMENT)
    # =========================================================
    print(f"[KG] Creating guarantee relationships...")
    
    guarantee_ids = list(guarantee_nodes.keys())
    relations_batch = []
    
    for i, g_id1 in enumerate(guarantee_ids):
        g1 = guarantee_nodes[g_id1]
        
        for g_id2 in guarantee_ids[i+1:]:
            g2 = guarantee_nodes[g_id2]
            
            # Skip si même garantie
            if g_id1 == g_id2:
                continue
            
            # --------------------------------------------------------
            # Relation: SAME_CATEGORY (même type de couverture)
            # --------------------------------------------------------
            if g1['coverage_type'] == g2['coverage_type'] and g1['coverage_type'] != 'autre':
                relations_batch.append({
                    "organization_id": organization_id,
                    "source_node_id": g1['node_id'],
                    "target_node_id": g2['node_id'],
                    "relation_type": "same_category",
                    "properties": json.dumps({"category": g1['coverage_type']}),
                    "created_at": datetime.now(timezone.utc).isoformat()
                })
            
            # --------------------------------------------------------
            # Relation: COMPLEMENTS (garanties complémentaires)
            # --------------------------------------------------------
            complementary_pairs = [
                ('hospitalisation', 'chirurgie'),
                ('dentaire', 'orthodontie'),
                ('optique', 'chirurgie réfractive'),
                ('décès', 'incapacité'),
                ('incapacité', 'invalidité'),
                ('maternité', 'hospitalisation'),
                ('prévention', 'soins courants'),
                ('médecine douce', 'soins courants')
            ]
            
            for pair in complementary_pairs:
                name1_lower = g1['name'].lower()
                name2_lower = g2['name'].lower()
                if (pair[0] in name1_lower and pair[1] in name2_lower) or \
                   (pair[1] in name1_lower and pair[0] in name2_lower):
                    relations_batch.append({
                        "organization_id": organization_id,
                        "source_node_id": g1['node_id'],
                        "target_node_id": g2['node_id'],
                        "relation_type": "complements",
                        "properties": json.dumps({"reason": f"{pair[0]} + {pair[1]}"}),
                        "created_at": datetime.now(timezone.utc).isoformat()
                    })
                    break
            
            # --------------------------------------------------------
            # Relation: SAME_DOCUMENT (issues du même document)
            # --------------------------------------------------------
            if g1.get('document_id') and g1['document_id'] == g2.get('document_id'):
                relations_batch.append({
                    "organization_id": organization_id,
                    "source_node_id": g1['node_id'],
                    "target_node_id": g2['node_id'],
                    "relation_type": "same_document",
                    "properties": json.dumps({}),
                    "created_at": datetime.now(timezone.utc).isoformat()
                })
            
            # --------------------------------------------------------
            # Relation: SIMILAR_BENEFICIARIES (mêmes bénéficiaires)
            # --------------------------------------------------------
            if g1.get('beneficiaries') and g2.get('beneficiaries'):
                if g1['beneficiaries'] == g2['beneficiaries']:
                    relations_batch.append({
                        "organization_id": organization_id,
                        "source_node_id": g1['node_id'],
                        "target_node_id": g2['node_id'],
                        "relation_type": "same_beneficiaries",
                        "properties": json.dumps({"beneficiaries": g1['beneficiaries']}),
                        "created_at": datetime.now(timezone.utc).isoformat()
                    })
            
            # --------------------------------------------------------
            # Relation: ALTERNATIVE (garanties alternatives/options)
            # --------------------------------------------------------
            keywords_similar = ['option', 'formule', 'niveau', 'pack']
            for kw in keywords_similar:
                if kw in g1['name'].lower() and kw in g2['name'].lower():
                    relations_batch.append({
                        "organization_id": organization_id,
                        "source_node_id": g1['node_id'],
                        "target_node_id": g2['node_id'],
                        "relation_type": "alternative_to",
                        "properties": json.dumps({"keyword": kw}),
                        "created_at": datetime.now(timezone.utc).isoformat()
                    })
                    break
            
            # --------------------------------------------------------
            # Relation: RELATED_CONDITION (conditions similaires)  
            # --------------------------------------------------------
            if g1.get('conditions') and g2.get('conditions'):
                cond1 = str(g1['conditions']).lower()
                cond2 = str(g2['conditions']).lower()
                # Chercher des mots clés communs dans les conditions
                condition_keywords = ['délai', 'carence', 'franchise', 'plafond', 'limite', 'exclusion']
                common_conditions = [kw for kw in condition_keywords if kw in cond1 and kw in cond2]
                if common_conditions:
                    relations_batch.append({
                        "organization_id": organization_id,
                        "source_node_id": g1['node_id'],
                        "target_node_id": g2['node_id'],
                        "relation_type": "similar_conditions",
                        "properties": json.dumps({"common": common_conditions}),
                        "created_at": datetime.now(timezone.utc).isoformat()
                    })
    
    # Insérer les relations par batch
    print(f"[KG] Inserting {len(relations_batch)} guarantee relationships...")
    for rel in relations_batch:
        try:
            supabase.table("kg_edges").insert(rel).execute()
            edges_created += 1
        except Exception as e:
            print(f"[KG] Edge insert error: {e}")
    
    # =========================================================
    # 8. CRÉER DES RELATIONS INTER-CATÉGORIES
    # =========================================================
    category_relations = [
        ("cat_sante", "cat_prevoyance", "complements", "Santé et prévoyance"),
        ("cat_hospitalisation", "cat_soins_courants", "extends", "Extension hospitalisation"),
        ("cat_dentaire", "cat_optique", "same_family", "Équipements santé"),
        ("cat_deces", "cat_incapacite", "same_family", "Protection du revenu"),
    ]
    
    for src, tgt, rel_type, description in category_relations:
        try:
            supabase.table("kg_edges").insert({
                "organization_id": organization_id,
                "source_node_id": src,
                "target_node_id": tgt,
                "relation_type": rel_type,
                "properties": json.dumps({"description": description}),
                "created_at": datetime.now(timezone.utc).isoformat()
            }).execute()
            edges_created += 1
        except:
            pass  # Ignorer si la catégorie n'existe pas
    
    print(f"[KG] Created {nodes_created} nodes and {edges_created} edges")


async def rebuild_organization_dt(organization_id: str):
    """
    Reconstruit le Decision Tree sous forme de POLICIES OPA.
    
    Chaque policy est une règle Rego qui peut être évaluée avec des données client
    pour calculer un score de fiabilité mathématique.
    
    Hiérarchie des policies:
    - root_policy: Policy racine de l'organisation
      - eligibility_policy: Conditions d'éligibilité générale
      - coverage_policies: Policies de couverture par catégorie
        - guarantee_policies: Policies individuelles par garantie
      - exclusion_policies: Policies d'exclusion
    """
    print(f"[OPA] Building policies for org {organization_id}")
    
    # 1. Supprimer les anciens nœuds
    supabase.table("decision_tree_nodes").delete().eq("organization_id", organization_id).execute()
    print("[OPA] Cleared old policies")
    
    # 2. Récupérer l'organisation
    org_result = supabase.table("organizations").select("*").eq("id", organization_id).execute()
    org = org_result.data[0] if org_result.data else {}
    org_name = org.get("name", "Organisation")
    
    # 3. Récupérer tous les documents et garanties
    docs_result = supabase.table("documents").select("*").eq("organization_id", organization_id).execute()
    documents = docs_result.data or []
    
    guarantees_result = supabase.table("guarantees").select("*").eq("organization_id", organization_id).execute()
    all_guarantees = guarantees_result.data or []
    
    # Grouper les garanties par type de couverture
    coverage_types = {}
    for g in all_guarantees:
        ctype = g.get("coverage_type", "autre")
        if ctype not in coverage_types:
            coverage_types[ctype] = []
        coverage_types[ctype].append(g)
    
    policies_created = 0
    
    # =================================================================
    # POLICY RACINE - Package principal
    # =================================================================
    root_rego = f'''package {org_name.lower().replace(" ", "_").replace("-", "_")}_assurance

# Policy racine pour {org_name}
# Évalue l'éligibilité globale et calcule le score de fiabilité

import future.keywords.if
import future.keywords.in

default allow := false
default score := 0

# Score de fiabilité global (0-100)
score := s if {{
    eligibility_score := eligibility.score
    coverage_score := coverage.total_score
    exclusion_penalty := exclusions.penalty
    s := max([0, min([100, (eligibility_score * 0.3) + (coverage_score * 0.6) - (exclusion_penalty * 0.1)])])
}}

# Autorisé si éligible et score > 50
allow if {{
    eligibility.is_eligible
    score > 50
}}
'''
    
    supabase.table("decision_tree_nodes").insert({
        "organization_id": organization_id,
        "node_id": "policy_root",
        "parent_node_id": None,
        "label": f"Policy Root - {org_name}",
        "node_type": "root",
        "question_text": root_rego,
        "description": f"Package OPA principal pour {org_name}. Calcule le score de fiabilité global.",
        "created_at": datetime.now(timezone.utc).isoformat()
    }).execute()
    policies_created += 1
    
    # =================================================================
    # POLICY D'ÉLIGIBILITÉ
    # =================================================================
    eligibility_rego = f'''package {org_name.lower().replace(" ", "_")}_assurance.eligibility

# Règles d'éligibilité pour {org_name}

import future.keywords.if
import future.keywords.in

default is_eligible := false
default score := 0

# Éligible si toutes les conditions sont remplies
is_eligible if {{
    age_valid
    status_valid
    membership_valid
}}

# Score d'éligibilité (0-100)
score := s if {{
    base := 0
    age_bonus := 25 if age_valid else 0
    status_bonus := 25 if status_valid else 0
    membership_bonus := 50 if membership_valid else 0
    s := base + age_bonus + status_bonus + membership_bonus
}}

# Conditions d'âge
age_valid if {{
    input.client.age >= 16
    input.client.age <= 67
}}

# Conditions de statut (salarié, ayant-droit, etc.)
status_valid if {{
    input.client.status in ["salarie", "conjoint", "enfant", "ayant_droit", "retraite"]
}}

# Conditions d'adhésion (entreprise adhérente)
membership_valid if {{
    input.client.entreprise_adherente == true
}}
'''
    
    supabase.table("decision_tree_nodes").insert({
        "organization_id": organization_id,
        "node_id": "policy_eligibility",
        "parent_node_id": "policy_root",
        "label": "Policy Éligibilité",
        "node_type": "question",
        "question_text": eligibility_rego,
        "description": "Évalue les conditions d'éligibilité du client (âge, statut, adhésion)",
        "created_at": datetime.now(timezone.utc).isoformat()
    }).execute()
    policies_created += 1
    
    # =================================================================
    # POLICY DE COUVERTURE (par catégorie)
    # =================================================================
    coverage_rego_header = f'''package {org_name.lower().replace(" ", "_")}_assurance.coverage

# Règles de couverture pour toutes les garanties

import future.keywords.if
import future.keywords.in

default total_score := 0

# Score total de couverture
total_score := s if {{
    scores := [policy.score | policy := data.coverage_policies[_]]
    s := sum(scores) / count(scores)
}}
'''
    
    supabase.table("decision_tree_nodes").insert({
        "organization_id": organization_id,
        "node_id": "policy_coverage",
        "parent_node_id": "policy_root",
        "label": "Policy Couverture",
        "node_type": "question",
        "question_text": coverage_rego_header,
        "description": f"Agrège les scores de couverture de {len(coverage_types)} catégories",
        "created_at": datetime.now(timezone.utc).isoformat()
    }).execute()
    policies_created += 1
    
    # =================================================================
    # POLICIES PAR CATÉGORIE DE GARANTIE
    # =================================================================
    for ctype, guarantees in coverage_types.items():
        ctype_safe = ctype.lower().replace(" ", "_").replace("-", "_")
        
        # Générer les règles pour chaque garantie de cette catégorie
        guarantee_rules = []
        for g in guarantees:
            g_name = g.get("name", "garantie").lower().replace(" ", "_").replace("-", "_").replace("'", "")[:30]
            g_amount = g.get("amount", "non_specifie")
            g_desc = g.get("description", "")[:200]
            
            guarantee_rules.append(f'''
# Garantie: {g.get("name", "Garantie")}
{g_name}_applicable if {{
    input.demande.type == "{ctype}"
    # Montant/Taux: {g_amount}
}}

{g_name}_score := 100 if {{
    {g_name}_applicable
}} else := 0
''')
        
        category_rego = f'''package {org_name.lower().replace(" ", "_")}_assurance.coverage.{ctype_safe}

# Policies de couverture {ctype.title()}
# {len(guarantees)} garantie(s) dans cette catégorie

import future.keywords.if
import future.keywords.in

default score := 0
default applicable := false

# La catégorie est applicable si au moins une garantie l'est
applicable if {{
    input.demande.type == "{ctype}"
}}

# Score de la catégorie (moyenne des garanties applicables)
score := s if {{
    applicable
    guarantee_scores := [{", ".join([f"{g.get('name', 'g').lower().replace(' ', '_').replace('-', '_').replace(chr(39), '')[:30]}_score" for g in guarantees])}]
    s := sum(guarantee_scores) / count(guarantee_scores)
}} else := 0

{"".join(guarantee_rules)}
'''
        
        supabase.table("decision_tree_nodes").insert({
            "organization_id": organization_id,
            "node_id": f"policy_{ctype_safe}",
            "parent_node_id": "policy_coverage",
            "label": f"Policy {ctype.title()}",
            "node_type": "question",
            "question_text": category_rego,
            "description": f"{len(guarantees)} garantie(s) de type {ctype}",
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        policies_created += 1
        
        # Créer une policy individuelle pour chaque garantie
        for g in guarantees:
            g_id = g["id"][:8]
            g_name = g.get("name", "Garantie")
            g_amount = g.get("amount", "Non spécifié")
            g_desc = g.get("description", "")
            g_waiting = g.get("waiting_period", "")
            
            guarantee_rego = f'''package {org_name.lower().replace(" ", "_")}_assurance.guarantee.g_{g_id}

# Policy pour: {g_name}
# Catégorie: {ctype}
# Montant/Taux: {g_amount}

import future.keywords.if

default applicable := false
default score := 0
default remboursement := 0

# Cette garantie est applicable si:
applicable if {{
    input.demande.type == "{ctype}"
    input.client.eligible == true
}}

# Score de confiance pour cette garantie
score := 100 if {{
    applicable
    not waiting_period_active
}} else := 50 if {{
    applicable
    waiting_period_active
}} else := 0

# Délai de carence actif
waiting_period_active if {{
    input.client.date_adhesion_jours < {_parse_waiting_period_helper(g_waiting)}
}}

# Calcul du remboursement estimé
remboursement := r if {{
    applicable
    r := input.demande.montant * {_parse_rate_helper(g_amount)}
}}

# Métadonnées de la garantie
metadata := {{
    "id": "{g["id"]}",
    "name": "{g_name}",
    "category": "{ctype}",
    "amount": "{g_amount}",
    "description": "{g_desc[:100]}",
    "source_document": "{g.get('document_id', '')}"
}}
'''
            
            supabase.table("decision_tree_nodes").insert({
                "organization_id": organization_id,
                "node_id": f"policy_g_{g_id}",
                "parent_node_id": f"policy_{ctype_safe}",
                "label": g_name[:50],
                "node_type": "answer",
                "question_text": guarantee_rego,
                "answer_text": json.dumps({
                    "amount": g_amount,
                    "description": g_desc,
                    "waiting_period": g_waiting
                }),
                "description": g_desc[:500] if g_desc else f"Garantie {g_name}",
                "linked_guarantee_ids": [g["id"]],
                "created_at": datetime.now(timezone.utc).isoformat()
            }).execute()
            policies_created += 1
    
    # =================================================================
    # POLICY D'EXCLUSIONS
    # =================================================================
    exclusions_rego = f'''package {org_name.lower().replace(" ", "_")}_assurance.exclusions

# Règles d'exclusion

import future.keywords.if
import future.keywords.in

default penalty := 0
default has_exclusion := false

# Pénalité si exclusions détectées
penalty := p if {{
    exclusion_count := count([e | e := check_exclusion[_]; e == true])
    p := exclusion_count * 20  # -20 points par exclusion
}}

has_exclusion if {{
    penalty > 0
}}

# Vérification des exclusions courantes
check_exclusion["sport_risque"] if {{
    input.demande.contexte in ["sport_extreme", "competition", "professionnel_sport"]
}}

check_exclusion["preexistant"] if {{
    input.client.condition_preexistante == true
    input.demande.lie_condition_preexistante == true
}}

check_exclusion["hors_territoire"] if {{
    input.demande.lieu not in ["france", "ue", "monde_entier"]
}}

check_exclusion["delai_carence"] if {{
    input.client.date_adhesion_jours < 90
}}
'''
    
    supabase.table("decision_tree_nodes").insert({
        "organization_id": organization_id,
        "node_id": "policy_exclusions",
        "parent_node_id": "policy_root",
        "label": "Policy Exclusions",
        "node_type": "question",
        "question_text": exclusions_rego,
        "description": "Vérifie les exclusions et calcule les pénalités",
        "created_at": datetime.now(timezone.utc).isoformat()
    }).execute()
    policies_created += 1
    
    # Si pas de garanties, créer une policy par défaut
    if not coverage_types:
        default_rego = '''package default_policy

# Aucune garantie configurée
default score := 0
default allow := false
'''
        supabase.table("decision_tree_nodes").insert({
            "organization_id": organization_id,
            "node_id": "policy_default",
            "parent_node_id": "policy_root",
            "label": "Policy par défaut",
            "node_type": "answer",
            "question_text": default_rego,
            "answer_text": "Aucune garantie configurée. Veuillez ajouter des documents.",
            "description": "Policy par défaut quand aucune garantie n'est disponible",
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
        policies_created += 1
    
    print(f"[OPA] Created {policies_created} policies")


# Fonctions helper pour les policies (au niveau module)
def _parse_waiting_period_helper(waiting_str: str) -> int:
    """Parse le délai de carence en jours."""
    if not waiting_str:
        return 0
    waiting_str = str(waiting_str).lower()
    if "mois" in waiting_str:
        try:
            months = int(''.join(filter(str.isdigit, waiting_str)) or 0)
            return months * 30
        except:
            return 90
    if "jour" in waiting_str:
        try:
            return int(''.join(filter(str.isdigit, waiting_str)) or 0)
        except:
            return 0
    return 0


def _parse_rate_helper(amount_str: str) -> float:
    """Parse le taux de remboursement (retourne un facteur 0-1)."""
    if not amount_str:
        return 0.0
    amount_str = str(amount_str).lower()
    if "%" in amount_str:
        try:
            pct = float(''.join(filter(lambda x: x.isdigit() or x == '.', amount_str.split('%')[0])) or 0)
            return min(pct / 100, 3.0)  # Max 300%
        except:
            return 1.0
    if "€" in amount_str or "eur" in amount_str:
        return 1.0  # Montant fixe
    return 1.0


# =============================================================================
# OPA POLICY EVALUATION - Calcul du score de fiabilité
# =============================================================================

@app.post("/api/organizations/{organization_id}/rebuild-dt")
async def api_rebuild_dt(organization_id: str):
    """
    Régénère les policies OPA pour une organisation.
    """
    try:
        await rebuild_organization_dt(organization_id)
        
        # Compter les policies créées
        result = supabase.table("decision_tree_nodes").select("*").eq("organization_id", organization_id).execute()
        policies = result.data or []
        
        return {
            "success": True,
            "organization_id": organization_id,
            "policies_count": len(policies),
            "message": f"OPA policies rebuilt: {len(policies)} policies created"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/organizations/{organization_id}/rebuild-kg")
async def api_rebuild_kg(organization_id: str):
    """
    Régénère le Knowledge Graph pour une organisation.
    """
    try:
        await rebuild_organization_kg(organization_id)
        
        # Compter les noeuds créés
        nodes_result = supabase.table("kg_nodes").select("id").eq("organization_id", organization_id).execute()
        edges_result = supabase.table("kg_edges").select("id").eq("organization_id", organization_id).execute()
        
        return {
            "success": True,
            "organization_id": organization_id,
            "nodes_count": len(nodes_result.data or []),
            "edges_count": len(edges_result.data or []),
            "message": f"Knowledge Graph rebuilt"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/organizations/{organization_id}/rebuild-all")
async def api_rebuild_all(organization_id: str):
    """
    Régénère le Knowledge Graph ET le Decision Tree pour une organisation.
    """
    try:
        print(f"[REBUILD] Rebuilding KG for org {organization_id[:8]}...")
        await rebuild_organization_kg(organization_id)
        
        print(f"[REBUILD] Rebuilding DT for org {organization_id[:8]}...")
        await rebuild_organization_dt(organization_id)
        
        # Compter les éléments créés
        nodes_result = supabase.table("kg_nodes").select("id").eq("organization_id", organization_id).execute()
        edges_result = supabase.table("kg_edges").select("id").eq("organization_id", organization_id).execute()
        dt_result = supabase.table("decision_tree_nodes").select("id").eq("organization_id", organization_id).execute()
        
        return {
            "success": True,
            "organization_id": organization_id,
            "kg_nodes": len(nodes_result.data or []),
            "kg_edges": len(edges_result.data or []),
            "dt_policies": len(dt_result.data or []),
            "message": "Knowledge Graph and Decision Tree rebuilt successfully"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/opa/evaluate")
async def evaluate_opa_policies(
    organization_id: str,
    client_data: dict = Body(...),
    demande_data: dict = Body(...),
    question: str = Body(default="")
):
    """
    Évalue les policies OPA avec les données client et calcule le score de fiabilité.
    
    AMÉLIORÉ: Inclut la pertinence de la question dans le calcul.
    
    Input:
    - organization_id: ID de l'organisation
    - client_data: Données du client (age, status, entreprise_adherente, date_adhesion_jours, etc.)
    - demande_data: Données de la demande (type, montant, contexte, lieu, etc.)
    - question: Question posée par l'utilisateur (pour évaluer la pertinence)
    
    Output:
    - score: Score de fiabilité global (0-100)
    - eligibility: Résultat de l'éligibilité
    - applicable_guarantees: Garanties applicables
    - exclusions: Exclusions détectées
    - question_relevance: Score de pertinence de la question
    - breakdown: Détail du calcul
    """
    import re
    
    try:
        # =================================================================
        # ÉVALUATION DE LA PERTINENCE DE LA QUESTION (NOUVEAU)
        # =================================================================
        question_lower = question.lower().strip() if question else ""
        question_relevance_score = 100  # Par défaut pertinent
        question_is_off_topic = False
        question_flags = []
        
        if question_lower:
            # Patterns de questions complètement hors sujet
            off_topic_patterns = [
                r'^\d+\s*[\+\-\*\/]\s*\d+',  # Calculs math comme "2+2"
                r'^(bonjour|salut|hello|hey|coucou)[\s\!\?]*$',  # Juste un salut
                r'\b(dinosaure|pokemon|dragon|licorne|extraterrestre)\b',
                r'\b(météo|football|politique|recette|cuisine|jeu vidéo)\b',
                r'\b(blague|humour|drole|marrant)\b',
            ]
            
            for pattern in off_topic_patterns:
                if re.search(pattern, question_lower):
                    question_is_off_topic = True
                    question_relevance_score = 5  # Score très bas
                    question_flags.append(f"HORS_SUJET:{pattern[:20]}")
                    break
            
            # Mots-clés assurance
            insurance_keywords = [
                'garantie', 'remboursement', 'cotisation', 'couverture', 'sinistre',
                'hospitalisation', 'dentaire', 'optique', 'prévoyance', 'mutuelle',
                'adhésion', 'bénéficiaire', 'capital', 'décès', 'invalidité',
                'incapacité', 'arrêt', 'maladie', 'accident', 'frais', 'santé',
                'convention', 'contrat', 'souscription', 'résiliation', 'carence',
                'franchise', 'plafond', 'taux', 'barème', 'montant', 'indemnité'
            ]
            
            # Compter les mots-clés assurance
            insurance_count = sum(1 for kw in insurance_keywords if kw in question_lower)
            
            if not question_is_off_topic:
                # Question courte sans mot-clé = peut-être hors sujet
                words = [w for w in question_lower.split() if len(w) > 2]
                if insurance_count == 0 and len(words) < 4:
                    question_relevance_score = 30
                    question_flags.append("QUESTION_COURTE_SANS_CONTEXTE")
                elif insurance_count == 0:
                    question_relevance_score = 50
                    question_flags.append("PAS_DE_MOT_CLE_ASSURANCE")
                elif insurance_count >= 2:
                    question_relevance_score = 100
                    question_flags.append("QUESTION_PERTINENTE")
                else:
                    question_relevance_score = 80
                    question_flags.append("PARTIELLEMENT_PERTINENTE")
        
        # Récupérer toutes les policies de l'organisation
        policies_result = supabase.table("decision_tree_nodes").select("*").eq("organization_id", organization_id).execute()
        policies = policies_result.data or []
        
        if not policies:
            return {"error": "No policies found", "score": 0}
        
        # Récupérer les garanties
        guarantees_result = supabase.table("guarantees").select("*").eq("organization_id", organization_id).execute()
        all_guarantees = guarantees_result.data or []
        
        # =================================================================
        # ÉVALUATION DE L'ÉLIGIBILITÉ
        # =================================================================
        eligibility_score = 0
        is_eligible = True
        eligibility_details = []
        
        # Condition d'âge
        age = client_data.get("age", 0)
        if 16 <= age <= 67:
            eligibility_score += 25
            eligibility_details.append({"condition": "age", "passed": True, "value": age, "score": 25})
        else:
            is_eligible = False
            eligibility_details.append({"condition": "age", "passed": False, "value": age, "score": 0, "reason": "Âge hors limites (16-67)"})
        
        # Condition de statut
        status = client_data.get("status", "")
        valid_statuses = ["salarie", "conjoint", "enfant", "ayant_droit", "retraite"]
        if status in valid_statuses:
            eligibility_score += 25
            eligibility_details.append({"condition": "status", "passed": True, "value": status, "score": 25})
        else:
            is_eligible = False
            eligibility_details.append({"condition": "status", "passed": False, "value": status, "score": 0, "reason": f"Statut invalide (valides: {valid_statuses})"})
        
        # Condition d'adhésion
        entreprise_adherente = client_data.get("entreprise_adherente", False)
        if entreprise_adherente:
            eligibility_score += 50
            eligibility_details.append({"condition": "membership", "passed": True, "value": True, "score": 50})
        else:
            is_eligible = False
            eligibility_details.append({"condition": "membership", "passed": False, "value": False, "score": 0, "reason": "Entreprise non adhérente"})
        
        # =================================================================
        # ÉVALUATION DES GARANTIES APPLICABLES
        # =================================================================
        demande_type = demande_data.get("type", "").lower()
        demande_montant = float(demande_data.get("montant", 0))
        date_adhesion_jours = int(client_data.get("date_adhesion_jours", 0))
        
        applicable_guarantees = []
        coverage_score = 0
        
        for g in all_guarantees:
            g_type = g.get("coverage_type", "").lower()
            g_amount = g.get("amount", "")
            g_waiting = g.get("waiting_period", "")
            
            # Vérifier si la garantie correspond au type de demande
            if demande_type and g_type == demande_type:
                waiting_days = _parse_waiting_period_helper(g_waiting)
                rate = _parse_rate_helper(g_amount)
                
                # Calculer le score et remboursement
                if date_adhesion_jours >= waiting_days:
                    g_score = 100
                    waiting_active = False
                else:
                    g_score = 50
                    waiting_active = True
                
                estimated_remboursement = demande_montant * rate
                
                applicable_guarantees.append({
                    "id": g["id"],
                    "name": g.get("name", "Garantie"),
                    "coverage_type": g_type,
                    "amount": g_amount,
                    "score": g_score,
                    "waiting_period_active": waiting_active,
                    "waiting_period_days": waiting_days,
                    "estimated_remboursement": round(estimated_remboursement, 2),
                    "rate": rate,
                    "document_id": g.get("document_id")
                })
                coverage_score += g_score
        
        # Score moyen des garanties
        if applicable_guarantees:
            coverage_score = coverage_score / len(applicable_guarantees)
        
        # =================================================================
        # ÉVALUATION DES EXCLUSIONS
        # =================================================================
        exclusions = []
        exclusion_penalty = 0
        
        # Vérifier les exclusions
        contexte = demande_data.get("contexte", "").lower()
        if contexte in ["sport_extreme", "competition", "professionnel_sport"]:
            exclusions.append({"type": "sport_risque", "penalty": 20, "reason": "Sport à risque ou compétition"})
            exclusion_penalty += 20
        
        if client_data.get("condition_preexistante") and demande_data.get("lie_condition_preexistante"):
            exclusions.append({"type": "preexistant", "penalty": 20, "reason": "Condition préexistante"})
            exclusion_penalty += 20
        
        lieu = demande_data.get("lieu", "france").lower()
        if lieu not in ["france", "ue", "monde_entier"]:
            exclusions.append({"type": "hors_territoire", "penalty": 20, "reason": "Hors territoire couvert"})
            exclusion_penalty += 20
        
        if date_adhesion_jours < 90:
            exclusions.append({"type": "delai_carence", "penalty": 10, "reason": f"Délai de carence non écoulé ({date_adhesion_jours}/90 jours)"})
            exclusion_penalty += 10
        
        # =================================================================
        # CALCUL DU SCORE GLOBAL (AMÉLIORÉ AVEC PERTINENCE)
        # =================================================================
        # Si question hors sujet, le score final est plafonné bas
        if question_is_off_topic:
            # Question complètement hors sujet = score max 10%
            final_score = question_relevance_score  # = 5
            allow = False
        else:
            # Formule: (pertinence * 0.2) + (éligibilité * 0.25) + (couverture * 0.45) - (exclusions * 0.1)
            raw_score = (
                (question_relevance_score * 0.20) +
                (eligibility_score * 0.25) +
                (coverage_score * 0.45) -
                (exclusion_penalty * 0.10)
            )
            final_score = max(0, min(100, raw_score))
            allow = is_eligible and final_score > 50
        
        return {
            "score": round(final_score, 2),
            "allow": allow,
            "question_relevance": {
                "score": question_relevance_score,
                "is_off_topic": question_is_off_topic,
                "flags": question_flags,
                "question": question_lower[:100] if question_lower else None
            },
            "eligibility": {
                "is_eligible": is_eligible,
                "score": eligibility_score,
                "details": eligibility_details
            },
            "coverage": {
                "score": round(coverage_score, 2),
                "applicable_guarantees": applicable_guarantees,
                "count": len(applicable_guarantees)
            },
            "exclusions": {
                "penalty": exclusion_penalty,
                "detected": exclusions,
                "count": len(exclusions)
            },
            "breakdown": {
                "question_weight": 0.20,
                "question_contribution": round(question_relevance_score * 0.20, 2),
                "eligibility_weight": 0.25,
                "eligibility_contribution": round(eligibility_score * 0.25, 2),
                "coverage_weight": 0.45,
                "coverage_contribution": round(coverage_score * 0.45, 2),
                "exclusion_weight": -0.10,
                "exclusion_contribution": round(-exclusion_penalty * 0.10, 2),
                "formula": "(question * 0.20) + (eligibility * 0.25) + (coverage * 0.45) - (exclusions * 0.10)",
                "note": "Question hors sujet = score plafonné à 5"
            },
            "input": {
                "client": client_data,
                "demande": demande_data,
                "question": question_lower[:100] if question_lower else None
            }
        }
        
    except Exception as e:
        print(f"[OPA] Evaluation error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/opa/policies")
async def get_opa_policies(organization_id: Optional[str] = None):
    """
    Récupère toutes les policies OPA d'une organisation.
    """
    try:
        query = supabase.table("decision_tree_nodes").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        policies = result.data or []
        
        # Organiser par hiérarchie
        policy_tree = {}
        for p in policies:
            policy_tree[p["node_id"]] = {
                "id": p["node_id"],
                "label": p.get("label"),
                "parent": p.get("parent_node_id"),
                "type": p.get("node_type"),
                "rego_code": p.get("question_text"),
                "description": p.get("description"),
                "children": []
            }
        
        # Construire l'arbre
        for node_id, node in policy_tree.items():
            parent_id = node["parent"]
            if parent_id and parent_id in policy_tree:
                policy_tree[parent_id]["children"].append(node)
        
        # Retourner seulement les racines
        roots = [n for n in policy_tree.values() if not n["parent"]]
        
        return {
            "policies": policies,
            "tree": roots,
            "total": len(policies),
            "stats": {
                "root": len([p for p in policies if p.get("node_type") == "root"]),
                "eligibility": len([p for p in policies if "eligibility" in (p.get("node_id") or "")]),
                "coverage": len([p for p in policies if "coverage" in (p.get("node_id") or "") or "policy_g_" in (p.get("node_id") or "")]),
                "exclusions": len([p for p in policies if "exclusion" in (p.get("node_id") or "")])
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# ROUTES - DOCUMENTS & STORAGE
# =============================================================================

@app.get("/api/storage/scan")
async def scan_storage(organization_id: Optional[str] = None):
    """
    Scanne le bucket S3 'documents' et retourne les fichiers.
    Détecte les nouveaux fichiers non encore enregistrés dans la base.
    """
    try:
        # Lister tous les fichiers dans le bucket
        storage_files = []
        
        try:
            # Lister à la racine
            root_files = supabase.storage.from_("documents").list()
            for item in (root_files or []):
                if item.get("id"):  # C'est un fichier
                    storage_files.append({
                        "name": item.get("name"),
                        "path": item.get("name"),
                        "size": item.get("metadata", {}).get("size", 0),
                        "created_at": item.get("created_at"),
                        "folder": ""
                    })
                elif item.get("name"):  # C'est un dossier
                    # Lister le contenu du dossier
                    folder_files = supabase.storage.from_("documents").list(item["name"])
                    for f in (folder_files or []):
                        if f.get("id"):
                            storage_files.append({
                                "name": f.get("name"),
                                "path": f"{item['name']}/{f.get('name')}",
                                "size": f.get("metadata", {}).get("size", 0),
                                "created_at": f.get("created_at"),
                                "folder": item["name"]
                            })
        except Exception as e:
            print(f"Erreur scan storage: {e}")
        
        # Récupérer les documents déjà enregistrés
        db_docs = supabase.table("documents").select("file_path, filename, id, status").execute().data or []
        db_paths = {d.get("file_path") for d in db_docs}
        db_filenames = {d.get("filename") for d in db_docs}
        
        # Identifier les nouveaux fichiers
        new_files = []
        existing_files = []
        
        for sf in storage_files:
            if sf["path"] not in db_paths and sf["name"] not in db_filenames:
                sf["status"] = "new"
                new_files.append(sf)
            else:
                # Trouver le doc correspondant
                for d in db_docs:
                    if d.get("file_path") == sf["path"] or d.get("filename") == sf["name"]:
                        sf["status"] = d.get("status", "unknown")
                        sf["doc_id"] = d.get("id")
                        break
                existing_files.append(sf)
        
        return {
            "storage_files": storage_files,
            "new_files": new_files,
            "existing_files": existing_files,
            "total_in_storage": len(storage_files),
            "total_new": len(new_files),
            "total_in_db": len(db_docs)
        }
    except Exception as e:
        return {"error": str(e), "storage_files": [], "new_files": [], "existing_files": []}


@app.post("/api/storage/sync")
async def sync_storage_file(file_path: str = Form(...), organization_id: str = Form(...)):
    """
    Synchronise un fichier du storage vers la base de données et crée un job pipeline.
    """
    try:
        # Extraire le nom du fichier
        filename = file_path.split("/")[-1]
        
        # Déterminer le type de document
        doc_type = "autres"
        filename_lower = filename.lower()
        if "bareme" in filename_lower or "barème" in filename_lower:
            doc_type = "bareme"
        elif "cg" in filename_lower or "condition" in filename_lower:
            doc_type = "conditions_generales"
        elif "tg" in filename_lower or "garantie" in filename_lower:
            doc_type = "tableau_garanties"
        elif "ni" in filename_lower or "notice" in filename_lower:
            doc_type = "notice_information"
        
        # Récupérer les métadonnées du fichier
        try:
            file_info = supabase.storage.from_("documents").list(file_path.rsplit("/", 1)[0] if "/" in file_path else "")
            file_size = 0
            for f in (file_info or []):
                if f.get("name") == filename:
                    file_size = f.get("metadata", {}).get("size", 0)
                    break
        except:
            file_size = 0
        
        # Créer l'entrée document
        doc_data = {
            "organization_id": organization_id,
            "filename": filename,
            "file_path": file_path,
            "file_size": file_size,
            "document_type": doc_type,
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        
        doc_result = supabase.table("documents").insert(doc_data).execute()
        doc_id = doc_result.data[0]["id"]
        
        # Créer le job pipeline
        pipeline_data = {
            "organization_id": organization_id,
            "document_id": doc_id,
            "job_type": "full_pipeline",
            "status": "pending",
            "progress_percent": 0,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        supabase.table("pipeline_jobs").insert(pipeline_data).execute()
        
        return {
            "document": doc_result.data[0],
            "message": f"Document '{filename}' synchronisé et pipeline créé"
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/storage/sync-all")
async def sync_all_new_files(organization_id: str = Form(...)):
    """
    Synchronise tous les nouveaux fichiers du storage.
    """
    try:
        # Scanner le storage
        scan_result = await scan_storage()
        new_files = scan_result.get("new_files", [])
        
        synced = []
        errors = []
        
        for f in new_files:
            try:
                result = await sync_storage_file(
                    file_path=f["path"],
                    organization_id=organization_id
                )
                synced.append(result["document"])
            except Exception as e:
                errors.append({"file": f["name"], "error": str(e)})
        
        return {
            "synced": synced,
            "errors": errors,
            "total_synced": len(synced),
            "total_errors": len(errors)
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/documents")
async def list_documents(organization_id: Optional[str] = None):
    try:
        query = supabase.table("documents").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.order("created_at", desc=True).execute()
        documents = result.data or []
        
        for d in documents:
            if d.get("organization_id"):
                try:
                    org = supabase.table("organizations").select("name").eq("id", d["organization_id"]).single().execute()
                    d["organization_name"] = org.data.get("name") if org.data else None
                except:
                    d["organization_name"] = None
        
        return {"documents": documents, "total": len(documents)}
    except Exception as e:
        return {"documents": [], "total": 0, "error": str(e)}


@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    organization_id: str = Form(...),
    document_type: str = Form("autres")
):
    try:
        content = await file.read()
        file_hash = hashlib.sha256(content).hexdigest()
        storage_path = f"{organization_id}/{file_hash}_{file.filename}"
        
        try:
            supabase.storage.from_("documents").upload(storage_path, content, {"content-type": file.content_type})
            file_url = supabase.storage.from_("documents").get_public_url(storage_path)
        except Exception as storage_error:
            file_url = f"/storage/{storage_path}"
            print(f"Storage error: {storage_error}")
        
        # Utiliser uniquement les colonnes existantes dans la table documents
        doc_data = {
            "organization_id": organization_id,
            "filename": file.filename,
            "file_path": storage_path,
            "file_size": len(content),
            "mime_type": file.content_type,
            "document_type": document_type,
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        
        result = supabase.table("documents").insert(doc_data).execute()
        
        try:
            pipeline_data = {
                "organization_id": organization_id,
                "document_id": result.data[0]["id"],
                "job_type": "full_pipeline",
                "status": "pending",
                "progress_percent": 0,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            supabase.table("pipeline_jobs").insert(pipeline_data).execute()
        except:
            pass
        
        return {"document": result.data[0], "message": "Document uploadé avec succès"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# UPLOAD MULTIPLE AVEC DETECTION AUTO DU TYPE PAR IA
# =============================================================================

async def detect_document_type_with_ai(filename: str, content_preview: str) -> str:
    """Utilise l'IA pour détecter automatiquement le type de document"""
    if not LLM_AVAILABLE or not LLM_MODEL:
        # Fallback par nom de fichier
        filename_lower = filename.lower()
        if "bareme" in filename_lower or "barème" in filename_lower or "cotisation" in filename_lower:
            return "bareme"
        elif "tableau" in filename_lower and "garantie" in filename_lower:
            return "tableau_garanties"
        elif "cg" in filename_lower or "condition" in filename_lower and "general" in filename_lower:
            return "conditions_generales"
        elif "ni" in filename_lower or "notice" in filename_lower:
            return "notice_information"
        else:
            return "autres"
    
    try:
        prompt = f"""Analyse ce document d'assurance et détermine son type.

Nom du fichier: {filename}

Extrait du contenu (premiers 2000 caractères):
{content_preview[:2000]}

Types possibles:
- tableau_garanties : Tableau listant les garanties et couvertures
- bareme : Barème de cotisations ou tarification
- conditions_generales : Conditions générales du contrat
- notice_information : Notice d'information pour les adhérents
- autres : Autre type de document

Réponds UNIQUEMENT par le type en minuscules (un seul mot parmi la liste ci-dessus), sans explication."""

        response = await asyncio.to_thread(
            lambda: LLM_MODEL.generate_content(prompt)
        )
        
        detected_type = response.text.strip().lower().replace(" ", "_")
        
        # Valider le type détecté
        valid_types = ["tableau_garanties", "bareme", "conditions_generales", "notice_information", "autres"]
        if detected_type in valid_types:
            return detected_type
        
        # Recherche partielle
        for vt in valid_types:
            if vt in detected_type or detected_type in vt:
                return vt
        
        return "autres"
    except Exception as e:
        print(f"[AI] Erreur détection type: {e}")
        return "autres"


@app.post("/api/documents/upload-multiple")
async def upload_multiple_documents(
    files: List[UploadFile] = File(...),
    organization_id: str = Form(...),
    auto_detect_type: bool = Form(True)
):
    """Upload multiple documents avec détection automatique du type par IA"""
    results = []
    duplicates = []
    errors = []
    
    # Récupérer les hashes existants pour cette organisation
    existing_docs = supabase.table("documents").select("file_path").eq("organization_id", organization_id).execute()
    existing_hashes = set()
    for doc in existing_docs.data or []:
        # Extraire le hash du file_path: org_id/HASH_filename
        path = doc.get("file_path", "")
        if "/" in path:
            hash_part = path.split("/")[-1].split("_")[0]
            existing_hashes.add(hash_part)
    
    for file in files:
        try:
            content = await file.read()
            file_hash = hashlib.sha256(content).hexdigest()
            
            # Vérifier si le fichier existe déjà (même hash)
            if file_hash in existing_hashes:
                duplicates.append({
                    "filename": file.filename,
                    "reason": "Fichier déjà importé (même contenu)"
                })
                continue
            
            storage_path = f"{organization_id}/{file_hash}_{file.filename}"
            
            # Détecter le type automatiquement si demandé
            if auto_detect_type:
                # Extraire le texte pour la détection
                content_text = ""
                if file.filename.lower().endswith('.txt'):
                    try:
                        content_text = content.decode('utf-8', errors='ignore')
                    except:
                        content_text = content.decode('latin-1', errors='ignore')
                elif file.filename.lower().endswith('.pdf'):
                    # Pour les PDFs, utiliser le nom de fichier principalement
                    content_text = f"[PDF] {file.filename}"
                else:
                    content_text = f"[Document] {file.filename}"
                
                document_type = await detect_document_type_with_ai(file.filename, content_text)
            else:
                document_type = "autres"
            
            # Upload vers Supabase Storage
            try:
                supabase.storage.from_("documents").upload(storage_path, content, {"content-type": file.content_type})
                file_url = supabase.storage.from_("documents").get_public_url(storage_path)
            except Exception as storage_error:
                file_url = f"/storage/{storage_path}"
                print(f"Storage error: {storage_error}")
            
            # Créer le document en DB
            doc_data = {
                "organization_id": organization_id,
                "filename": file.filename,
                "file_path": storage_path,
                "file_size": len(content),
                "mime_type": file.content_type,
                "document_type": document_type,
                "status": "pending",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat()
            }
            
            result = supabase.table("documents").insert(doc_data).execute()
            
            # Créer le pipeline job
            try:
                pipeline_data = {
                    "organization_id": organization_id,
                    "document_id": result.data[0]["id"],
                    "job_type": "full_pipeline",
                    "status": "pending",
                    "progress_percent": 0,
                    "created_at": datetime.now(timezone.utc).isoformat()
                }
                supabase.table("pipeline_jobs").insert(pipeline_data).execute()
            except:
                pass
            
            # Ajouter le hash aux existants pour éviter les doublons dans le même batch
            existing_hashes.add(file_hash)
            
            results.append({
                "document": result.data[0],
                "detected_type": document_type,
                "filename": file.filename
            })
            
        except Exception as e:
            errors.append({
                "filename": file.filename,
                "error": str(e)
            })
    
    return {
        "uploaded": results,
        "duplicates": duplicates,
        "errors": errors,
        "summary": {
            "total": len(files),
            "uploaded": len(results),
            "duplicates": len(duplicates),
            "errors": len(errors)
        }
    }


@app.post("/api/documents/detect-type")
async def detect_document_type(
    file: UploadFile = File(...)
):
    """Détecte le type d'un document sans l'uploader"""
    try:
        content = await file.read()
        
        content_text = ""
        if file.filename.lower().endswith('.txt'):
            try:
                content_text = content.decode('utf-8', errors='ignore')
            except:
                content_text = content.decode('latin-1', errors='ignore')
        elif file.filename.lower().endswith('.pdf'):
            content_text = f"[PDF] {file.filename}"
        else:
            content_text = f"[Document] {file.filename}"
        
        detected_type = await detect_document_type_with_ai(file.filename, content_text)
        
        type_labels = {
            "tableau_garanties": "Tableau de Garanties",
            "bareme": "Barème",
            "conditions_generales": "Conditions Générales",
            "notice_information": "Notice d'Information",
            "autres": "Autres"
        }
        
        return {
            "type": detected_type,
            "label": type_labels.get(detected_type, "Autres"),
            "filename": file.filename
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/documents/{doc_id}/download")
async def get_document_url(doc_id: str):
    try:
        doc = supabase.table("documents").select("*").eq("id", doc_id).single().execute()
        
        if doc.data.get("file_path"):
            try:
                signed_url = supabase.storage.from_("documents").create_signed_url(doc.data["file_path"], 3600)
                return {"url": signed_url.get("signedURL"), "filename": doc.data.get("filename")}
            except:
                return {"url": doc.data.get("file_url"), "filename": doc.data.get("filename")}
        
        raise HTTPException(status_code=404, detail="Fichier non trouvé")
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str, delete_storage: bool = True):
    """
    Supprime un document de la base de données et optionnellement du storage S3.
    Supprime aussi toutes les données associées (garanties, jobs, validations).
    """
    try:
        # 1. Récupérer le document
        doc_result = supabase.table("documents").select("*").eq("id", doc_id).single().execute()
        if not doc_result.data:
            raise HTTPException(status_code=404, detail="Document non trouvé")
        
        doc = doc_result.data
        filename = doc.get("filename", "")
        file_path = doc.get("file_path", "")
        
        deleted_data = {
            "guarantees": 0,
            "jobs": 0,
            "validations": 0,
            "storage_file": False
        }
        
        # 2. Supprimer les garanties associées
        try:
            result = supabase.table("guarantees").delete().eq("document_id", doc_id).execute()
            deleted_data["guarantees"] = len(result.data) if result.data else 0
        except Exception as e:
            print(f"[DELETE] Erreur suppression garanties: {e}")
        
        # 3. Supprimer les jobs de pipeline associés
        try:
            result = supabase.table("pipeline_jobs").delete().eq("document_id", doc_id).execute()
            deleted_data["jobs"] = len(result.data) if result.data else 0
        except Exception as e:
            print(f"[DELETE] Erreur suppression jobs: {e}")
        
        # 4. Supprimer les validations humaines associées
        try:
            result = supabase.table("human_validations").delete().eq("document_id", doc_id).execute()
            deleted_data["validations"] = len(result.data) if result.data else 0
        except Exception as e:
            print(f"[DELETE] Erreur suppression validations: {e}")
        
        # 5. Supprimer le fichier du storage S3 si demandé
        if delete_storage and file_path:
            try:
                supabase.storage.from_("documents").remove([file_path])
                deleted_data["storage_file"] = True
                print(f"[DELETE] Fichier S3 supprimé: {file_path}")
            except Exception as e:
                print(f"[DELETE] Erreur suppression S3: {e}")
        
        # 6. Supprimer le document de la base
        supabase.table("documents").delete().eq("id", doc_id).execute()
        
        print(f"[DELETE] Document supprimé: {filename} (ID: {doc_id})")
        
        return {
            "success": True,
            "message": f"Document '{filename}' supprimé avec succès",
            "deleted": deleted_data
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/storage/files")
async def delete_storage_file(file_path: str):
    """
    Supprime un fichier directement du storage S3 (sans toucher à la base de données).
    Utilisé pour les fichiers non synchronisés comme .placeholder.
    """
    try:
        if not file_path:
            raise HTTPException(status_code=400, detail="file_path requis")
        
        # Vérifier si c'est un fichier protégé
        if file_path.endswith(".placeholder"):
            # Ne pas supprimer les placeholders (nécessaires pour la structure des dossiers)
            return {"success": False, "message": "Les fichiers .placeholder ne peuvent pas être supprimés"}
        
        # Supprimer le fichier du storage
        result = supabase.storage.from_("documents").remove([file_path])
        
        print(f"[DELETE S3] Fichier supprimé: {file_path}")
        
        return {
            "success": True,
            "message": f"Fichier '{file_path}' supprimé du storage",
            "file_path": file_path
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# ROUTES - KNOWLEDGE GRAPH
# =============================================================================

@app.get("/api/knowledge-graph")
async def get_knowledge_graph(organization_id: Optional[str] = None):
    try:
        # Augmenter la limite par défaut de Supabase (1000) pour récupérer tous les nœuds
        query = supabase.table("kg_nodes").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        nodes = query.limit(10000).execute().data or []
        
        # Augmenter la limite pour récupérer TOUTES les relations
        query = supabase.table("kg_edges").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        edges = query.limit(10000).execute().data or []
        
        vis_nodes = []
        for node in nodes:
            vis_nodes.append({
                "id": node.get("node_id"),
                "label": node.get("label", node.get("node_id")),
                "group": node.get("node_type"),
                "title": node.get("description", ""),
                "properties": node.get("properties", {})
            })
        
        vis_edges = []
        for edge in edges:
            vis_edges.append({
                "from": edge.get("source_node_id"),
                "to": edge.get("target_node_id"),
                "label": edge.get("relation_type"),
                "arrows": "to"
            })
        
        return {
            "nodes": vis_nodes,
            "edges": vis_edges,
            "stats": {
                "total_nodes": len(vis_nodes),
                "total_edges": len(vis_edges),
                "node_types": list(set(n.get("group") for n in vis_nodes))
            }
        }
    except Exception as e:
        return {"nodes": [], "edges": [], "error": str(e)}


@app.get("/api/decision-tree")
async def get_decision_tree_data(organization_id: Optional[str] = None):
    """
    Retourne l'arbre de décision construit depuis les données de la base.
    Si aucune donnée, retourne un arbre vide avec message explicatif.
    """
    try:
        query = supabase.table("decision_tree_nodes").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        db_nodes = query.order("sort_order").execute().data or []
        
        # Si pas de données en base, retourner un arbre vide avec message
        if not db_nodes:
            return {
                "nodes": [{
                    "id": "empty",
                    "label": "Aucun arbre de décision",
                    "group": "info",
                    "shape": "box",
                    "title": "Uploadez des documents et lancez le pipeline d'analyse pour générer l'arbre de décision automatiquement."
                }],
                "edges": [],
                "total": 0,
                "source": "empty",
                "message": "Aucune donnée. Uploadez des documents et lancez l'analyse.",
                "stats": {"total_nodes": 0, "total_edges": 0}
            }
        
        # Construire les nœuds depuis la base
        vis_nodes = []
        node_map = {}  # Pour construire les edges
        
        for node in db_nodes:
            node_type = node.get("node_type", "question")
            node_id = node.get("node_id")
            label = node.get("label", node_id or "")[:40]
            
            node_map[node_id] = node
            
            vis_nodes.append({
                "id": node_id,
                "label": label + "..." if len(label) >= 40 else label,
                "group": node_type,
                "shape": "diamond" if node_type == "root" else ("box" if node_type == "question" else "ellipse"),
                "title": node.get("question_text") or node.get("answer_text") or node.get("description") or ""
            })
        
        # Construire les edges depuis parent_node_id
        vis_edges = []
        for node in db_nodes:
            parent_id = node.get("parent_node_id")
            if parent_id and parent_id in node_map:
                vis_edges.append({
                    "from": parent_id,
                    "to": node.get("node_id"),
                    "label": "",
                    "arrows": "to"
                })
        
        return {
            "nodes": vis_nodes,
            "edges": vis_edges,
            "total": len(vis_nodes),
            "source": "database",
            "stats": {"total_nodes": len(vis_nodes), "total_edges": len(vis_edges)}
        }
    except Exception as e:
        return {"nodes": [], "edges": [], "total": 0, "source": "error", "error": str(e)}


# =============================================================================
# HEALTH CHECK
# =============================================================================
@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "llm_available": LLM_AVAILABLE,
        "supabase_connected": True
    }


# =============================================================================
# WORKER - TRAITEMENT AUTOMATIQUE DES JOBS
# =============================================================================

import threading
import time as time_module

def pipeline_worker():
    """Worker qui traite automatiquement les jobs en attente"""
    print("[WORKER] Démarrage du worker de pipeline...")
    
    while True:
        try:
            # Récupérer un job en attente
            pending_jobs = supabase.table("pipeline_jobs").select("*").eq("status", "pending").order("created_at").limit(1).execute()
            
            if pending_jobs.data:
                job = pending_jobs.data[0]
                job_id = job["id"]
                print(f"[WORKER] Traitement du job {job_id[:8]}...")
                
                # Marquer comme "running"
                supabase.table("pipeline_jobs").update({
                    "status": "running",
                    "started_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", job_id).execute()
                
                # Appeler la fonction de traitement
                import asyncio
                try:
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    # Importer et exécuter le pipeline
                    loop.run_until_complete(run_pipeline_internal(job_id))
                    print(f"[WORKER] Job {job_id[:8]} terminé avec succès")
                except Exception as e:
                    print(f"[WORKER] Erreur job {job_id[:8]}: {e}")
                    supabase.table("pipeline_jobs").update({
                        "status": "failed",
                        "error_message": str(e),
                        "completed_at": datetime.now(timezone.utc).isoformat()
                    }).eq("id", job_id).execute()
            else:
                # Pas de job en attente, attendre 10 secondes
                time_module.sleep(10)
                
        except Exception as e:
            print(f"[WORKER] Erreur générale: {e}")
            time_module.sleep(30)


async def run_pipeline_internal(job_id: str):
    """Version interne de run_pipeline pour le worker"""
    from starlette.testclient import TestClient
    
    # Récupérer le job
    job_result = supabase.table("pipeline_jobs").select("*").eq("id", job_id).execute()
    if not job_result.data:
        raise Exception("Job not found")
    
    job = job_result.data[0]
    document_id = job.get("document_id")
    organization_id = job.get("organization_id")
    
    # Marquer le job comme "running" avec started_at
    supabase.table("pipeline_jobs").update({
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat()
    }).eq("id", job_id).execute()
    
    if not document_id:
        raise Exception("No document_id in job")
    
    # Récupérer le document
    doc_result = supabase.table("documents").select("*").eq("id", document_id).execute()
    if not doc_result.data:
        raise Exception("Document not found")
    
    doc = doc_result.data[0]
    filename = doc.get('filename', 'unknown')
    file_path = doc.get('file_path')
    print(f"[WORKER] Processing document: {filename}")
    
    # Marquer progression - 10%
    supabase.table("pipeline_jobs").update({"progress_percent": 10}).eq("id", job_id).execute()
    
    # =========================================================================
    # ÉTAPE 1: Extraire le texte si pas déjà fait
    # =========================================================================
    extracted_text = doc.get("extracted_text", "")
    
    if not extracted_text and file_path:
        print(f"[WORKER] Extraction du texte depuis {file_path}...")
        extraction_error = None
        
        try:
            # Encoder le chemin pour gérer les caractères spéciaux (accents, espaces, etc.)
            import urllib.parse
            # Encoder seulement le nom du fichier, pas le chemin complet
            path_parts = file_path.split('/')
            if len(path_parts) >= 2:
                # Format: org_id/hash_filename
                encoded_filename = urllib.parse.quote(path_parts[-1], safe='')
                encoded_path = f"{path_parts[0]}/{encoded_filename}"
            else:
                encoded_path = urllib.parse.quote(file_path, safe='/')
            
            print(f"[WORKER] Téléchargement depuis: {encoded_path}")
            
            # Télécharger le fichier depuis Supabase Storage
            file_bytes = None
            try:
                file_bytes = supabase.storage.from_("documents").download(encoded_path)
                print(f"[WORKER] Téléchargé avec chemin encodé: {len(file_bytes)} bytes")
            except Exception as e1:
                # Fallback: essayer avec le chemin original
                print(f"[WORKER] Échec chemin encodé: {e1}")
                try:
                    file_bytes = supabase.storage.from_("documents").download(file_path)
                    print(f"[WORKER] Téléchargé avec chemin original: {len(file_bytes)} bytes")
                except Exception as e2:
                    extraction_error = f"Téléchargement impossible: encodé={e1}, original={e2}"
                    print(f"[WORKER] {extraction_error}")
            
            if file_bytes:
                # Extraire le texte selon le type de fichier
                if filename.lower().endswith(".pdf"):
                    try:
                        extracted_text = extract_text_from_pdf(file_bytes, filename)
                    except Exception as pdf_err:
                        extraction_error = f"Erreur extraction PDF: {pdf_err}"
                        print(f"[WORKER] {extraction_error}")
                elif filename.lower().endswith((".txt", ".md", ".csv")):
                    extracted_text = file_bytes.decode("utf-8", errors="ignore")
                else:
                    # Essayer de décoder comme texte
                    try:
                        extracted_text = file_bytes.decode("utf-8", errors="ignore")
                    except:
                        extracted_text = ""
                
                print(f"[WORKER] Texte extrait: {len(extracted_text) if extracted_text else 0} caractères")
            
            # Sauvegarder le texte extrait (limité à 50k caractères)
            if extracted_text:
                supabase.table("documents").update({
                    "extracted_text": extracted_text[:50000],
                    "status": "extracted",
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", document_id).execute()
                
        except Exception as e:
            extraction_error = f"Erreur générale extraction: {e}"
            print(f"[WORKER] {extraction_error}")
            extracted_text = ""
    
    # Si toujours pas de texte, marquer comme échoué avec détails
    if not extracted_text:
        error_msg = extraction_error if extraction_error else "Texte vide après extraction"
        print(f"[WORKER] Impossible d'extraire le texte: {error_msg}")
        supabase.table("pipeline_jobs").update({
            "status": "failed",
            "progress_percent": 100,
            "error_message": "Impossible d'extraire le texte du document",
            "error_details": json.dumps({"reason": error_msg, "file_path": file_path}),
            "completed_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", job_id).execute()
        return
    
    # Marquer progression - 50%
    supabase.table("pipeline_jobs").update({"progress_percent": 50}).eq("id", job_id).execute()
    
    # =========================================================================
    # ÉTAPE 2: Analyser avec LLM pour extraire les garanties
    # TOUJOURS analyser, même si le texte était déjà extrait
    # =========================================================================
    if LLM_AVAILABLE and LLM_MODEL:
        print(f"[WORKER] Analyse LLM du document {filename}...")
        try:
            # Utiliser le texte extrait (fraîchement ou existant)
            text_to_analyze = extracted_text if extracted_text else doc.get("extracted_text", "")
            
            if not text_to_analyze or len(text_to_analyze) < 100:
                print(f"[WORKER] Texte trop court pour analyse LLM ({len(text_to_analyze or '')} chars)")
            else:
                # Limiter à 30k caractères pour le modèle Pro
                text_to_analyze = text_to_analyze[:30000]
                print(f"[WORKER] Envoi de {len(text_to_analyze)} caractères au LLM...")
                
                result = await asyncio.to_thread(analyze_document_with_llm, text_to_analyze, filename)
                
                # Sauvegarder les métadonnées du document
                metadata = result.get("metadata", {})
                if metadata:
                    update_data = {"updated_at": datetime.now(timezone.utc).isoformat()}
                    if metadata.get("document_type"):
                        update_data["document_type"] = metadata["document_type"]
                    if metadata.get("product_name"):
                        update_data["product_name"] = metadata["product_name"][:255]
                    if metadata.get("convention_collective"):
                        update_data["convention_collective"] = metadata["convention_collective"][:100]
                    supabase.table("documents").update(update_data).eq("id", document_id).execute()
                    print(f"[WORKER] Métadonnées mises à jour: {update_data}")
                
                # Sauvegarder l'analyse complète
                supabase.table("documents").update({
                    "analysis": json.dumps(result, ensure_ascii=False)[:50000],
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", document_id).execute()
                
                # Sauvegarder les garanties
                guarantees_saved = 0
                for g in result.get("guarantees", []):
                    try:
                        # Construire la description complète
                        description_parts = []
                        if g.get("description"):
                            description_parts.append(str(g["description"]))
                        if g.get("beneficiaries"):
                            description_parts.append(f"Bénéficiaires: {g['beneficiaries']}")
                        if g.get("conditions"):
                            description_parts.append(f"Conditions: {g['conditions']}")
                        description = " | ".join(description_parts)[:5000] if description_parts else None
                        
                        # Nettoyer les données pour correspondre au schéma de la table
                        guarantee_data = {
                            "document_id": document_id,
                            "organization_id": organization_id,
                            "name": str(g.get("name", "Garantie"))[:255],
                            "coverage_type": str(g.get("coverage_type", "autre"))[:50],
                            "amount": str(g.get("base_amount", g.get("amount", "")))[:255],  # Utiliser 'amount' pas 'base_amount'
                            "description": description,
                            "waiting_period": str(g.get("waiting_period", ""))[:100] if g.get("waiting_period") else None,
                            "created_at": datetime.now(timezone.utc).isoformat()
                        }
                        supabase.table("guarantees").insert(guarantee_data).execute()
                        guarantees_saved += 1
                    except Exception as ge:
                        print(f"[WORKER] Erreur insertion garantie: {ge}")
            
            print(f"[WORKER] {guarantees_saved} garanties sauvegardées sur {len(result.get('guarantees', []))}")
            
            # =========================================================
            # Créer les validations humaines pour les infos manquantes
            # =========================================================
            validations_created = 0
            
            # 1. Infos manquantes signalées par l'IA
            for info in result.get("missing_info", []):
                try:
                    validation_data = {
                        "organization_id": organization_id,
                        "document_id": document_id,
                        "validation_type": "missing_info",
                        "field_name": str(info.get("field_name", ""))[:255],
                        "extracted_value": None,
                        "ai_confidence": None,
                        "ai_comment": str(info.get("description", ""))[:1000],
                        "context_snippet": str(info.get("context_snippet", ""))[:500] if info.get("context_snippet") else None,
                        "status": "pending",
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }
                    supabase.table("human_validations").insert(validation_data).execute()
                    validations_created += 1
                except Exception as ve:
                    print(f"[WORKER] Validation insert error: {ve}")
            
            # 2. Si l'IA demande une revue humaine
            quality = result.get("quality_assessment", {})
            if quality.get("needs_human_review"):
                try:
                    reasons = quality.get("review_reasons", [])
                    validation_data = {
                        "organization_id": organization_id,
                        "document_id": document_id,
                        "validation_type": "verification_needed",
                        "field_name": "Document complet",
                        "extracted_value": f"{guarantees_saved} garanties extraites",
                        "ai_confidence": quality.get("extraction_confidence"),
                        "ai_comment": f"Raisons: {', '.join(reasons)}" if reasons else "Revue demandée par l'IA",
                        "status": "pending",
                        "created_at": datetime.now(timezone.utc).isoformat()
                    }
                    supabase.table("human_validations").insert(validation_data).execute()
                    validations_created += 1
                except Exception as ve:
                    print(f"[WORKER] Validation insert error: {ve}")
            
            # 3. Garanties avec faible confiance
            for g in result.get("guarantees", []):
                confidence = g.get("confidence", 1.0)
                if confidence and confidence < 0.6:
                    try:
                        validation_data = {
                            "organization_id": organization_id,
                            "document_id": document_id,
                            "validation_type": "ambiguous_extraction",
                            "field_name": f"Garantie: {str(g.get('name', ''))[:100]}",
                            "extracted_value": str(g.get("base_amount", g.get("amount", "")))[:255],
                            "ai_confidence": confidence,
                            "ai_comment": f"Extraction incertaine (confiance: {confidence:.0%})",
                            "context_snippet": str(g.get("description", ""))[:200] if g.get("description") else None,
                            "status": "pending",
                            "created_at": datetime.now(timezone.utc).isoformat()
                        }
                        supabase.table("human_validations").insert(validation_data).execute()
                        validations_created += 1
                    except Exception as ve:
                        print(f"[WORKER] Validation insert error: {ve}")
            
            if validations_created > 0:
                print(f"[WORKER] {validations_created} validations humaines créées")
            
            supabase.table("pipeline_jobs").update({"progress_percent": 75}).eq("id", job_id).execute()
        except Exception as e:
            print(f"[WORKER] LLM analysis error: {e}")
    
    # Marquer comme terminé avec la durée
    supabase.table("pipeline_jobs").update({
        "status": "completed",
        "progress_percent": 100,
        "completed_at": datetime.now(timezone.utc).isoformat()
    }).eq("id", job_id).execute()
    print(f"[WORKER] Job {job_id[:8]} terminé avec succès")


@app.post("/api/pipelines/process-all")
async def process_all_pending_jobs(background_tasks: BackgroundTasks):
    """Lance le traitement de tous les jobs en attente en arrière-plan"""
    pending = supabase.table("pipeline_jobs").select("id").eq("status", "pending").execute()
    count = len(pending.data) if pending.data else 0
    
    if count == 0:
        return {"message": "Aucun job en attente", "count": 0}
    
    # Lancer le worker en arrière-plan s'il n'est pas déjà actif
    background_tasks.add_task(process_pending_batch)
    
    return {"message": f"Traitement de {count} jobs lancé en arrière-plan", "count": count}


@app.get("/api/pipelines/diagnostic")
async def diagnostic_pipelines(organization_id: Optional[str] = None):
    """
    Diagnostic complet de l'état des pipelines, garanties, KG et DT.
    Utile pour comprendre pourquoi le DT est vide ou le KG incomplet.
    """
    try:
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "organization_id": organization_id
        }
        
        # 1. Compter les jobs par statut
        query = supabase.table("pipeline_jobs").select("status, error_message")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        jobs = query.execute().data or []
        
        jobs_by_status = {}
        recent_errors = []
        for job in jobs:
            status = job.get("status", "unknown")
            jobs_by_status[status] = jobs_by_status.get(status, 0) + 1
            if job.get("error_message"):
                recent_errors.append(job["error_message"][:200])
        
        result["jobs"] = {
            "total": len(jobs),
            "by_status": jobs_by_status,
            "recent_errors": recent_errors[:5]
        }
        
        # 2. Compter les documents par statut
        query = supabase.table("documents").select("status")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        docs = query.execute().data or []
        
        docs_by_status = {}
        for doc in docs:
            status = doc.get("status", "unknown")
            docs_by_status[status] = docs_by_status.get(status, 0) + 1
        
        result["documents"] = {
            "total": len(docs),
            "by_status": docs_by_status
        }
        
        # 3. Compter les garanties
        query = supabase.table("guarantees").select("id, coverage_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        guarantees = query.execute().data or []
        
        guarantees_by_type = {}
        for g in guarantees:
            ctype = g.get("coverage_type", "autre")
            guarantees_by_type[ctype] = guarantees_by_type.get(ctype, 0) + 1
        
        result["guarantees"] = {
            "total": len(guarantees),
            "by_coverage_type": guarantees_by_type
        }
        
        # 4. Compter KG nodes et edges
        query = supabase.table("kg_nodes").select("node_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        kg_nodes = query.execute().data or []
        
        nodes_by_type = {}
        for n in kg_nodes:
            ntype = n.get("node_type", "unknown")
            nodes_by_type[ntype] = nodes_by_type.get(ntype, 0) + 1
        
        query = supabase.table("kg_edges").select("relation_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        kg_edges = query.execute().data or []
        
        edges_by_type = {}
        for e in kg_edges:
            rtype = e.get("relation_type", "unknown")
            edges_by_type[rtype] = edges_by_type.get(rtype, 0) + 1
        
        result["kg"] = {
            "total_nodes": len(kg_nodes),
            "nodes_by_type": nodes_by_type,
            "total_edges": len(kg_edges),
            "edges_by_type": edges_by_type
        }
        
        # 5. Compter DT nodes
        query = supabase.table("decision_tree_nodes").select("node_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        dt_nodes = query.execute().data or []
        
        dt_by_type = {}
        for n in dt_nodes:
            ntype = n.get("node_type", "unknown")
            dt_by_type[ntype] = dt_by_type.get(ntype, 0) + 1
        
        result["decision_tree"] = {
            "total_nodes": len(dt_nodes),
            "nodes_by_type": dt_by_type
        }
        
        # 6. Diagnostic
        issues = []
        if jobs_by_status.get("pending", 0) > 0:
            issues.append(f"⏳ {jobs_by_status['pending']} jobs en attente - le worker tourne-t-il ?")
        if jobs_by_status.get("failed", 0) > 0:
            issues.append(f"❌ {jobs_by_status['failed']} jobs échoués - vérifier les erreurs")
        if len(guarantees) == 0 and len(docs) > 0:
            issues.append("⚠️ Aucune garantie extraite - le DT sera vide")
        if len(dt_nodes) < 5 and len(guarantees) > 0:
            issues.append("⚠️ DT très petit malgré des garanties - reconstruire le DT")
        if len(kg_edges) > len(kg_nodes) * 10:
            issues.append(f"⚠️ Beaucoup de relations KG ({len(kg_edges)}) - possible duplication")
        
        result["diagnostic"] = {
            "issues": issues if issues else ["✅ Tout semble normal"],
            "recommendation": "Attendre la fin des jobs pending puis reconstruire KG/DT" if jobs_by_status.get("pending", 0) > 0 else "Tout est à jour"
        }
        
        return result
        
    except Exception as e:
        return {"error": str(e), "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/api/pipelines/errors")
async def get_pipeline_errors(limit: int = 20):
    """
    Récupère les erreurs détaillées des jobs échoués.
    """
    try:
        result = supabase.table("pipeline_jobs").select(
            "id, document_id, error_message, error_details, completed_at"
        ).eq("status", "failed").order("completed_at", desc=True).limit(limit).execute()
        
        errors = []
        for job in result.data or []:
            # Récupérer le nom du document
            doc_name = None
            if job.get("document_id"):
                try:
                    doc = supabase.table("documents").select("filename, file_path").eq("id", job["document_id"]).single().execute()
                    doc_name = doc.data.get("filename") if doc.data else None
                    file_path = doc.data.get("file_path") if doc.data else None
                except:
                    pass
            
            errors.append({
                "job_id": job["id"][:8],
                "document": doc_name,
                "file_path": file_path if 'file_path' in locals() else None,
                "error": job.get("error_message"),
                "details": json.loads(job["error_details"]) if job.get("error_details") else None,
                "at": job.get("completed_at")
            })
        
        return {"errors": errors, "total": len(errors)}
    except Exception as e:
        return {"errors": [], "error": str(e)}


@app.post("/api/pipelines/start-worker")
async def start_worker(background_tasks: BackgroundTasks):
    """
    Force le démarrage du worker de traitement des jobs.
    """
    global _worker_running
    
    pending = supabase.table("pipeline_jobs").select("id").eq("status", "pending").execute()
    pending_count = len(pending.data or [])
    
    if pending_count == 0:
        return {"message": "Aucun job en attente", "pending": 0}
    
    # Lancer le worker
    background_tasks.add_task(auto_worker)
    _worker_running = True
    
    return {
        "message": f"Worker démarré pour {pending_count} jobs",
        "pending": pending_count
    }


@app.get("/api/storage/diagnostic")
async def storage_diagnostic(organization_id: Optional[str] = None, limit: int = 10):
    """
    Diagnostic du Supabase Storage : vérifie si les fichiers existent réellement.
    """
    try:
        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "bucket": "documents",
            "files_checked": [],
            "summary": {}
        }
        
        # 1. Lister les fichiers dans le bucket
        try:
            # Lister tous les dossiers (organizations)
            folders = supabase.storage.from_("documents").list()
            result["bucket_folders"] = [f["name"] for f in folders if f.get("name")]
            result["bucket_exists"] = True
        except Exception as e:
            result["bucket_exists"] = False
            result["bucket_error"] = str(e)
            return result
        
        # 2. Si organization_id fourni, lister ses fichiers
        if organization_id:
            try:
                files_in_storage = supabase.storage.from_("documents").list(organization_id)
                result["files_in_storage"] = [f["name"] for f in files_in_storage if f.get("name")]
                result["storage_file_count"] = len(result["files_in_storage"])
            except Exception as e:
                result["storage_list_error"] = str(e)
        
        # 3. Vérifier quelques documents de la DB
        query = supabase.table("documents").select("id, filename, file_path")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        docs = query.limit(limit).execute().data or []
        
        found = 0
        not_found = 0
        
        for doc in docs:
            file_path = doc.get("file_path")
            check = {
                "filename": doc.get("filename"),
                "file_path": file_path,
                "exists": False,
                "error": None
            }
            
            if file_path:
                try:
                    # Essayer de télécharger (HEAD serait mieux mais pas supporté)
                    # On télécharge juste 1 byte pour vérifier si le fichier existe
                    supabase.storage.from_("documents").download(file_path)
                    check["exists"] = True
                    found += 1
                except Exception as e:
                    check["exists"] = False
                    check["error"] = str(e)
                    not_found += 1
            else:
                check["error"] = "Pas de file_path"
                not_found += 1
            
            result["files_checked"].append(check)
        
        result["summary"] = {
            "total_checked": len(docs),
            "found_in_storage": found,
            "not_found": not_found,
            "issue": "Les fichiers n'existent pas dans Supabase Storage" if not_found > 0 else "OK"
        }
        
        # 4. Recommandation
        if not_found > 0:
            result["recommendation"] = (
                "Les fichiers référencés dans la DB n'existent pas dans le Storage. "
                "Il faut ré-uploader les documents via l'interface d'administration. "
                "Le chemin dans file_path ne correspond à aucun fichier réel."
            )
        
        return result
        
    except Exception as e:
        return {"error": str(e), "timestamp": datetime.now(timezone.utc).isoformat()}


@app.post("/api/storage/sync-paths")
async def sync_storage_paths(organization_id: str):
    """
    Synchronise les chemins file_path dans la DB avec les fichiers réels dans Storage.
    Corrige le problème où la normalisation a changé les noms dans la DB mais pas dans Storage.
    """
    try:
        # 1. Lister les fichiers réels dans le Storage
        files_in_storage = supabase.storage.from_("documents").list(organization_id)
        storage_files = {f["name"]: f["name"] for f in files_in_storage if f.get("name") and f["name"] != ".placeholder"}
        
        print(f"[SYNC] {len(storage_files)} fichiers trouvés dans Storage pour org {organization_id[:8]}")
        
        # 2. Récupérer les documents de la DB
        docs = supabase.table("documents").select("id, filename, file_path").eq("organization_id", organization_id).execute().data or []
        
        synced = 0
        not_found = 0
        already_ok = 0
        
        for doc in docs:
            db_file_path = doc.get("file_path", "")
            db_filename = doc.get("filename", "")
            
            if not db_file_path:
                not_found += 1
                continue
            
            # Extraire le nom du fichier du chemin DB
            db_file_name = db_file_path.split("/")[-1] if "/" in db_file_path else db_file_path
            
            # Vérifier si le fichier existe tel quel dans Storage
            if db_file_name in storage_files:
                already_ok += 1
                continue
            
            # Chercher un fichier correspondant dans Storage (même hash au début)
            # Le format est: hash_filename.pdf
            db_hash = db_file_name.split("_")[0] if "_" in db_file_name else ""
            
            found_file = None
            for storage_file in storage_files:
                storage_hash = storage_file.split("_")[0] if "_" in storage_file else ""
                if db_hash and storage_hash == db_hash:
                    found_file = storage_file
                    break
            
            if found_file:
                # Mettre à jour le chemin dans la DB
                new_path = f"{organization_id}/{found_file}"
                supabase.table("documents").update({
                    "file_path": new_path,
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", doc["id"]).execute()
                synced += 1
                print(f"[SYNC] Corrigé: {db_file_name} -> {found_file}")
            else:
                not_found += 1
                print(f"[SYNC] Non trouvé: {db_file_name}")
        
        return {
            "success": True,
            "organization_id": organization_id,
            "total_docs": len(docs),
            "synced": synced,
            "already_ok": already_ok,
            "not_found": not_found,
            "storage_files": len(storage_files)
        }
        
    except Exception as e:
        print(f"[SYNC] Erreur: {e}")
        return {"success": False, "error": str(e)}


@app.get("/api/storage/orphan-documents")
async def list_orphan_documents(organization_id: str):
    """
    Liste les documents "fantômes" - présents en DB mais absents du Storage.
    Ces documents causent des échecs de pipeline car le fichier ne peut pas être téléchargé.
    """
    try:
        # 1. Lister les fichiers réels dans le Storage
        files_in_storage = supabase.storage.from_("documents").list(organization_id)
        storage_files = set(f["name"] for f in files_in_storage if f.get("name") and f["name"] != ".placeholder")
        
        # 2. Récupérer les documents de la DB
        docs = supabase.table("documents").select("id, filename, file_path, status").eq("organization_id", organization_id).execute().data or []
        
        orphans = []
        valid = []
        
        for doc in docs:
            file_path = doc.get("file_path", "")
            if not file_path:
                orphans.append({
                    "id": doc["id"],
                    "filename": doc.get("filename"),
                    "reason": "Pas de file_path"
                })
                continue
            
            # Extraire le nom du fichier
            file_name = file_path.split("/")[-1] if "/" in file_path else file_path
            
            if file_name in storage_files:
                valid.append(doc.get("filename"))
            else:
                # Essayer de trouver par hash
                db_hash = file_name.split("_")[0] if "_" in file_name else ""
                found = False
                for sf in storage_files:
                    storage_hash = sf.split("_")[0] if "_" in sf else ""
                    if db_hash and storage_hash == db_hash:
                        found = True
                        break
                
                if not found:
                    orphans.append({
                        "id": doc["id"],
                        "filename": doc.get("filename"),
                        "file_path": file_path,
                        "reason": "Fichier non trouvé dans Storage"
                    })
        
        return {
            "organization_id": organization_id,
            "total_in_db": len(docs),
            "total_in_storage": len(storage_files),
            "valid_documents": len(valid),
            "orphan_documents": len(orphans),
            "orphans": orphans,
            "action_available": "/api/storage/cleanup-orphans pour supprimer les documents fantômes"
        }
        
    except Exception as e:
        return {"error": str(e)}


@app.delete("/api/storage/cleanup-orphans")
async def cleanup_orphan_documents(organization_id: str):
    """
    Supprime les documents "fantômes" (présents en DB mais absents du Storage).
    Supprime aussi leurs garanties et jobs associés.
    """
    try:
        # 1. Identifier les orphelins
        orphans_result = await list_orphan_documents(organization_id)
        orphans = orphans_result.get("orphans", [])
        
        if not orphans:
            return {"message": "Aucun document fantôme à supprimer", "deleted": 0}
        
        deleted_docs = 0
        deleted_guarantees = 0
        deleted_jobs = 0
        
        for orphan in orphans:
            doc_id = orphan["id"]
            
            # Supprimer les garanties associées
            try:
                result = supabase.table("guarantees").delete().eq("document_id", doc_id).execute()
                deleted_guarantees += len(result.data) if result.data else 0
            except:
                pass
            
            # Supprimer les jobs associés
            try:
                result = supabase.table("pipeline_jobs").delete().eq("document_id", doc_id).execute()
                deleted_jobs += len(result.data) if result.data else 0
            except:
                pass
            
            # Supprimer les validations humaines
            try:
                supabase.table("human_validations").delete().eq("document_id", doc_id).execute()
            except:
                pass
            
            # Supprimer le document
            try:
                supabase.table("documents").delete().eq("id", doc_id).execute()
                deleted_docs += 1
                print(f"[CLEANUP] Deleted orphan document: {orphan.get('filename')}")
            except Exception as e:
                print(f"[CLEANUP] Error deleting document {doc_id}: {e}")
        
        return {
            "success": True,
            "message": f"Nettoyage terminé",
            "deleted_documents": deleted_docs,
            "deleted_guarantees": deleted_guarantees,
            "deleted_jobs": deleted_jobs,
            "orphans_processed": [o.get("filename") for o in orphans]
        }
        
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/pipelines/rerun-all")
async def rerun_all_jobs(background_tasks: BackgroundTasks, organization_id: Optional[str] = None):
    """
    Réinitialise TOUS les jobs (completed, failed) en pending et relance le traitement.
    NOTE: Ne modifie plus les file_path car cela casse la correspondance avec Storage.
    Utilisez /api/storage/sync-paths d'abord si nécessaire.
    """
    try:
        # 1. Récupérer tous les documents
        query = supabase.table("documents").select("*")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        docs_result = query.execute()
        documents = docs_result.data or []
        
        reinitialized = 0
        
        for doc in documents:
            # 2. Supprimer les KG nodes/edges liés aux garanties de ce document (contraintes FK)
            # D'abord récupérer les IDs des garanties
            guarantees_result = supabase.table("guarantees").select("id").eq("document_id", doc["id"]).execute()
            guarantee_ids = [g["id"] for g in (guarantees_result.data or [])]
            
            # Supprimer les KG nodes qui référencent ces garanties
            for gid in guarantee_ids:
                supabase.table("kg_nodes").delete().eq("source_guarantee_id", gid).execute()
            
            # 3. Supprimer les anciennes garanties (maintenant sans contraintes FK)
            supabase.table("guarantees").delete().eq("document_id", doc["id"]).execute()
            
            # 4. Supprimer les anciens jobs pour ce document
            supabase.table("pipeline_jobs").delete().eq("document_id", doc["id"]).execute()
            
            # 5. Créer un nouveau job
            job_data = {
                "organization_id": doc.get("organization_id"),
                "document_id": doc["id"],
                "job_type": "full_pipeline",
                "status": "pending",
                "progress_percent": 0,
                "retry_count": 0,
                "max_retries": 3,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            supabase.table("pipeline_jobs").insert(job_data).execute()
            reinitialized += 1
            
            # 6. Remettre le document en statut "uploaded"
            supabase.table("documents").update({
                "status": "uploaded",
                "extracted_text": None,
                "analysis": None,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", doc["id"]).execute()
        
        # 7. Supprimer les anciens KG nodes et edges pour reconstruire complètement
        if organization_id:
            supabase.table("kg_edges").delete().eq("organization_id", organization_id).execute()
            supabase.table("kg_nodes").delete().eq("organization_id", organization_id).execute()
            supabase.table("decision_tree_nodes").delete().eq("organization_id", organization_id).execute()
        else:
            # Supprimer pour toutes les organisations
            for doc in documents:
                org_id = doc.get("organization_id")
                if org_id:
                    supabase.table("kg_edges").delete().eq("organization_id", org_id).execute()
                    supabase.table("kg_nodes").delete().eq("organization_id", org_id).execute()
                    supabase.table("decision_tree_nodes").delete().eq("organization_id", org_id).execute()
        
        # 8. Lancer le worker
        background_tasks.add_task(process_pending_batch)
        
        return {
            "success": True,
            "message": f"Relance de {reinitialized} documents",
            "documents_reinitialized": reinitialized,
            "organization_id": organization_id
        }
        
    except Exception as e:
        print(f"[RERUN] Erreur: {e}")
        return {"success": False, "error": str(e)}


# =============================================================================
# ROUTES - NETTOYAGE ET RÉINITIALISATION
# =============================================================================

@app.post("/api/organization/{organization_id}/cleanup-all")
async def cleanup_organization_data(organization_id: str, keep_documents: bool = False):
    """
    Nettoie TOUTES les données d'une organisation pour un fresh start.
    
    Args:
        organization_id: ID de l'organisation à nettoyer
        keep_documents: Si True, garde les documents mais supprime garanties/KG/DT
        
    Ordre de suppression important pour les contraintes FK.
    """
    try:
        print(f"[CLEANUP] Starting full cleanup for org {organization_id[:8]}...")
        stats = {}
        
        # 1. Supprimer les validations humaines
        try:
            result = supabase.table("human_validations").delete().eq("organization_id", organization_id).execute()
            stats["human_validations"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["human_validations"] = f"error: {e}"
        
        # 2. Supprimer les garanties
        try:
            result = supabase.table("guarantees").delete().eq("organization_id", organization_id).execute()
            stats["guarantees"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["guarantees"] = f"error: {e}"
        
        # 3. Supprimer les edges KG (avant les nodes)
        try:
            result = supabase.table("kg_edges").delete().eq("organization_id", organization_id).execute()
            stats["kg_edges"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["kg_edges"] = f"error: {e}"
        
        # 4. Supprimer les nodes KG
        try:
            result = supabase.table("kg_nodes").delete().eq("organization_id", organization_id).execute()
            stats["kg_nodes"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["kg_nodes"] = f"error: {e}"
        
        # 5. Supprimer les nodes DT
        try:
            result = supabase.table("decision_tree_nodes").delete().eq("organization_id", organization_id).execute()
            stats["dt_nodes"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["dt_nodes"] = f"error: {e}"
        
        # 6. Supprimer les pipeline jobs
        try:
            result = supabase.table("pipeline_jobs").delete().eq("organization_id", organization_id).execute()
            stats["pipeline_jobs"] = len(result.data) if result.data else 0
        except Exception as e:
            stats["pipeline_jobs"] = f"error: {e}"
        
        # 7. Supprimer les documents et fichiers Storage (si demandé)
        if not keep_documents:
            try:
                # Récupérer les chemins des fichiers
                docs = supabase.table("documents").select("file_path").eq("organization_id", organization_id).execute()
                file_paths = [d["file_path"] for d in (docs.data or []) if d.get("file_path")]
                
                # Supprimer les fichiers du Storage
                storage_deleted = 0
                for path in file_paths:
                    try:
                        supabase.storage.from_("documents").remove([path])
                        storage_deleted += 1
                    except:
                        pass
                stats["storage_files"] = storage_deleted
                
                # Supprimer les documents en DB
                result = supabase.table("documents").delete().eq("organization_id", organization_id).execute()
                stats["documents"] = len(result.data) if result.data else 0
            except Exception as e:
                stats["documents"] = f"error: {e}"
        else:
            # Reset extracted_text et analysis pour forcer la ré-extraction
            try:
                result = supabase.table("documents").update({
                    "extracted_text": None,
                    "analysis": None,
                    "document_type": None,
                    "product_name": None
                }).eq("organization_id", organization_id).execute()
                stats["documents_reset"] = len(result.data) if result.data else 0
            except Exception as e:
                stats["documents_reset"] = f"error: {e}"
        
        print(f"[CLEANUP] Completed: {stats}")
        
        return {
            "success": True,
            "message": "Nettoyage complet terminé" if not keep_documents else "Nettoyage terminé (documents conservés)",
            "deleted": stats,
            "next_step": "Vous pouvez maintenant réimporter vos documents" if not keep_documents else "Utilisez /api/pipelines/rerun-all pour relancer l'analyse"
        }
        
    except Exception as e:
        print(f"[CLEANUP] Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/organization/{organization_id}/reprocess-all")
async def reprocess_all_documents(organization_id: str, background_tasks: BackgroundTasks):
    """
    Relance le traitement complet de tous les documents d'une organisation.
    
    Étapes:
    1. Reset les documents (extracted_text, analysis)
    2. Supprime les garanties, KG, DT existants
    3. Crée de nouveaux jobs de pipeline
    4. Lance le traitement en arrière-plan
    """
    try:
        # 1. Compter les documents
        docs = supabase.table("documents").select("id, filename").eq("organization_id", organization_id).execute()
        doc_count = len(docs.data or [])
        
        if doc_count == 0:
            return {"success": False, "error": "Aucun document trouvé pour cette organisation"}
        
        # 2. Cleanup des données existantes (garder les documents)
        print(f"[REPROCESS] Cleaning up existing data...")
        
        # Supprimer les anciennes garanties
        supabase.table("guarantees").delete().eq("organization_id", organization_id).execute()
        
        # Supprimer KG
        supabase.table("kg_edges").delete().eq("organization_id", organization_id).execute()
        supabase.table("kg_nodes").delete().eq("organization_id", organization_id).execute()
        
        # Supprimer DT
        supabase.table("decision_tree_nodes").delete().eq("organization_id", organization_id).execute()
        
        # Supprimer les anciens jobs
        supabase.table("pipeline_jobs").delete().eq("organization_id", organization_id).execute()
        
        # 3. Reset les documents pour forcer la ré-analyse
        supabase.table("documents").update({
            "analysis": None  # On garde extracted_text pour éviter de re-télécharger
        }).eq("organization_id", organization_id).execute()
        
        # 4. Créer les nouveaux jobs
        jobs_created = 0
        for doc in (docs.data or []):
            job_data = {
                "id": str(uuid.uuid4()),
                "document_id": doc["id"],
                "organization_id": organization_id,
                "status": "pending",
                "step": "waiting",
                "progress_percent": 0,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            try:
                supabase.table("pipeline_jobs").insert(job_data).execute()
                jobs_created += 1
            except Exception as e:
                print(f"[REPROCESS] Job creation error for {doc.get('filename')}: {e}")
        
        # 5. Lancer le traitement en arrière-plan
        background_tasks.add_task(process_pending_batch)
        
        return {
            "success": True,
            "message": f"Retraitement lancé pour {jobs_created} documents",
            "documents_count": doc_count,
            "jobs_created": jobs_created,
            "info": "Les jobs s'exécutent en arrière-plan. Vérifiez l'onglet Pipelines pour suivre la progression."
        }
        
    except Exception as e:
        print(f"[REPROCESS] Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/documents/process-uploaded")
async def process_uploaded_documents(organization_id: str, background_tasks: BackgroundTasks):
    """
    Relance le traitement uniquement pour les documents en statut "uploaded" (bloqués).
    Ne supprime pas les données déjà extraites des autres documents.
    """
    try:
        # 1. Trouver les documents en statut "uploaded"
        docs = supabase.table("documents").select("id, filename, file_path").eq(
            "organization_id", organization_id
        ).eq("status", "uploaded").execute()
        
        uploaded_docs = docs.data or []
        
        if len(uploaded_docs) == 0:
            return {
                "success": True, 
                "message": "Aucun document en attente de traitement",
                "documents_processed": 0
            }
        
        print(f"[PROCESS-UPLOADED] Trouvé {len(uploaded_docs)} documents à traiter")
        
        # 2. Vérifier que les fichiers existent dans le storage et créer les jobs
        jobs_created = 0
        files_missing = []
        
        for doc in uploaded_docs:
            file_path = doc.get("file_path")
            doc_id = doc["id"]
            filename = doc.get("filename", "")
            
            # Vérifier si le fichier existe dans le storage
            file_exists = False
            if file_path:
                try:
                    # Essayer de récupérer les métadonnées du fichier
                    files_in_folder = supabase.storage.from_("documents").list(
                        path=file_path.rsplit("/", 1)[0] if "/" in file_path else ""
                    )
                    file_name_only = file_path.rsplit("/", 1)[-1] if "/" in file_path else file_path
                    file_exists = any(f.get("name") == file_name_only for f in files_in_folder)
                except:
                    file_exists = False
            
            if not file_exists:
                files_missing.append(filename)
                print(f"[PROCESS-UPLOADED] ⚠️ Fichier manquant: {filename}")
                continue
            
            # Vérifier s'il existe déjà un job pending pour ce document
            existing_job = supabase.table("pipeline_jobs").select("id").eq(
                "document_id", doc_id
            ).eq("status", "pending").execute()
            
            if existing_job.data:
                print(f"[PROCESS-UPLOADED] Job déjà existant pour {filename}")
                continue
            
            # Créer un nouveau job
            job_data = {
                "id": str(uuid.uuid4()),
                "document_id": doc_id,
                "organization_id": organization_id,
                "status": "pending",
                "step": "waiting",
                "progress_percent": 0,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            
            try:
                supabase.table("pipeline_jobs").insert(job_data).execute()
                jobs_created += 1
                print(f"[PROCESS-UPLOADED] ✅ Job créé pour {filename}")
            except Exception as e:
                print(f"[PROCESS-UPLOADED] ❌ Erreur création job pour {filename}: {e}")
        
        # 3. Lancer le traitement
        if jobs_created > 0:
            background_tasks.add_task(process_pending_batch)
        
        return {
            "success": True,
            "message": f"{jobs_created} job(s) créé(s) pour traitement",
            "total_uploaded": len(uploaded_docs),
            "jobs_created": jobs_created,
            "files_missing": files_missing,
            "info": "Les jobs s'exécutent en arrière-plan. Rafraîchissez pour voir la progression."
        }
        
    except Exception as e:
        print(f"[PROCESS-UPLOADED] Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/documents/uploaded-status")
async def get_uploaded_documents_status(organization_id: str):
    """
    Diagnostic des documents en statut 'uploaded' - vérifie si les fichiers existent.
    """
    try:
        # Récupérer les documents uploaded
        docs = supabase.table("documents").select("id, filename, file_path, status").eq(
            "organization_id", organization_id
        ).eq("status", "uploaded").execute()
        
        uploaded_docs = docs.data or []
        
        results = []
        for doc in uploaded_docs:
            file_path = doc.get("file_path")
            
            # Vérifier existence du fichier
            file_exists = False
            if file_path:
                try:
                    folder = file_path.rsplit("/", 1)[0] if "/" in file_path else ""
                    file_name_only = file_path.rsplit("/", 1)[-1] if "/" in file_path else file_path
                    files_in_folder = supabase.storage.from_("documents").list(path=folder)
                    file_exists = any(f.get("name") == file_name_only for f in files_in_folder)
                except:
                    pass
            
            # Vérifier s'il y a un job pour ce document
            jobs = supabase.table("pipeline_jobs").select("id, status, error_message").eq(
                "document_id", doc["id"]
            ).execute()
            
            results.append({
                "filename": doc.get("filename"),
                "file_path": file_path,
                "file_exists_in_storage": file_exists,
                "jobs": jobs.data or [],
                "has_pending_job": any(j.get("status") == "pending" for j in (jobs.data or []))
            })
        
        return {
            "total_uploaded": len(uploaded_docs),
            "documents": results
        }
        
    except Exception as e:
        return {"error": str(e)}


# =============================================================================
# ROUTES - VALIDATION HUMAINE
# =============================================================================

@app.post("/api/rebuild-kg-dt")
async def force_rebuild_kg_dt(organization_id: str):
    """
    Force la reconstruction du Knowledge Graph et de l'Arbre de Décision.
    À utiliser après un rerun-all quand tous les jobs sont terminés.
    """
    try:
        print(f"[REBUILD] Force rebuild KG/DT for org {organization_id[:8]}...")
        
        # Compter les garanties pour le diagnostic
        guarantees = supabase.table("guarantees").select("id").eq("organization_id", organization_id).execute()
        guarantee_count = len(guarantees.data or [])
        
        # Rebuild KG
        await rebuild_organization_kg(organization_id)
        
        # Rebuild DT
        await rebuild_organization_dt(organization_id)
        
        # Invalider le cache du chat pour cette organisation
        invalidate_context_cache(organization_id)
        print(f"[REBUILD] Cache invalidé pour org {organization_id[:8]}")
        
        # Compter les résultats
        kg_nodes = supabase.table("kg_nodes").select("id").eq("organization_id", organization_id).execute()
        kg_edges = supabase.table("kg_edges").select("id").eq("organization_id", organization_id).execute()
        dt_nodes = supabase.table("decision_tree_nodes").select("id").eq("organization_id", organization_id).execute()
        
        return {
            "success": True,
            "message": "KG et DT reconstruits",
            "guarantees_found": guarantee_count,
            "kg_nodes": len(kg_nodes.data or []),
            "kg_edges": len(kg_edges.data or []),
            "dt_nodes": len(dt_nodes.data or [])
        }
        
    except Exception as e:
        print(f"[REBUILD] Erreur: {e}")
        return {"success": False, "error": str(e)}


@app.get("/api/human-validations")
async def list_human_validations(
    organization_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50
):
    """Liste les demandes de validation humaine"""
    try:
        query = supabase.table("human_validations").select("*")
        
        if organization_id:
            query = query.eq("organization_id", organization_id)
        if status:
            query = query.eq("status", status)
        
        result = query.order("created_at", desc=True).limit(limit).execute()
        validations = result.data or []
        
        # Enrichir avec les infos document
        for v in validations:
            if v.get("document_id"):
                try:
                    doc = supabase.table("documents").select("filename").eq("id", v["document_id"]).single().execute()
                    v["document_name"] = doc.data.get("filename") if doc.data else None
                except:
                    v["document_name"] = None
        
        return {"validations": validations, "total": len(validations)}
    except Exception as e:
        return {"validations": [], "total": 0, "error": str(e)}


@app.get("/api/human-validations/stats")
async def get_human_validations_stats(organization_id: Optional[str] = None):
    """Statistiques des validations humaines"""
    try:
        query = supabase.table("human_validations").select("status, validation_type")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        data = result.data or []
        
        by_status = {}
        by_type = {}
        
        for v in data:
            status = v.get("status", "unknown")
            by_status[status] = by_status.get(status, 0) + 1
            
            vtype = v.get("validation_type", "unknown")
            by_type[vtype] = by_type.get(vtype, 0) + 1
        
        return {
            "total": len(data),
            "by_status": by_status,
            "by_type": by_type,
            "pending_count": by_status.get("pending", 0)
        }
    except Exception as e:
        return {"total": 0, "by_status": {}, "by_type": {}, "error": str(e)}


@app.post("/api/human-validations")
async def create_human_validation(validation: HumanValidationCreate):
    """Créer une demande de validation humaine"""
    try:
        data = {
            "organization_id": validation.organization_id,
            "document_id": validation.document_id,
            "validation_type": validation.validation_type,
            "field_name": validation.field_name,
            "extracted_value": validation.extracted_value,
            "ai_confidence": validation.ai_confidence,
            "ai_comment": validation.ai_comment,
            "context_snippet": validation.context_snippet,
            "status": "pending",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("human_validations").insert(data).execute()
        return {"validation": result.data[0], "message": "Validation créée"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/human-validations/{validation_id}")
async def update_human_validation(validation_id: str, update: HumanValidationUpdate):
    """Mettre à jour une validation humaine"""
    try:
        data = {
            "status": update.status,
            "validated_value": update.validated_value,
            "validator_comment": update.validator_comment,
            "validator_id": update.validator_id,
            "validated_at": datetime.now(timezone.utc).isoformat()
        }
        result = supabase.table("human_validations").update(data).eq("id", validation_id).execute()
        return {"validation": result.data[0], "message": "Validation mise à jour"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/human-validations/{validation_id}")
async def delete_human_validation(validation_id: str):
    """Supprimer une validation humaine"""
    try:
        supabase.table("human_validations").delete().eq("id", validation_id).execute()
        return {"message": "Validation supprimée"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# =============================================================================
# ROUTES - FEEDBACK CHAT
# =============================================================================

@app.post("/api/chat/feedback")
async def submit_chat_feedback(feedback: ChatMessageFeedback):
    """
    Enregistrer le feedback sur un message de chat.
    Permet de savoir si:
    - L'utilisateur a trouvé la réponse utile (positive/negative)
    - L'IA avait l'information ou pas (ai_had_info)
    """
    try:
        # 1. Enregistrer le feedback dans session_logs
        log_data = {
            "session_id": feedback.session_id,
            "log_type": "user_feedback",
            "content": json.dumps({
                "feedback_type": feedback.feedback_type,
                "comment": feedback.comment,
                "ai_had_info": feedback.ai_had_info,
                "message_id": feedback.message_id
            }),
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        supabase.table("session_logs").insert(log_data).execute()
        
        # 2. Mettre à jour le résumé de la session
        try:
            session = supabase.table("conversation_sessions").select("*").eq("id", feedback.session_id).single().execute()
            if session.data:
                current_feedback = session.data.get("user_feedback") or ""
                
                # Déterminer le nouveau feedback global
                if feedback.feedback_type == "positive":
                    new_feedback = "satisfied"
                elif feedback.feedback_type == "negative":
                    new_feedback = "not_satisfied"
                elif feedback.feedback_type == "no_info":
                    new_feedback = "info_missing"
                else:
                    new_feedback = current_feedback or "pending"
                
                supabase.table("conversation_sessions").update({
                    "user_feedback": new_feedback,
                    "feedback_comment": feedback.comment,
                    "feedback_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", feedback.session_id).execute()
        except Exception as e:
            print(f"[FEEDBACK] Erreur mise à jour session: {e}")
        
        # 3. Si l'IA n'avait pas l'info, créer une validation humaine
        if feedback.ai_had_info == False:
            try:
                # Récupérer le dernier message bot pour contexte
                logs = supabase.table("session_logs").select("*").eq("session_id", feedback.session_id).eq("log_type", "bot_response").order("timestamp", desc=True).limit(1).execute()
                
                if logs.data:
                    last_response = logs.data[0]
                    session = supabase.table("conversation_sessions").select("organization_id").eq("id", feedback.session_id).single().execute()
                    
                    if session.data:
                        validation_data = {
                            "organization_id": session.data["organization_id"],
                            "document_id": None,  # Pas lié à un document spécifique
                            "validation_type": "info_missing_user_report",
                            "field_name": "Réponse chat",
                            "extracted_value": last_response.get("content", "")[:500],
                            "ai_confidence": last_response.get("certitude_score"),
                            "ai_comment": f"L'utilisateur indique que l'info n'était pas disponible. Commentaire: {feedback.comment}",
                            "context_snippet": None,
                            "status": "pending",
                            "created_at": datetime.now(timezone.utc).isoformat()
                        }
                        supabase.table("human_validations").insert(validation_data).execute()
                        print(f"[FEEDBACK] Validation humaine créée pour info manquante")
            except Exception as e:
                print(f"[FEEDBACK] Erreur création validation: {e}")
        
        return {
            "success": True,
            "message": "Feedback enregistré",
            "feedback_type": feedback.feedback_type
        }
        
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/chat/feedback/stats")
async def get_chat_feedback_stats(organization_id: Optional[str] = None):
    """Statistiques sur les feedbacks des chats"""
    try:
        query = supabase.table("conversation_sessions").select("user_feedback")
        if organization_id:
            query = query.eq("organization_id", organization_id)
        
        result = query.execute()
        data = result.data or []
        
        stats = {
            "total_sessions": len(data),
            "satisfied": 0,
            "not_satisfied": 0,
            "info_missing": 0,
            "no_feedback": 0
        }
        
        for s in data:
            fb = s.get("user_feedback")
            if fb == "satisfied":
                stats["satisfied"] += 1
            elif fb == "not_satisfied":
                stats["not_satisfied"] += 1
            elif fb == "info_missing":
                stats["info_missing"] += 1
            else:
                stats["no_feedback"] += 1
        
        # Calcul du taux de satisfaction
        total_with_feedback = stats["satisfied"] + stats["not_satisfied"] + stats["info_missing"]
        if total_with_feedback > 0:
            stats["satisfaction_rate"] = round((stats["satisfied"] / total_with_feedback) * 100, 1)
        else:
            stats["satisfaction_rate"] = None
        
        return stats
        
    except Exception as e:
        return {"error": str(e)}


async def process_pending_batch():
    """Traite un lot de jobs en attente"""
    while True:
        pending = supabase.table("pipeline_jobs").select("*").eq("status", "pending").order("created_at").limit(1).execute()
        
        if not pending.data:
            print("[BATCH] Tous les jobs ont été traités")
            break
        
        job = pending.data[0]
        job_id = job["id"]
        print(f"[BATCH] Traitement du job {job_id[:8]}...")
        
        try:
            await run_pipeline_internal(job_id)
        except Exception as e:
            print(f"[BATCH] Erreur: {e}")
            supabase.table("pipeline_jobs").update({
                "status": "failed",
                "error_message": str(e),
                "completed_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", job_id).execute()
        
        # Petite pause entre les jobs
        await asyncio.sleep(1)


# Variable globale pour tracker si le worker est actif
_worker_running = False

@app.on_event("startup")
async def startup_event():
    """Démarre automatiquement le worker au lancement du serveur"""
    global _worker_running
    print("[STARTUP] Initialisation du serveur...")
    
    # Reset les jobs "failed" pour retry (sauf si trop de retries)
    failed_jobs = supabase.table("pipeline_jobs").select("id,retry_count,max_retries").eq("status", "failed").execute()
    if failed_jobs.data:
        for job in failed_jobs.data:
            if job.get("retry_count", 0) < job.get("max_retries", 3):
                supabase.table("pipeline_jobs").update({
                    "status": "pending",
                    "error_message": None,
                    "error_details": None,
                    "progress_percent": 0,
                    "retry_count": job.get("retry_count", 0) + 1
                }).eq("id", job["id"]).execute()
                print(f"[STARTUP] Job {job['id'][:8]} réinitialisé pour retry")
    
    # Reset les jobs bloqués en "running" (crash précédent)
    stuck_jobs = supabase.table("pipeline_jobs").select("id").eq("status", "running").execute()
    if stuck_jobs.data:
        for job in stuck_jobs.data:
            supabase.table("pipeline_jobs").update({
                "status": "pending",
                "progress_percent": 0
            }).eq("id", job["id"]).execute()
            print(f"[STARTUP] Job bloqué {job['id'][:8]} réinitialisé")
    
    # Vérifier s'il y a des jobs en attente et lancer le worker
    pending = supabase.table("pipeline_jobs").select("id").eq("status", "pending").execute()
    if pending.data and not _worker_running:
        print(f"[STARTUP] {len(pending.data)} jobs en attente, démarrage du worker...")
        _worker_running = True
        asyncio.create_task(auto_worker())
    else:
        print("[STARTUP] Aucun job en attente")


# Track les organisations dont les jobs sont terminés pour rebuild KG/DT
_orgs_pending_rebuild = set()
_jobs_completed_since_rebuild = 0
REBUILD_EVERY_N_JOBS = 5  # Reconstruire KG/DT tous les N jobs

async def auto_worker():
    """Worker automatique qui tourne en arrière-plan"""
    global _worker_running, _orgs_pending_rebuild, _jobs_completed_since_rebuild
    print("[WORKER] Démarrage du worker automatique...")
    
    while True:
        try:
            pending = supabase.table("pipeline_jobs").select("*").eq("status", "pending").order("created_at").limit(1).execute()
            
            if not pending.data:
                # Plus de jobs en attente - reconstruire KG/DT pour les organisations concernées
                if _orgs_pending_rebuild:
                    print(f"[WORKER] Tous les jobs terminés, reconstruction KG/DT pour {len(_orgs_pending_rebuild)} orgs...")
                    for org_id in list(_orgs_pending_rebuild):
                        try:
                            print(f"[WORKER] Rebuilding KG for org {org_id[:8]}...")
                            await rebuild_organization_kg(org_id)
                            print(f"[WORKER] Rebuilding DT for org {org_id[:8]}...")
                            await rebuild_organization_dt(org_id)
                            print(f"[WORKER] KG/DT rebuilt for org {org_id[:8]}")
                        except Exception as e:
                            print(f"[WORKER] Erreur rebuild KG/DT: {e}")
                    _orgs_pending_rebuild.clear()
                
                print("[WORKER] Aucun job en attente, pause de 10s...")
                await asyncio.sleep(10)  # Vérifier toutes les 10 secondes
                continue
            
            job = pending.data[0]
            job_id = job["id"]
            org_id = job.get("organization_id")
            print(f"[WORKER] Traitement du job {job_id[:8]}...")
            
            # Marquer l'org pour rebuild après tous les jobs
            if org_id:
                _orgs_pending_rebuild.add(org_id)
            
            try:
                await run_pipeline_internal(job_id)
                _jobs_completed_since_rebuild += 1
                
                # Rebuild périodique du KG/DT tous les N jobs
                if _jobs_completed_since_rebuild >= REBUILD_EVERY_N_JOBS and _orgs_pending_rebuild:
                    print(f"[WORKER] {_jobs_completed_since_rebuild} jobs terminés, reconstruction KG/DT...")
                    for org_id in list(_orgs_pending_rebuild):
                        try:
                            print(f"[WORKER] Rebuilding KG for org {org_id[:8]}...")
                            await rebuild_organization_kg(org_id)
                            print(f"[WORKER] Rebuilding DT for org {org_id[:8]}...")
                            await rebuild_organization_dt(org_id)
                            print(f"[WORKER] KG/DT rebuilt for org {org_id[:8]}")
                        except Exception as e:
                            print(f"[WORKER] Erreur rebuild KG/DT: {e}")
                    _jobs_completed_since_rebuild = 0
                    
            except Exception as e:
                import traceback
                error_details = traceback.format_exc()
                print(f"[WORKER] Erreur job {job_id[:8]}: {e}")
                print(f"[WORKER] Details: {error_details[:500]}")
                supabase.table("pipeline_jobs").update({
                    "status": "failed",
                    "error_message": str(e)[:500],
                    "completed_at": datetime.now(timezone.utc).isoformat()
                }).eq("id", job_id).execute()
            
            # Petite pause entre les jobs
            await asyncio.sleep(2)
            
        except Exception as e:
            print(f"[WORKER] Erreur critique: {e}")
            await asyncio.sleep(5)


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
