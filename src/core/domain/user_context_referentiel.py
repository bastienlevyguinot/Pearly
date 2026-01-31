"""
Référentiel du Contexte Utilisateur (UserContext)

Définit la structure standardisée des données utilisateur
pour le conseiller virtuel AGRICA.

Ce référentiel garantit:
- Cohérence des données
- Validation des champs
- Documentation complète
- Anonymisation correcte
"""

from dataclasses import dataclass, field
from typing import Optional, Literal
from enum import Enum
from datetime import date


# =============================================================================
# ÉNUMÉRATIONS
# =============================================================================

class CategorieProfessionnelle(str, Enum):
    """Catégorie professionnelle du salarié"""
    CADRE = "cadre"
    NON_CADRE = "non_cadre"
    AGENT_DE_MAITRISE = "agent_de_maitrise"
    EMPLOYE = "employe"
    OUVRIER = "ouvrier"
    APPRENTI = "apprenti"
    VRP = "vrp"
    DIRIGEANT = "dirigeant"
    AUTRE = "autre"


class SituationFamiliale(str, Enum):
    """Situation familiale"""
    CELIBATAIRE = "celibataire"
    MARIE = "marie"
    PACSE = "pacse"
    DIVORCE = "divorce"
    VEUF = "veuf"
    CONCUBIN = "concubin"
    SEPARE = "separe"


class RegimeSocial(str, Enum):
    """Régime de sécurité sociale"""
    GENERAL = "regime_general"
    ALSACE_MOSELLE = "alsace_moselle"
    AGRICOLE = "agricole"  # MSA
    INDEPENDANT = "independant"
    FONCTIONNAIRE = "fonctionnaire"


class TypeCouverture(str, Enum):
    """Type de couverture recherchée"""
    SANTE = "sante"
    PREVOYANCE = "prevoyance"
    RETRAITE = "retraite"
    DEPENDANCE = "dependance"
    TOUT = "tout"


class StatutBeneficiaire(str, Enum):
    """Statut par rapport à la couverture"""
    ACTIF = "actif"
    RETRAITE = "retraite"
    AYANT_DROIT = "ayant_droit"
    PORTABILITE = "portabilite"
    MAINTIEN_LOI_EVIN = "maintien_loi_evin"


# =============================================================================
# RÉFÉRENTIEL COMPLET
# =============================================================================

@dataclass
class UserContextReferentiel:
    """
    Référentiel complet du contexte utilisateur.
    
    Structure standardisée pour les données de l'assuré.
    Tous les champs sensibles (PII) sont marqués et seront anonymisés.
    
    CHAMPS SENSIBLES (anonymisés automatiquement):
    - nom, prenom
    - email, telephone
    - adresse, code_postal, ville
    - date_naissance
    - numero_securite_sociale
    
    CHAMPS NON-SENSIBLES (transmis au LLM):
    - age (calculé, pas la date)
    - categorie_pro, situation_familiale
    - convention_collective, produit
    - etc.
    """
    
    # =========================================================================
    # IDENTIFICATION (SENSIBLE - ANONYMISÉ)
    # =========================================================================
    nom: Optional[str] = None  # [PII] Nom de famille
    prenom: Optional[str] = None  # [PII] Prénom
    email: Optional[str] = None  # [PII] Adresse email
    telephone: Optional[str] = None  # [PII] Numéro de téléphone
    
    # =========================================================================
    # ADRESSE (SENSIBLE - ANONYMISÉ)
    # =========================================================================
    adresse: Optional[str] = None  # [PII] Numéro et rue
    code_postal: Optional[str] = None  # [PII] Code postal
    ville: Optional[str] = None  # [PII] Ville
    
    # =========================================================================
    # IDENTIFIANTS (SENSIBLE - ANONYMISÉ)
    # =========================================================================
    numero_securite_sociale: Optional[str] = None  # [PII] Numéro SS (13 ou 15 chiffres)
    date_naissance: Optional[date] = None  # [PII] Date de naissance
    
    # =========================================================================
    # CARACTÉRISTIQUES PERSONNELLES (NON-SENSIBLE)
    # =========================================================================
    age: Optional[int] = None  # Âge en années (calculé ou fourni)
    genre: Optional[Literal["M", "F", "autre"]] = None  # Genre (M/F/autre)
    
    # =========================================================================
    # SITUATION FAMILIALE (NON-SENSIBLE)
    # =========================================================================
    situation_familiale: Optional[SituationFamiliale] = None
    nb_enfants: Optional[int] = None  # Nombre d'enfants à charge
    nb_ayants_droit: Optional[int] = None  # Nombre total d'ayants droit
    conjoint_couvert: Optional[bool] = None  # Conjoint couvert par le contrat
    
    # =========================================================================
    # SITUATION PROFESSIONNELLE (NON-SENSIBLE)
    # =========================================================================
    categorie_pro: Optional[CategorieProfessionnelle] = None
    anciennete_annees: Optional[int] = None  # Années d'ancienneté
    temps_travail: Optional[Literal["temps_plein", "temps_partiel"]] = None
    date_embauche: Optional[date] = None  # [PII partiel] - année gardée
    
    # =========================================================================
    # CONVENTION COLLECTIVE ET PRODUIT (NON-SENSIBLE)
    # =========================================================================
    convention_collective: Optional[str] = None  # Ex: "CCN52", "CCN agricole"
    code_convention: Optional[str] = None  # Code IDCC
    produit: Optional[str] = None  # Nom du produit souscrit
    code_produit: Optional[str] = None  # Code produit interne
    option: Optional[str] = None  # Option choisie (base, confort, premium...)
    
    # =========================================================================
    # RÉGIME ET COUVERTURE (NON-SENSIBLE)
    # =========================================================================
    regime_social: Optional[RegimeSocial] = None
    statut_beneficiaire: Optional[StatutBeneficiaire] = None
    type_couverture: Optional[TypeCouverture] = None
    date_adhesion: Optional[date] = None  # Date d'adhésion au contrat
    
    # =========================================================================
    # ENTREPRISE (NON-SENSIBLE ou PARTIELLEMENT)
    # =========================================================================
    secteur_activite: Optional[str] = None  # Ex: "Agriculture", "Agroalimentaire"
    taille_entreprise: Optional[Literal["tpe", "pme", "eti", "ge"]] = None
    departement_travail: Optional[str] = None  # Département (2 chiffres)
    
    # =========================================================================
    # HISTORIQUE (NON-SENSIBLE)
    # =========================================================================
    has_previous_coverage: Optional[bool] = None  # Couverture précédente
    previous_insurer: Optional[str] = None  # Assureur précédent
    sinistres_recents: Optional[int] = None  # Nombre de sinistres (2 dernières années)
    
    # =========================================================================
    # MÉTA
    # =========================================================================
    session_id: Optional[str] = None  # ID de session pour l'anonymisation
    
    def get_sensitive_fields(self) -> dict[str, str]:
        """
        Retourne les champs sensibles avec leur type PII.
        Utilisé par le service d'anonymisation.
        """
        sensitive = {}
        
        if self.nom:
            sensitive[self.nom] = "NOM"
        if self.prenom:
            sensitive[self.prenom] = "PRENOM"
        if self.email:
            sensitive[self.email] = "EMAIL"
        if self.telephone:
            sensitive[self.telephone] = "TEL"
        if self.adresse:
            sensitive[self.adresse] = "ADDR"
        if self.code_postal:
            sensitive[self.code_postal] = "CP"
        if self.ville:
            sensitive[self.ville] = "VILLE"
        if self.numero_securite_sociale:
            sensitive[self.numero_securite_sociale] = "NSS"
        if self.date_naissance:
            sensitive[str(self.date_naissance)] = "DATE_NAISS"
        
        return sensitive
    
    def to_safe_dict(self) -> dict:
        """
        Retourne un dictionnaire avec uniquement les champs NON-SENSIBLES.
        Safe à envoyer au LLM.
        """
        return {
            # Caractéristiques personnelles (anonymisées)
            "age": self.age,
            "genre": self.genre,
            
            # Situation familiale
            "situation_familiale": self.situation_familiale.value if self.situation_familiale else None,
            "nb_enfants": self.nb_enfants,
            "nb_ayants_droit": self.nb_ayants_droit,
            "conjoint_couvert": self.conjoint_couvert,
            
            # Situation professionnelle
            "categorie_pro": self.categorie_pro.value if self.categorie_pro else None,
            "anciennete_annees": self.anciennete_annees,
            "temps_travail": self.temps_travail,
            
            # Convention et produit
            "convention_collective": self.convention_collective,
            "code_convention": self.code_convention,
            "produit": self.produit,
            "code_produit": self.code_produit,
            "option": self.option,
            
            # Régime et couverture
            "regime_social": self.regime_social.value if self.regime_social else None,
            "statut_beneficiaire": self.statut_beneficiaire.value if self.statut_beneficiaire else None,
            "type_couverture": self.type_couverture.value if self.type_couverture else None,
            
            # Entreprise
            "secteur_activite": self.secteur_activite,
            "taille_entreprise": self.taille_entreprise,
            "departement_travail": self.departement_travail,
            
            # Historique
            "has_previous_coverage": self.has_previous_coverage,
            "sinistres_recents": self.sinistres_recents,
        }
    
    def calculate_context_coverage(self, required_fields: list[str] = None) -> float:
        """
        Calcule le pourcentage de couverture du contexte.
        Utilisé pour le calcul du score de certitude.
        
        Args:
            required_fields: Liste des champs requis pour la question.
                           Si None, utilise tous les champs non-sensibles.
            
        Returns:
            Float entre 0 et 1 (1 = tous les champs requis sont présents)
        """
        safe_dict = self.to_safe_dict()
        
        if required_fields is None:
            # Par défaut, calcule le % de champs non-vides
            non_null_count = sum(1 for v in safe_dict.values() if v is not None)
            return non_null_count / len(safe_dict) if safe_dict else 0.0
        
        if not required_fields:
            return 1.0
        
        filled_count = sum(1 for f in required_fields if safe_dict.get(f) is not None)
        
        return filled_count / len(required_fields)


# =============================================================================
# CHAMPS REQUIS PAR TYPE DE QUESTION
# =============================================================================

REQUIRED_FIELDS_BY_COVERAGE = {
    TypeCouverture.SANTE: [
        "regime_social",
        "convention_collective",
        "situation_familiale",
        "nb_ayants_droit",
    ],
    TypeCouverture.PREVOYANCE: [
        "categorie_pro",
        "convention_collective",
        "anciennete_annees",
        "situation_familiale",
    ],
    TypeCouverture.RETRAITE: [
        "categorie_pro",
        "age",
        "anciennete_annees",
    ],
}


# =============================================================================
# FACTORY
# =============================================================================

def create_user_context(data: dict) -> UserContextReferentiel:
    """
    Crée un UserContextReferentiel à partir d'un dictionnaire.
    Valide et convertit les types automatiquement.
    """
    # Convertir les enums
    if "categorie_pro" in data and isinstance(data["categorie_pro"], str):
        try:
            data["categorie_pro"] = CategorieProfessionnelle(data["categorie_pro"])
        except ValueError:
            data["categorie_pro"] = CategorieProfessionnelle.AUTRE
    
    if "situation_familiale" in data and isinstance(data["situation_familiale"], str):
        try:
            data["situation_familiale"] = SituationFamiliale(data["situation_familiale"])
        except ValueError:
            data["situation_familiale"] = None
    
    if "regime_social" in data and isinstance(data["regime_social"], str):
        try:
            data["regime_social"] = RegimeSocial(data["regime_social"])
        except ValueError:
            data["regime_social"] = None
    
    if "statut_beneficiaire" in data and isinstance(data["statut_beneficiaire"], str):
        try:
            data["statut_beneficiaire"] = StatutBeneficiaire(data["statut_beneficiaire"])
        except ValueError:
            data["statut_beneficiaire"] = StatutBeneficiaire.ACTIF
    
    if "type_couverture" in data and isinstance(data["type_couverture"], str):
        try:
            data["type_couverture"] = TypeCouverture(data["type_couverture"])
        except ValueError:
            data["type_couverture"] = TypeCouverture.TOUT
    
    # Filtrer les champs valides
    valid_fields = {f.name for f in UserContextReferentiel.__dataclass_fields__.values()}
    filtered_data = {k: v for k, v in data.items() if k in valid_fields}
    
    return UserContextReferentiel(**filtered_data)


# =============================================================================
# CONSTANTES DE DOCUMENTATION
# =============================================================================

SENSITIVE_FIELDS: list[str] = [
    "nom",
    "prenom",
    "email",
    "telephone",
    "adresse",
    "code_postal",
    "ville",
    "numero_securite_sociale",
    "date_naissance",
]
"""
Liste des champs sensibles (PII) qui seront anonymisés avant envoi au LLM.
Ces champs ne doivent JAMAIS être transmis en clair à l'IA.
"""

NON_SENSITIVE_FIELDS: list[str] = [
    "age",
    "genre",
    "situation_familiale",
    "nb_enfants",
    "nb_ayants_droit",
    "conjoint_couvert",
    "categorie_pro",
    "anciennete_annees",
    "temps_travail",
    "convention_collective",
    "code_convention",
    "produit",
    "code_produit",
    "option",
    "regime_social",
    "statut_beneficiaire",
    "type_couverture",
    "secteur_activite",
    "taille_entreprise",
    "departement_travail",
    "has_previous_coverage",
    "sinistres_recents",
]
"""
Liste des champs non-sensibles pouvant être transmis au LLM.
Ces champs ne permettent pas l'identification directe de l'utilisateur.
"""
