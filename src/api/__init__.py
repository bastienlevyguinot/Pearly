"""
API Package - AGRICA Assistant v2

API unifiée pour le pipeline de traitement des documents:
- Upload et traitement OCR
- Extraction IA des garanties
- Validation humaine
- Knowledge Graph et Arbre de décision
"""

from .pipeline_api import app, start_server

__all__ = ["app", "start_server"]
