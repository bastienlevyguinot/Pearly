# Core modules for Insurance Contract Intelligence System
"""
Architecture du système:

1. INGESTION PIPELINE
   - OCR / Extraction texte (PDF → texte brut)
   - Extraction LLM (texte → clauses structurées)
   - Validation humaine
   - Knowledge Graph construction

2. QUERY PIPELINE
   - Question utilisateur
   - Mapping sémantique
   - Rule Engine
   - Explication LLM

3. AMÉLIORATION CONTINUE
   - Feedback collection
   - Analytics
   - Model tuning
"""

from .models import *
from .knowledge_graph import ContractKnowledgeGraph
from .rule_engine import InsuranceRuleEngine
