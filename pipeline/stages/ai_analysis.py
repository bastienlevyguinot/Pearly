"""
Stage d'analyse IA - Extraction intelligente et détection des manques.

Ce module gère:
- L'analyse du texte via LLM (Gemini par défaut)
- L'extraction structurée des informations
- La détection des informations manquantes
- La génération de questions pour l'assureur
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from ..models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
    ExtractionResult,
    ExtractedInformation,
    MissingInformation,
    InformationType,
    MissingInfoSeverity,
)


@dataclass
class AIAnalysisConfig:
    """Configuration pour l'analyse IA"""
    provider: str = "gemini"            # gemini, openai, mistral, ollama
    model: str = "gemini-2.0-flash"
    api_key: str = ""
    temperature: float = 0.2
    max_tokens: int = 4096
    
    # Options d'extraction
    extract_guarantees: bool = True
    extract_exclusions: bool = True
    extract_conditions: bool = True
    extract_tarifs: bool = True
    detect_missing: bool = True
    
    # Seuils
    min_confidence: float = 0.6
    missing_info_threshold: float = 0.7


# Prompts pour l'extraction structurée
EXTRACTION_SYSTEM_PROMPT = """Tu es un expert en analyse de contrats d'assurance.
Ta tâche est d'extraire et structurer les informations d'un document de contrat.

Tu dois identifier:
1. **Garanties**: Ce qui est couvert, avec les montants et conditions
2. **Exclusions**: Ce qui n'est pas couvert
3. **Conditions**: Délais, franchises, plafonds, conditions d'application
4. **Informations produit**: Nom, code, assureur, dates

Réponds UNIQUEMENT en JSON valide avec cette structure:
{
  "product_info": {
    "name": "...",
    "code": "...",
    "insurer": "...",
    "effective_date": "..."
  },
  "guarantees": [
    {
      "title": "...",
      "description": "...",
      "coverage_type": "...",
      "amount": "...",
      "conditions": ["..."],
      "source_section": "..."
    }
  ],
  "exclusions": [
    {
      "title": "...",
      "description": "...",
      "conditions": ["..."]
    }
  ],
  "conditions_generales": [
    {
      "type": "franchise|delai|plafond|procedure",
      "description": "...",
      "value": "...",
      "applies_to": ["..."]
    }
  ]
}"""

MISSING_INFO_SYSTEM_PROMPT = """Tu es un expert en analyse de contrats d'assurance.
Analyse le document suivant et identifie les informations MANQUANTES ou INCOMPLÈTES.

Pour un contrat complet, on s'attend à trouver:
- Garanties avec montants précis et conditions
- Exclusions clairement définies
- Délais de carence
- Franchises
- Plafonds annuels
- Procédures de remboursement
- Conditions de résiliation

Réponds UNIQUEMENT en JSON valide avec cette structure:
{
  "missing_info": [
    {
      "type": "guarantee|exclusion|condition|franchise|plafond|tarif|delai|procedure",
      "description": "Description de l'information manquante",
      "severity": "critical|high|medium|low",
      "context": "Section ou garantie concernée",
      "question": "Question à poser à l'assureur"
    }
  ],
  "completeness_score": 0.0 à 1.0,
  "analysis_notes": "Notes sur la qualité du document"
}"""


class AIAnalysisStage:
    """
    Stage d'analyse IA pour extraction intelligente.
    
    Fonctionnalités:
    - Extraction structurée via LLM
    - Détection des informations manquantes
    - Génération de questions pour complétion
    - Scoring de confiance
    """
    
    def __init__(self, config: AIAnalysisConfig):
        self.config = config
        self._provider = None
        self._init_provider()
    
    def _init_provider(self) -> None:
        """Initialise le provider LLM"""
        if self.config.provider == "gemini":
            self._provider = GeminiAnalyzer(
                api_key=self.config.api_key,
                model=self.config.model,
            )
        elif self.config.provider == "mock":
            self._provider = MockAnalyzer()
        else:
            # Fallback sur mock pour les autres providers
            self._provider = MockAnalyzer()
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Exécute l'analyse IA sur un document.
        
        Args:
            document: Le document avec texte extrait
            
        Returns:
            Le document avec les informations extraites
        """
        start_time = datetime.now()
        
        document.advance_stage(ProcessingStage.AI_ANALYSIS, "Début analyse IA")
        
        try:
            if not document.raw_text:
                raise ValueError("Le document n'a pas de texte extrait")
            
            # 1. Extraction structurée
            extraction_data = self._extract_information(document.raw_text)
            
            # 2. Détection des manques
            missing_data = {}
            if self.config.detect_missing:
                missing_data = self._detect_missing_info(document.raw_text)
            
            # 3. Construire le résultat d'extraction
            extraction_result = self._build_extraction_result(
                document,
                extraction_data,
                missing_data,
                start_time,
            )
            
            document.extraction_result = extraction_result
            
            # 4. Déterminer l'étape suivante
            critical_missing = [
                m for m in extraction_result.missing_info
                if m.severity == MissingInfoSeverity.CRITICAL
            ]
            
            if critical_missing:
                # Des infos critiques manquent -> attente complétion
                document.advance_stage(
                    ProcessingStage.PENDING_COMPLETION,
                    f"{len(critical_missing)} informations critiques manquantes"
                )
                document.state = DocumentState.REVIEW_REQUIRED
            else:
                # Passer à la validation humaine
                document.advance_stage(
                    ProcessingStage.HUMAN_VALIDATION,
                    f"Extraction terminée: {len(extraction_result.extracted_info)} éléments"
                )
            
            return document
            
        except Exception as e:
            document.log_error(
                ProcessingStage.AI_ANALYSIS,
                str(e),
                {"text_length": len(document.raw_text or "")}
            )
            raise
    
    def _extract_information(self, text: str) -> dict:
        """Extrait les informations structurées du texte"""
        # Limiter le texte pour l'API
        max_chars = 30000
        truncated_text = text[:max_chars] if len(text) > max_chars else text
        
        prompt = f"""Analyse ce document de contrat d'assurance et extrais les informations.

DOCUMENT:
{truncated_text}

Réponds en JSON valide."""

        response = self._provider.analyze(
            system_prompt=EXTRACTION_SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        
        return self._parse_json_response(response)
    
    def _detect_missing_info(self, text: str) -> dict:
        """Détecte les informations manquantes"""
        max_chars = 30000
        truncated_text = text[:max_chars] if len(text) > max_chars else text
        
        prompt = f"""Analyse ce document et identifie les informations manquantes ou incomplètes.

DOCUMENT:
{truncated_text}

Réponds en JSON valide."""

        response = self._provider.analyze(
            system_prompt=MISSING_INFO_SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        
        return self._parse_json_response(response)
    
    def _parse_json_response(self, response: str) -> dict:
        """Parse une réponse JSON du LLM"""
        # Nettoyer la réponse
        response = response.strip()
        
        # Extraire le JSON s'il est dans un bloc de code
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
        if json_match:
            response = json_match.group(1).strip()
        
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Tenter de corriger les erreurs communes
            response = re.sub(r',\s*}', '}', response)
            response = re.sub(r',\s*]', ']', response)
            try:
                return json.loads(response)
            except json.JSONDecodeError:
                return {}
    
    def _build_extraction_result(
        self,
        document: PipelineDocument,
        extraction_data: dict,
        missing_data: dict,
        start_time: datetime,
    ) -> ExtractionResult:
        """Construit le résultat d'extraction complet"""
        
        result = ExtractionResult(
            document_id=document.doc_id,
            extracted_at=datetime.now(),
            ai_model_used=f"{self.config.provider}/{self.config.model}",
        )
        
        # Infos produit
        product_info = extraction_data.get("product_info", {})
        result.product_name = product_info.get("name", "")
        result.product_code = product_info.get("code", "")
        result.insurer = product_info.get("insurer", "")
        result.effective_date = product_info.get("effective_date")
        
        # Garanties
        for g in extraction_data.get("guarantees", []):
            info = ExtractedInformation(
                info_type=InformationType.GUARANTEE,
                title=g.get("title", ""),
                content=g.get("description", ""),
                structured_data={
                    "coverage_type": g.get("coverage_type"),
                    "amount": g.get("amount"),
                    "conditions": g.get("conditions", []),
                },
                source_section=g.get("source_section", ""),
                confidence=0.8,
                needs_validation=True,
            )
            result.extracted_info.append(info)
        
        # Exclusions
        for e in extraction_data.get("exclusions", []):
            info = ExtractedInformation(
                info_type=InformationType.EXCLUSION,
                title=e.get("title", ""),
                content=e.get("description", ""),
                structured_data={
                    "conditions": e.get("conditions", []),
                },
                confidence=0.8,
                needs_validation=True,
            )
            result.extracted_info.append(info)
        
        # Conditions générales
        for c in extraction_data.get("conditions_generales", []):
            info_type_map = {
                "franchise": InformationType.FRANCHISE,
                "delai": InformationType.DELAI,
                "plafond": InformationType.PLAFOND,
                "procedure": InformationType.PROCEDURE,
            }
            info = ExtractedInformation(
                info_type=info_type_map.get(c.get("type"), InformationType.CONDITION),
                title=c.get("type", ""),
                content=c.get("description", ""),
                structured_data={
                    "value": c.get("value"),
                    "applies_to": c.get("applies_to", []),
                },
                confidence=0.8,
                needs_validation=True,
            )
            result.extracted_info.append(info)
        
        # Informations manquantes
        severity_map = {
            "critical": MissingInfoSeverity.CRITICAL,
            "high": MissingInfoSeverity.HIGH,
            "medium": MissingInfoSeverity.MEDIUM,
            "low": MissingInfoSeverity.LOW,
        }
        
        info_type_map = {
            "guarantee": InformationType.GUARANTEE,
            "exclusion": InformationType.EXCLUSION,
            "condition": InformationType.CONDITION,
            "franchise": InformationType.FRANCHISE,
            "plafond": InformationType.PLAFOND,
            "tarif": InformationType.TARIF,
            "delai": InformationType.DELAI,
            "procedure": InformationType.PROCEDURE,
        }
        
        for m in missing_data.get("missing_info", []):
            missing = MissingInformation(
                info_type=info_type_map.get(m.get("type"), InformationType.CONDITION),
                description=m.get("description", ""),
                context=m.get("context", ""),
                severity=severity_map.get(m.get("severity"), MissingInfoSeverity.MEDIUM),
                suggested_question=m.get("question", ""),
            )
            result.missing_info.append(missing)
        
        # Calculer la confiance globale
        completeness = missing_data.get("completeness_score", 0.7)
        result.extraction_confidence = completeness
        
        # Temps de traitement
        result.processing_time_seconds = (datetime.now() - start_time).total_seconds()
        
        return result


class GeminiAnalyzer:
    """Analyseur utilisant Google Gemini"""
    
    def __init__(self, api_key: str, model: str = "gemini-2.0-flash"):
        self.api_key = api_key
        self.model = model
        self._client = None
        self._init_client()
    
    def _init_client(self) -> None:
        """Initialise le client Gemini"""
        try:
            import google.generativeai as genai
            genai.configure(api_key=self.api_key)
            self._client = genai.GenerativeModel(self.model)
        except ImportError:
            raise ImportError(
                "google-generativeai n'est pas installé. "
                "Installez-le avec: pip install google-generativeai"
            )
    
    def analyze(self, system_prompt: str, user_prompt: str) -> str:
        """Exécute une analyse via Gemini"""
        full_prompt = f"{system_prompt}\n\n{user_prompt}"
        
        response = self._client.generate_content(
            full_prompt,
            generation_config={
                "temperature": 0.2,
                "max_output_tokens": 4096,
            }
        )
        
        return response.text


class MockAnalyzer:
    """Analyseur mock pour les tests"""
    
    def analyze(self, system_prompt: str, user_prompt: str) -> str:
        """Retourne une réponse mock"""
        return json.dumps({
            "product_info": {
                "name": "Produit Test",
                "code": "TEST-001",
                "insurer": "Assureur Test",
                "effective_date": "2024-01-01"
            },
            "guarantees": [
                {
                    "title": "Hospitalisation",
                    "description": "Prise en charge des frais d'hospitalisation",
                    "coverage_type": "hospitalisation",
                    "amount": "100% BR",
                    "conditions": ["Hôpital conventionné"],
                    "source_section": "Article 1"
                }
            ],
            "exclusions": [
                {
                    "title": "Chirurgie esthétique",
                    "description": "Non prise en charge sauf reconstructive",
                    "conditions": []
                }
            ],
            "conditions_generales": [
                {
                    "type": "delai",
                    "description": "Délai de carence",
                    "value": "3 mois",
                    "applies_to": ["optique", "dentaire"]
                }
            ]
        })
