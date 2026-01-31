"""
Configuration centralisée de l'application
"""

import os
from dataclasses import dataclass, field
from typing import Optional
from dotenv import load_dotenv

# Charger les variables d'environnement
load_dotenv()


@dataclass
class Settings:
    """Configuration de l'application"""
    
    # Supabase
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_key: str = field(default_factory=lambda: os.getenv("SUPABASE_KEY", ""))
    supabase_service_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SERVICE_KEY", ""))
    
    # LLM - Gemini
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.0-flash"))
    
    # LLM - OpenAI (backup)
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o-mini"))
    
    # API
    api_host: str = field(default_factory=lambda: os.getenv("API_HOST", "0.0.0.0"))
    api_port: int = field(default_factory=lambda: int(os.getenv("API_PORT", "8000")))
    debug: bool = field(default_factory=lambda: os.getenv("DEBUG", "false").lower() == "true")
    
    # OCR
    tesseract_cmd: Optional[str] = field(default_factory=lambda: os.getenv("TESSERACT_CMD"))
    ocr_language: str = field(default_factory=lambda: os.getenv("OCR_LANGUAGE", "fra"))
    ocr_dpi: int = field(default_factory=lambda: int(os.getenv("OCR_DPI", "300")))
    
    # Pipeline
    auto_approve_confidence: float = field(
        default_factory=lambda: float(os.getenv("AUTO_APPROVE_CONFIDENCE", "0.85"))
    )
    skip_human_review: bool = field(
        default_factory=lambda: os.getenv("SKIP_HUMAN_REVIEW", "false").lower() == "true"
    )
    
    def validate(self) -> list[str]:
        """Valide la configuration et retourne les erreurs"""
        errors = []
        
        if not self.supabase_url:
            errors.append("SUPABASE_URL is required")
        if not self.supabase_key:
            errors.append("SUPABASE_KEY is required")
        if not self.gemini_api_key and not self.openai_api_key:
            errors.append("At least one LLM API key is required (GEMINI_API_KEY or OPENAI_API_KEY)")
        
        return errors


# Instance singleton
settings = Settings()
