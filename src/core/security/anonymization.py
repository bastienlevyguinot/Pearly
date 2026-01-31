"""
Service d'anonymisation RGPD

Anonymise les données personnelles (PII) avant envoi au LLM:
- Noms, prénoms
- Emails
- Numéros de téléphone
- Numéros de sécurité sociale
- Adresses
- Dates de naissance
"""

import re
import hashlib
import json
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime


@dataclass
class AnonymizationResult:
    """Résultat de l'anonymisation"""
    anonymized_text: str
    mapping: dict[str, str]  # token_anonyme -> valeur_originale
    pii_count: int
    pii_types: list[str]


@dataclass
class PIIPattern:
    """Pattern de détection de PII"""
    name: str
    pattern: str
    replacement_prefix: str


class AnonymizationService:
    """Service d'anonymisation des données personnelles"""
    
    # Patterns de détection des PII
    PII_PATTERNS = [
        PIIPattern(
            name="email",
            pattern=r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
            replacement_prefix="EMAIL"
        ),
        PIIPattern(
            name="phone",
            pattern=r"\b(?:0|\+33[\s.]?)[1-9](?:[\s.-]?\d{2}){4}\b",
            replacement_prefix="TEL"
        ),
        PIIPattern(
            name="social_security",
            pattern=r"\b[12]\s?\d{2}\s?\d{2}\s?\d{2}\s?\d{3}\s?\d{3}\s?\d{2}\b",
            replacement_prefix="NSS"
        ),
        PIIPattern(
            name="iban",
            pattern=r"\b[A-Z]{2}\d{2}[\s]?(?:\d{4}[\s]?){4,7}\d{1,4}\b",
            replacement_prefix="IBAN"
        ),
        PIIPattern(
            name="postal_code_city",
            pattern=r"\b\d{5}\s+[A-Za-zÀ-ÿ\s-]{2,30}\b",
            replacement_prefix="ADDR"
        ),
        PIIPattern(
            name="date_birth",
            pattern=r"\b(?:0[1-9]|[12]\d|3[01])[-/.](?:0[1-9]|1[0-2])[-/.](?:19|20)\d{2}\b",
            replacement_prefix="DATE"
        ),
        PIIPattern(
            name="french_name",
            pattern=r"\b(?:M\.|Mme|Mlle|Monsieur|Madame)\s+[A-ZÀ-Ÿ][a-zà-ÿ]+(?:\s+[A-ZÀ-Ÿ][a-zà-ÿ]+)*\b",
            replacement_prefix="NOM"
        ),
    ]
    
    def __init__(self):
        self._session_mappings: dict[str, dict[str, str]] = {}
    
    def _generate_token(self, prefix: str, value: str, session_id: str) -> str:
        """Génère un token anonyme unique et reproductible par session"""
        hash_input = f"{session_id}:{prefix}:{value}"
        hash_value = hashlib.sha256(hash_input.encode()).hexdigest()[:8]
        return f"[{prefix}_{hash_value}]"
    
    def anonymize(
        self,
        text: str,
        session_id: str,
        additional_pii: Optional[dict[str, str]] = None
    ) -> AnonymizationResult:
        """
        Anonymise le texte en remplaçant les PII par des tokens
        
        Args:
            text: Texte à anonymiser
            session_id: ID de session pour mapping cohérent
            additional_pii: PII supplémentaires à anonymiser {valeur: type}
        
        Returns:
            AnonymizationResult avec texte anonymisé et mapping
        """
        if session_id not in self._session_mappings:
            self._session_mappings[session_id] = {}
        
        mapping = self._session_mappings[session_id]
        anonymized_text = text
        pii_types = []
        pii_count = 0
        
        # 1. Anonymiser les PII explicites fournis (ex: données utilisateur)
        if additional_pii:
            for value, pii_type in additional_pii.items():
                if value and len(value) > 2:
                    token = self._generate_token(pii_type.upper(), value, session_id)
                    if token not in mapping:
                        mapping[token] = value
                    anonymized_text = anonymized_text.replace(value, token)
                    pii_count += 1
                    if pii_type not in pii_types:
                        pii_types.append(pii_type)
        
        # 2. Détecter et anonymiser les PII par pattern
        for pii_pattern in self.PII_PATTERNS:
            matches = re.findall(pii_pattern.pattern, anonymized_text, re.IGNORECASE)
            for match in matches:
                token = self._generate_token(pii_pattern.replacement_prefix, match, session_id)
                if token not in mapping:
                    mapping[token] = match
                anonymized_text = anonymized_text.replace(match, token)
                pii_count += 1
                if pii_pattern.name not in pii_types:
                    pii_types.append(pii_pattern.name)
        
        return AnonymizationResult(
            anonymized_text=anonymized_text,
            mapping=mapping,
            pii_count=pii_count,
            pii_types=pii_types
        )
    
    def deanonymize(self, text: str, session_id: str) -> str:
        """
        Restaure les données originales à partir des tokens
        
        Args:
            text: Texte avec tokens anonymes
            session_id: ID de session pour récupérer le mapping
        
        Returns:
            Texte avec données originales restaurées
        """
        if session_id not in self._session_mappings:
            return text
        
        mapping = self._session_mappings[session_id]
        deanonymized_text = text
        
        for token, original_value in mapping.items():
            deanonymized_text = deanonymized_text.replace(token, original_value)
        
        return deanonymized_text
    
    def clear_session(self, session_id: str):
        """Supprime le mapping d'une session (après traitement)"""
        if session_id in self._session_mappings:
            del self._session_mappings[session_id]
    
    def anonymize_user_data(
        self,
        user_data: dict,
        session_id: str
    ) -> tuple[dict, dict[str, str]]:
        """
        Anonymise un dictionnaire de données utilisateur
        
        Args:
            user_data: Données utilisateur (nom, email, etc.)
            session_id: ID de session
        
        Returns:
            Tuple (données anonymisées, mapping)
        """
        # Champs à anonymiser
        sensitive_fields = {
            "nom": "NOM",
            "prenom": "PRENOM", 
            "name": "NOM",
            "first_name": "PRENOM",
            "last_name": "NOM",
            "email": "EMAIL",
            "telephone": "TEL",
            "phone": "TEL",
            "adresse": "ADDR",
            "address": "ADDR",
            "date_naissance": "DATE",
            "birth_date": "DATE",
            "numero_ss": "NSS",
            "social_security": "NSS",
            "iban": "IBAN",
            "compte_bancaire": "IBAN",
        }
        
        if session_id not in self._session_mappings:
            self._session_mappings[session_id] = {}
        
        mapping = self._session_mappings[session_id]
        anonymized_data = {}
        
        for key, value in user_data.items():
            key_lower = key.lower()
            
            if key_lower in sensitive_fields and value:
                pii_type = sensitive_fields[key_lower]
                token = self._generate_token(pii_type, str(value), session_id)
                mapping[token] = str(value)
                anonymized_data[key] = token
            else:
                anonymized_data[key] = value
        
        return anonymized_data, mapping


# Instance singleton
anonymization_service = AnonymizationService()
