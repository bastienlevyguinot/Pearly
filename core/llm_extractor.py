"""
LLM Extractor - Extraction intelligente des clauses de contrats d'assurance.

Ce module fournit des providers LLM pour:
- Extraction structurée des clauses
- Génération de règles de décision
- Mapping sémantique
- Explication en langage naturel
"""

from __future__ import annotations

import json
import logging
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

from .models import ClauseType, CoverageDecision, DocumentType, ExtractedClause

logger = logging.getLogger(__name__)


# =============================================================================
# PROMPTS
# =============================================================================

CLAUSE_EXTRACTION_SYSTEM_PROMPT = """Tu es un expert en analyse de contrats d'assurance français.
Ta mission est d'extraire les clauses structurées d'un document d'assurance.

Pour chaque clause identifiée, tu dois extraire:
1. type: le type de clause (guarantee, exclusion, condition, franchise, plafond, delai_carence, definition, procedure, other)
2. title: un titre court et descriptif
3. content: le contenu textuel original
4. section_ref: la référence de l'article/section (ex: "Article 3.2")
5. structured_data: données structurées extraites (montants, conditions, etc.)
6. confidence: score de confiance de 0.0 à 1.0

RÈGLES IMPORTANTES:
- Sois précis dans l'identification des garanties vs exclusions
- Extrais les montants, pourcentages, et conditions spécifiques
- Conserve les références aux articles originaux
- Note les délais de carence et franchises
- Identifie les conditions d'application

Réponds en JSON valide uniquement."""

CLAUSE_EXTRACTION_USER_PROMPT = """Analyse le document d'assurance suivant et extrais toutes les clauses importantes.

Type de document: {doc_type}

--- DÉBUT DU DOCUMENT ---
{text}
--- FIN DU DOCUMENT ---

Retourne un JSON avec la structure suivante:
{{
  "clauses": [
    {{
      "type": "guarantee|exclusion|condition|franchise|plafond|delai_carence|definition|procedure|other",
      "title": "Titre de la clause",
      "content": "Contenu textuel original",
      "section_ref": "Article X.X",
      "structured_data": {{
        "coverage_amount": "100% BR",
        "conditions": ["condition1", "condition2"],
        "franchise": "0€",
        "plafond": "1000€/an"
      }},
      "confidence": 0.95
    }}
  ],
  "metadata": {{
    "product_type": "santé|prévoyance|auto|habitation",
    "detected_tiers": ["Socle", "Intermédiaire", "Supérieur"]
  }}
}}"""

RULE_GENERATION_SYSTEM_PROMPT = """Tu es un expert en modélisation de règles métier pour l'assurance.
Ta mission est de convertir des clauses de contrat en règles de décision exécutables.

Pour chaque clause, génère des règles avec:
1. name: nom descriptif de la règle
2. description: description de ce que fait la règle
3. conditions: conditions JSON pour déclencher la règle
4. outcome: covered, not_covered, partial, conditional
5. coverage_details: détails de la couverture si applicable

RÈGLES POUR LES CONDITIONS:
- Utilise un format JSON-like avec des opérateurs:
  - {"field": "value"} pour égalité
  - {"field": {"$in": ["val1", "val2"]}} pour inclusion
  - {"field": {"$gt": 100}} pour comparaison
  - {"$and": [{...}, {...}]} pour ET logique
  - {"$or": [{...}, {...}]} pour OU logique

Réponds en JSON valide uniquement."""

RULE_GENERATION_USER_PROMPT = """Génère des règles de décision pour la clause suivante:

Type: {clause_type}
Titre: {title}
Contenu: {content}
Données structurées: {structured_data}

Retourne un JSON:
{{
  "rules": [
    {{
      "name": "Nom de la règle",
      "description": "Description",
      "conditions": {{}},
      "outcome": "covered|not_covered|partial|conditional",
      "coverage_details": {{}}
    }}
  ]
}}"""

SEMANTIC_MAPPING_PROMPT = """Tu es un expert en terminologie de l'assurance française.
Convertis la question suivante en termes techniques d'assurance.

Question utilisateur: {question}

Identifie:
1. risk_type: type de risque/sinistre (ex: hospitalisation, incendie, vol)
2. cause: cause du sinistre (ex: maladie, accident, acte_volontaire)
3. context: contexte pertinent (ex: lieu, moment, montant)
4. guarantee_keywords: mots-clés de garanties potentiellement concernées
5. intent: intention (coverage_check, explanation, comparison, procedure)

Réponds en JSON:
{{
  "risk_type": "...",
  "cause": "...",
  "context": {{}},
  "guarantee_keywords": [],
  "intent": "...",
  "mapped_concepts": []
}}"""

EXPLANATION_PROMPT = """Tu es un conseiller en assurance qui explique les décisions de couverture de manière claire et accessible.

Décision du système:
- Résultat: {decision}
- Montant couvert: {coverage_amount}
- Franchise: {franchise}
- Conditions: {conditions}

Clause source:
{source_clause}

Question originale de l'utilisateur:
{user_question}

Génère une réponse:
1. Claire et compréhensible par un non-expert
2. Qui cite la clause source
3. Qui explique les conditions
4. Qui indique les prochaines étapes si nécessaire

Réponds en français courant, sans jargon excessif."""


# =============================================================================
# BASE PROVIDER
# =============================================================================

class BaseLLMProvider(ABC):
    """Provider LLM abstrait"""
    
    @abstractmethod
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Génère une completion à partir des prompts"""
        pass
    
    def extract_clauses(self, text: str, doc_type: DocumentType) -> list[dict[str, Any]]:
        """Extrait les clauses structurées d'un texte"""
        
        # Troncature si texte trop long (limite token)
        max_chars = 15000
        if len(text) > max_chars:
            logger.warning(f"Text truncated from {len(text)} to {max_chars} chars")
            text = text[:max_chars] + "\n...[TRUNCATED]..."
        
        user_prompt = CLAUSE_EXTRACTION_USER_PROMPT.format(
            doc_type=doc_type.value,
            text=text,
        )
        
        try:
            response = self.complete(CLAUSE_EXTRACTION_SYSTEM_PROMPT, user_prompt)
            data = self._parse_json_response(response)
            return data.get("clauses", [])
        except Exception as e:
            logger.error(f"Clause extraction error: {e}")
            return []
    
    def generate_rules(self, clause: ExtractedClause) -> list[dict[str, Any]]:
        """Génère des règles de décision à partir d'une clause"""
        
        user_prompt = RULE_GENERATION_USER_PROMPT.format(
            clause_type=clause.clause_type.value,
            title=clause.title,
            content=clause.content,
            structured_data=json.dumps(clause.structured_data, ensure_ascii=False),
        )
        
        try:
            response = self.complete(RULE_GENERATION_SYSTEM_PROMPT, user_prompt)
            data = self._parse_json_response(response)
            return data.get("rules", [])
        except Exception as e:
            logger.error(f"Rule generation error: {e}")
            return []
    
    def map_semantic(self, question: str) -> dict[str, Any]:
        """Mapping sémantique question -> termes techniques"""
        
        user_prompt = SEMANTIC_MAPPING_PROMPT.format(question=question)
        
        try:
            response = self.complete("Tu es un expert en assurance.", user_prompt)
            return self._parse_json_response(response)
        except Exception as e:
            logger.error(f"Semantic mapping error: {e}")
            return {}
    
    def generate_explanation(
        self,
        decision: CoverageDecision,
        coverage_amount: str,
        franchise: str,
        conditions: list[str],
        source_clause: str,
        user_question: str,
    ) -> str:
        """Génère une explication en langage naturel"""
        
        user_prompt = EXPLANATION_PROMPT.format(
            decision=decision.value,
            coverage_amount=coverage_amount or "Non spécifié",
            franchise=franchise or "Non spécifiée",
            conditions=", ".join(conditions) if conditions else "Aucune",
            source_clause=source_clause,
            user_question=user_question,
        )
        
        try:
            return self.complete("Tu es un conseiller en assurance bienveillant.", user_prompt)
        except Exception as e:
            logger.error(f"Explanation generation error: {e}")
            return "Impossible de générer l'explication."
    
    def _parse_json_response(self, response: str) -> dict[str, Any]:
        """Parse une réponse JSON du LLM"""
        
        # Nettoyer la réponse
        response = response.strip()
        
        # Essayer d'extraire le JSON si entouré de markdown
        json_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", response)
        if json_match:
            response = json_match.group(1)
        
        # Parser le JSON
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Fallback: chercher le premier { et dernier }
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(response[start:end])
            raise


# =============================================================================
# MISTRAL PROVIDER
# =============================================================================

class MistralProvider(BaseLLMProvider):
    """Provider pour Mistral AI API"""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "mistral-large-latest",
        base_url: str = "https://api.mistral.ai/v1",
    ):
        self.api_key = api_key or os.getenv("MISTRAL_API_KEY")
        self.model = model
        self.base_url = base_url
        
        if not self.api_key:
            logger.warning("MISTRAL_API_KEY not set - MistralProvider will not work")
    
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        import requests
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,  # Basse température pour extraction précise
        }
        
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        
        data = response.json()
        return data["choices"][0]["message"]["content"]


# =============================================================================
# OPENAI PROVIDER
# =============================================================================

class OpenAIProvider(BaseLLMProvider):
    """Provider pour OpenAI API"""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gpt-4-turbo-preview",
        base_url: str = "https://api.openai.com/v1",
    ):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model
        self.base_url = base_url
        
        if not self.api_key:
            logger.warning("OPENAI_API_KEY not set - OpenAIProvider will not work")
    
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        import requests
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        
        data = response.json()
        return data["choices"][0]["message"]["content"]


# =============================================================================
# OLLAMA PROVIDER (Local)
# =============================================================================

class OllamaProvider(BaseLLMProvider):
    """Provider pour Ollama (modèles locaux)"""
    
    def __init__(
        self,
        model: str = "mistral",
        base_url: str = "http://localhost:11434",
    ):
        self.model = model
        self.base_url = base_url
    
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        import requests
        
        payload = {
            "model": self.model,
            "prompt": f"{system_prompt}\n\n{user_prompt}",
            "stream": False,
            "options": {
                "temperature": 0.1,
            },
        }
        
        response = requests.post(
            f"{self.base_url}/api/generate",
            json=payload,
            timeout=300,
        )
        response.raise_for_status()
        
        data = response.json()
        return data["response"]


# =============================================================================
# GEMINI PROVIDER (Google)
# =============================================================================

GEMINI_EXPLANATION_PROMPT = """Tu es un conseiller en assurance virtuel expert et bienveillant.
Tu dois expliquer de manière claire, professionnelle et humaine la décision de couverture à un assuré.

CONTEXTE DE LA DÉCISION:
- Question de l'utilisateur: {user_question}
- Décision: {decision}
- Montant de couverture: {coverage_amount}
- Franchise: {franchise}
- Conditions appliquées: {conditions}
- Source contractuelle: {source_clause}

INSTRUCTIONS:
1. Commence par répondre directement à la question (oui/non/partiellement)
2. Explique le montant de remboursement de façon claire
3. Mentionne les conditions ou restrictions importantes
4. Si pertinent, cite la source contractuelle
5. Termine par un conseil pratique ou une action à entreprendre
6. Utilise un ton professionnel mais accessible
7. Sois concis (3-5 phrases maximum)

IMPORTANT: Réponds en français, de manière naturelle et empathique."""


class GeminiProvider(BaseLLMProvider):
    """Provider pour Google Gemini API"""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gemini-2.0-flash",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
    ):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model = model
        self.base_url = base_url
        
        if not self.api_key:
            logger.warning("GEMINI_API_KEY not set - GeminiProvider will not work")
    
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        import requests
        
        headers = {
            "Content-Type": "application/json",
            "X-goog-api-key": self.api_key,
        }
        
        # Gemini utilise un format différent - on combine system et user prompts
        combined_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"
        
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": combined_prompt}
                    ]
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "topK": 40,
                "topP": 0.95,
                "maxOutputTokens": 2048,
            }
        }
        
        url = f"{self.base_url}/models/{self.model}:generateContent"
        
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        
        data = response.json()
        
        # Extraire le texte de la réponse Gemini
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as e:
            logger.error(f"Gemini response parsing error: {e}, response: {data}")
            raise ValueError(f"Invalid Gemini response format: {data}")
    
    def generate_explanation(
        self,
        decision: CoverageDecision,
        coverage_amount: str,
        franchise: str,
        conditions: list[str],
        source_clause: str,
        user_question: str,
    ) -> str:
        """Génère une explication en langage naturel avec Gemini"""
        
        decision_text = {
            CoverageDecision.COVERED: "COUVERT",
            CoverageDecision.NOT_COVERED: "NON COUVERT",
            CoverageDecision.PARTIAL: "PARTIELLEMENT COUVERT",
            CoverageDecision.CONDITIONAL: "COUVERT SOUS CONDITIONS",
            CoverageDecision.UNKNOWN: "INDÉTERMINÉ",
        }.get(decision, "INDÉTERMINÉ")
        
        prompt = GEMINI_EXPLANATION_PROMPT.format(
            user_question=user_question,
            decision=decision_text,
            coverage_amount=coverage_amount or "Non spécifié",
            franchise=franchise or "Aucune",
            conditions=", ".join(conditions) if conditions else "Aucune condition particulière",
            source_clause=source_clause[:500] if source_clause else "Non disponible",
        )
        
        try:
            return self.complete("", prompt)
        except Exception as e:
            logger.error(f"Gemini explanation error: {e}")
            # Fallback vers une réponse basique
            return self._fallback_explanation(decision, coverage_amount, franchise, source_clause)
    
    def _fallback_explanation(
        self,
        decision: CoverageDecision,
        coverage_amount: str,
        franchise: str,
        source_clause: str,
    ) -> str:
        """Réponse de secours si Gemini échoue"""
        if decision == CoverageDecision.COVERED:
            response = "✅ **Oui, vous êtes couvert** pour cette situation."
            if coverage_amount:
                response += f"\n\n📋 **Remboursement**: {coverage_amount}"
        elif decision == CoverageDecision.NOT_COVERED:
            response = "❌ **Non, cette situation n'est pas couverte** par votre contrat."
        else:
            response = "❓ Je ne peux pas déterminer votre couverture avec certitude."
        return response


# =============================================================================
# MOCK PROVIDER (pour tests)
# =============================================================================

class MockLLMProvider(BaseLLMProvider):
    """Provider mock pour tests sans API - génère des réponses naturelles"""
    
    def __init__(self, responses: Optional[dict[str, str]] = None):
        self.responses = responses or {}
        self.call_count = 0
    
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.call_count += 1
        
        # Réponses par défaut pour les tests
        if "clause" in user_prompt.lower() and "extract" in system_prompt.lower():
            return json.dumps({
                "clauses": [
                    {
                        "type": "guarantee",
                        "title": "Hospitalisation",
                        "content": "Prise en charge des frais d'hospitalisation",
                        "section_ref": "Article 3.1",
                        "structured_data": {"coverage_amount": "100% BR"},
                        "confidence": 0.9,
                    }
                ],
                "metadata": {"product_type": "santé"},
            })
        
        if "règle" in user_prompt.lower() or "rule" in user_prompt.lower():
            return json.dumps({
                "rules": [
                    {
                        "name": "Hospitalisation coverage",
                        "description": "Couverture hospitalisation standard",
                        "conditions": {"risk_type": "hospitalisation"},
                        "outcome": "covered",
                        "coverage_details": {"amount": "100% BR"},
                    }
                ]
            })
        
        # Pour les explications, retourner du texte naturel
        return "Réponse générée par le système."
    
    def generate_explanation(
        self,
        decision: CoverageDecision,
        coverage_amount: str,
        franchise: str,
        conditions: list[str],
        source_clause: str,
        user_question: str,
    ) -> str:
        """Génère une explication en langage naturel (version mock améliorée)"""
        self.call_count += 1
        
        # Générer une vraie réponse textuelle basée sur la décision
        if decision == CoverageDecision.COVERED:
            response = f"✅ **Oui, vous êtes couvert** pour cette situation."
            if coverage_amount:
                response += f"\n\n📋 **Remboursement**: {coverage_amount}"
            if franchise:
                response += f"\n💰 **Franchise applicable**: {franchise}"
        elif decision == CoverageDecision.NOT_COVERED:
            response = "❌ **Non, cette situation n'est pas couverte** par votre contrat."
            if source_clause:
                response += f"\n\n📖 Selon les conditions générales:\n> \"{source_clause[:200]}...\""
        elif decision == CoverageDecision.PARTIAL:
            response = f"⚠️ **Vous êtes partiellement couvert** pour cette situation."
            if coverage_amount:
                response += f"\n\n📋 **Remboursement limité à**: {coverage_amount}"
        elif decision == CoverageDecision.CONDITIONAL:
            response = "⚡ **Vous êtes couvert sous certaines conditions**."
            if conditions:
                response += "\n\n📋 **Conditions à remplir**:\n" + "\n".join(f"  • {c}" for c in conditions[:3])
        else:
            response = "❓ Je ne peux pas déterminer votre couverture avec certitude.\n\n💡 Je vous recommande de contacter votre conseiller."
        
        return response


# =============================================================================
# FACTORY
# =============================================================================

def create_llm_provider(
    provider_type: str = "gemini",
    **kwargs,
) -> BaseLLMProvider:
    """
    Factory pour créer un provider LLM.
    
    Args:
        provider_type: "gemini", "mistral", "openai", "ollama", "mock"
        **kwargs: arguments spécifiques au provider
    """
    providers = {
        "gemini": GeminiProvider,
        "mistral": MistralProvider,
        "openai": OpenAIProvider,
        "ollama": OllamaProvider,
        "mock": MockLLMProvider,
    }
    
    if provider_type not in providers:
        raise ValueError(f"Unknown provider: {provider_type}. Available: {list(providers.keys())}")
    
    return providers[provider_type](**kwargs)
