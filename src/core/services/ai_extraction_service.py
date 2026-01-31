"""
Service d'extraction IA - Analyse intelligente des documents

Utilise un LLM pour:
- Extraire les garanties structurées
- Détecter les exclusions
- Identifier les informations manquantes
- Générer des questions pour l'assureur
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any

from src.infrastructure.database.supabase_client import db
from src.config import settings


@dataclass
class AIExtractionConfig:
    """Configuration pour l'extraction IA"""
    provider: str = "gemini"
    model: str = "gemini-2.0-flash"
    temperature: float = 0.2
    max_tokens: int = 8192
    min_confidence: float = 0.6
    detect_missing: bool = True


@dataclass
class ExtractedGuarantee:
    """Garantie extraite"""
    code: Optional[str] = None
    name: str = ""
    description: str = ""
    category: str = ""
    sub_category: str = ""
    coverage_type: str = ""
    amount: str = ""
    rate: str = ""
    base_calculation: str = ""
    limit_amount: str = ""
    ceiling: str = ""
    waiting_period: str = ""
    conditions: List[str] = field(default_factory=list)
    source_section: str = ""
    source_page: Optional[int] = None
    confidence: float = 0.0
    needs_review: bool = False


@dataclass  
class ExtractedExclusion:
    """Exclusion extraite"""
    description: str = ""
    category: str = ""
    related_guarantee: str = ""
    source_section: str = ""
    confidence: float = 0.0


@dataclass
class InformationGap:
    """Information manquante détectée"""
    field_name: str
    field_type: str  # "montant", "taux", "condition", etc.
    description: str
    question_for_human: str
    suggested_value: Optional[str] = None
    context: str = ""
    severity: str = "medium"  # low, medium, high, critical
    related_guarantee: Optional[str] = None


@dataclass
class AIExtractionResult:
    """Résultat complet d'extraction IA"""
    success: bool
    document_info: Dict[str, Any]
    guarantees: List[ExtractedGuarantee]
    exclusions: List[ExtractedExclusion]
    information_gaps: List[InformationGap]
    overall_confidence: float
    model_used: str
    processing_time_ms: int
    error: Optional[str] = None
    raw_extraction: Optional[dict] = None


# Prompts pour l'extraction
EXTRACTION_PROMPT = """Tu es un expert en analyse de contrats d'assurance AGRICA.
Analyse le document suivant et extrais les informations de manière structurée.

DOCUMENT:
{text}

EXTRAIS les informations suivantes en JSON:

```json
{{
  "document_info": {{
    "product_name": "Nom du produit",
    "product_code": "Code produit si présent",
    "insurer": "Assureur",
    "convention_collective": "CCN si applicable",
    "effective_date": "Date d'effet",
    "document_type": "CG|NI|TG|Barème|autre"
  }},
  "guarantees": [
    {{
      "code": "Code garantie (ex: G001)",
      "name": "Nom de la garantie",
      "description": "Description détaillée",
      "category": "santé|prévoyance|retraite",
      "sub_category": "hospitalisation|optique|dentaire|décès|invalidité|etc",
      "coverage_type": "Type de couverture",
      "amount": "Montant ou formule (ex: 100% FR, 150€)",
      "rate": "Taux si applicable",
      "base_calculation": "Base de calcul (FR, PMSS, BR, etc.)",
      "limit_amount": "Plafond",
      "ceiling": "Plafond annuel si différent",
      "waiting_period": "Délai de carence",
      "conditions": ["Condition 1", "Condition 2"],
      "source_section": "Section du document",
      "confidence": 0.95
    }}
  ],
  "exclusions": [
    {{
      "description": "Description de l'exclusion",
      "category": "Catégorie",
      "related_guarantee": "Garantie concernée",
      "source_section": "Section",
      "confidence": 0.90
    }}
  ],
  "information_gaps": [
    {{
      "field_name": "Champ manquant",
      "field_type": "montant|taux|condition|délai|autre",
      "description": "Ce qui manque",
      "question_for_human": "Question à poser à l'assureur",
      "suggested_value": "Valeur suggérée si déductible",
      "context": "Contexte de l'information manquante",
      "severity": "low|medium|high|critical",
      "related_guarantee": "Garantie concernée"
    }}
  ]
}}
```

RÈGLES:
1. Sois exhaustif - extrais TOUTES les garanties mentionnées
2. Pour chaque garantie, extrais le montant EXACT comme indiqué dans le document
3. Identifie les informations manquantes ou ambiguës
4. La confidence doit refléter ta certitude (0.0-1.0)
5. Mets needs_review=true si l'extraction est incertaine
6. Réponds UNIQUEMENT avec le JSON, sans texte avant ou après
"""

MISSING_INFO_PROMPT = """Analyse ce document d'assurance et identifie les informations MANQUANTES ou INCOMPLÈTES.

DOCUMENT:
{text}

Pour un contrat complet, on s'attend à trouver:
- Garanties avec montants précis
- Conditions d'application
- Délais de carence
- Exclusions
- Plafonds
- Tarifs ou taux

Génère des questions claires pour l'assureur afin de compléter les informations manquantes.

Réponds en JSON:
```json
{{
  "gaps": [
    {{
      "field_name": "Nom du champ",
      "field_type": "type",
      "description": "Description du manque",
      "question_for_human": "Question pour l'assureur",
      "severity": "low|medium|high|critical",
      "context": "Où dans le document"
    }}
  ]
}}
```
"""


class AIExtractionService:
    """Service d'extraction IA"""
    
    def __init__(self, config: Optional[AIExtractionConfig] = None):
        self.config = config or AIExtractionConfig()
        self._llm_client = None
    
    def _get_llm_client(self):
        """Initialise le client LLM"""
        if self._llm_client is None:
            if self.config.provider == "gemini":
                import google.generativeai as genai
                genai.configure(api_key=settings.gemini_api_key)
                self._llm_client = genai.GenerativeModel(self.config.model)
            elif self.config.provider == "openai":
                from openai import OpenAI
                self._llm_client = OpenAI(api_key=settings.openai_api_key)
            else:
                raise ValueError(f"Unknown provider: {self.config.provider}")
        return self._llm_client
    
    async def extract_from_text(self, text: str) -> AIExtractionResult:
        """Extrait les informations d'un texte"""
        start_time = datetime.now()
        
        try:
            # Appel LLM pour extraction
            prompt = EXTRACTION_PROMPT.format(text=text[:50000])  # Limiter la taille
            
            client = self._get_llm_client()
            
            if self.config.provider == "gemini":
                response = client.generate_content(prompt)
                raw_response = response.text
            elif self.config.provider == "openai":
                response = client.chat.completions.create(
                    model=self.config.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=self.config.temperature,
                    max_tokens=self.config.max_tokens
                )
                raw_response = response.choices[0].message.content
            
            # Parser le JSON
            extraction = self._parse_json_response(raw_response)
            
            if not extraction:
                return AIExtractionResult(
                    success=False,
                    document_info={},
                    guarantees=[],
                    exclusions=[],
                    information_gaps=[],
                    overall_confidence=0,
                    model_used=self.config.model,
                    processing_time_ms=int((datetime.now() - start_time).total_seconds() * 1000),
                    error="Failed to parse LLM response"
                )
            
            # Convertir en objets
            guarantees = [
                ExtractedGuarantee(
                    code=g.get("code"),
                    name=g.get("name", ""),
                    description=g.get("description", ""),
                    category=g.get("category", ""),
                    sub_category=g.get("sub_category", ""),
                    coverage_type=g.get("coverage_type", ""),
                    amount=g.get("amount", ""),
                    rate=g.get("rate", ""),
                    base_calculation=g.get("base_calculation", ""),
                    limit_amount=g.get("limit_amount", ""),
                    ceiling=g.get("ceiling", ""),
                    waiting_period=g.get("waiting_period", ""),
                    conditions=g.get("conditions", []),
                    source_section=g.get("source_section", ""),
                    source_page=g.get("source_page"),
                    confidence=g.get("confidence", 0.8),
                    needs_review=g.get("confidence", 0.8) < self.config.min_confidence
                )
                for g in extraction.get("guarantees", [])
            ]
            
            exclusions = [
                ExtractedExclusion(
                    description=e.get("description", ""),
                    category=e.get("category", ""),
                    related_guarantee=e.get("related_guarantee", ""),
                    source_section=e.get("source_section", ""),
                    confidence=e.get("confidence", 0.8)
                )
                for e in extraction.get("exclusions", [])
            ]
            
            gaps = [
                InformationGap(
                    field_name=g.get("field_name", ""),
                    field_type=g.get("field_type", "autre"),
                    description=g.get("description", ""),
                    question_for_human=g.get("question_for_human", ""),
                    suggested_value=g.get("suggested_value"),
                    context=g.get("context", ""),
                    severity=g.get("severity", "medium"),
                    related_guarantee=g.get("related_guarantee")
                )
                for g in extraction.get("information_gaps", [])
            ]
            
            # Calculer la confidence globale
            if guarantees:
                overall_confidence = sum(g.confidence for g in guarantees) / len(guarantees)
            else:
                overall_confidence = 0.5
            
            return AIExtractionResult(
                success=True,
                document_info=extraction.get("document_info", {}),
                guarantees=guarantees,
                exclusions=exclusions,
                information_gaps=gaps,
                overall_confidence=overall_confidence,
                model_used=self.config.model,
                processing_time_ms=int((datetime.now() - start_time).total_seconds() * 1000),
                raw_extraction=extraction
            )
            
        except Exception as e:
            return AIExtractionResult(
                success=False,
                document_info={},
                guarantees=[],
                exclusions=[],
                information_gaps=[],
                overall_confidence=0,
                model_used=self.config.model,
                processing_time_ms=int((datetime.now() - start_time).total_seconds() * 1000),
                error=str(e)
            )
    
    def _parse_json_response(self, response: str) -> Optional[dict]:
        """Parse une réponse JSON du LLM"""
        # Essayer d'extraire le JSON du markdown
        json_match = re.search(r'```(?:json)?\s*([\s\S]*?)\s*```', response)
        if json_match:
            json_str = json_match.group(1)
        else:
            json_str = response
        
        # Nettoyer
        json_str = json_str.strip()
        
        try:
            return json.loads(json_str)
        except json.JSONDecodeError:
            # Essayer de réparer le JSON
            try:
                # Supprimer les commentaires
                json_str = re.sub(r'//.*?\n', '\n', json_str)
                json_str = re.sub(r'/\*.*?\*/', '', json_str, flags=re.DOTALL)
                return json.loads(json_str)
            except:
                return None
    
    async def process_document(self, document_id: str) -> dict:
        """
        Traite un document complet:
        1. Récupère le document depuis Supabase
        2. Extrait les informations via IA
        3. Crée les garanties, exclusions et gaps
        4. Met à jour le document
        """
        # Récupérer le document
        doc = db.get_document(document_id)
        if not doc:
            return {"success": False, "error": "Document not found"}
        
        if not doc.get("extracted_text"):
            return {"success": False, "error": "No extracted text - run OCR first"}
        
        # Mettre à jour le statut
        db.update_document_pipeline_status(document_id, "ai_processing")
        
        try:
            # Extraire via IA
            result = await self.extract_from_text(doc["extracted_text"])
            
            if not result.success:
                db.update_document_pipeline_status(document_id, "error", result.error)
                return {"success": False, "error": result.error}
            
            organization_id = doc.get("organization_id")
            
            # Créer les garanties
            guarantees_data = []
            for g in result.guarantees:
                guarantees_data.append({
                    "document_id": document_id,
                    "organization_id": organization_id,
                    "code": g.code,
                    "name": g.name,
                    "description": g.description,
                    "category": g.category,
                    "sub_category": g.sub_category,
                    "coverage_type": g.coverage_type,
                    "amount": g.amount,
                    "rate": g.rate,
                    "base_calculation": g.base_calculation,
                    "limit_amount": g.limit_amount,
                    "ceiling": g.ceiling,
                    "waiting_period": g.waiting_period,
                    "other_conditions": g.conditions,
                    "source_section": g.source_section,
                    "source_page": g.source_page,
                    "extraction_confidence": g.confidence,
                    "needs_review": g.needs_review
                })
            
            created_guarantees = db.create_guarantees_batch(guarantees_data)
            
            # Créer les exclusions
            exclusions_data = []
            for e in result.exclusions:
                exclusions_data.append({
                    "document_id": document_id,
                    "organization_id": organization_id,
                    "description": e.description,
                    "category": e.category,
                    "extraction_confidence": e.confidence
                })
            
            db.create_exclusions_batch(exclusions_data)
            
            # Créer les gaps
            gaps_data = []
            for gap in result.information_gaps:
                gaps_data.append({
                    "document_id": document_id,
                    "organization_id": organization_id,
                    "field_name": gap.field_name,
                    "field_type": gap.field_type,
                    "description": gap.description,
                    "question_for_human": gap.question_for_human,
                    "suggested_value": gap.suggested_value,
                    "context": gap.context,
                    "severity": gap.severity
                })
            
            db.create_gaps_batch(gaps_data)
            
            # Mettre à jour le document
            needs_review = any(g.needs_review for g in result.guarantees) or len(result.information_gaps) > 0
            
            db.update_document_ai_extraction(
                doc_id=document_id,
                extraction=result.raw_extraction,
                confidence=result.overall_confidence,
                model=result.model_used
            )
            
            # Déterminer le prochain statut
            if needs_review:
                db.update_document_pipeline_status(document_id, "human_review")
            else:
                db.update_document_pipeline_status(document_id, "ai_completed")
            
            return {
                "success": True,
                "document_id": document_id,
                "guarantees_created": len(created_guarantees),
                "exclusions_created": len(exclusions_data),
                "gaps_detected": len(gaps_data),
                "needs_human_review": needs_review,
                "overall_confidence": result.overall_confidence
            }
            
        except Exception as e:
            db.update_document_pipeline_status(document_id, "error", str(e))
            return {"success": False, "error": str(e)}


# Instance singleton
ai_extraction_service = AIExtractionService()
