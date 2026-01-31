"""
Service d'authentification et autorisation

Gère:
- Authentification JWT
- Vérification des rôles (RBAC)
- Gestion des sessions
- Permissions par organisation
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Tuple
from dataclasses import dataclass
import jwt
from passlib.context import CryptContext

from src.config import settings
from src.core.domain.rbac_models import (
    User,
    UserRole,
    Organization,
    ConversationSession,
    SessionStatus,
)


# =============================================================================
# CONFIGURATION
# =============================================================================

# Context pour le hashing des mots de passe
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Clé secrète pour JWT (à mettre dans settings en production)
JWT_SECRET = settings.jwt_secret if hasattr(settings, 'jwt_secret') else "your-secret-key-change-in-production"
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24


# =============================================================================
# DATA CLASSES
# =============================================================================

@dataclass
class TokenData:
    """Données extraites d'un token JWT"""
    user_id: str
    email: str
    organization_id: str
    role: UserRole
    exp: datetime


@dataclass
class AuthResult:
    """Résultat d'une authentification"""
    success: bool
    user: Optional[User] = None
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    error: Optional[str] = None
    expires_at: Optional[datetime] = None


# =============================================================================
# AUTH SERVICE
# =============================================================================

class AuthService:
    """Service d'authentification"""
    
    def __init__(self):
        self.pwd_context = pwd_context
        # Cache des utilisateurs (en production: Redis)
        self._user_cache: dict[str, User] = {}
        self._org_cache: dict[str, Organization] = {}
        self._session_cache: dict[str, ConversationSession] = {}
    
    # =========================================================================
    # PASSWORD HASHING
    # =========================================================================
    
    def hash_password(self, password: str) -> str:
        """Hash un mot de passe avec bcrypt"""
        return self.pwd_context.hash(password)
    
    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Vérifie un mot de passe"""
        return self.pwd_context.verify(plain_password, hashed_password)
    
    # =========================================================================
    # JWT TOKEN
    # =========================================================================
    
    def create_access_token(
        self,
        user: User,
        expires_delta: timedelta = None
    ) -> Tuple[str, datetime]:
        """
        Crée un token JWT d'accès.
        
        Returns:
            Tuple (token, expiration_datetime)
        """
        if expires_delta is None:
            expires_delta = timedelta(hours=JWT_EXPIRATION_HOURS)
        
        expire = datetime.utcnow() + expires_delta
        
        payload = {
            "sub": user.id,
            "email": user.email,
            "org_id": user.organization_id,
            "role": user.role.value,
            "exp": expire,
            "iat": datetime.utcnow(),
            "type": "access",
        }
        
        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        return token, expire
    
    def create_refresh_token(self, user: User) -> str:
        """Crée un refresh token"""
        expire = datetime.utcnow() + timedelta(days=30)
        
        payload = {
            "sub": user.id,
            "type": "refresh",
            "exp": expire,
            "jti": secrets.token_hex(16),  # Unique ID pour révocation
        }
        
        return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    
    def decode_token(self, token: str) -> Optional[TokenData]:
        """
        Décode et valide un token JWT.
        
        Returns:
            TokenData si valide, None sinon
        """
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            
            return TokenData(
                user_id=payload["sub"],
                email=payload.get("email", ""),
                organization_id=payload.get("org_id", ""),
                role=UserRole(payload.get("role", "assure")),
                exp=datetime.fromtimestamp(payload["exp"]),
            )
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None
    
    # =========================================================================
    # AUTHENTICATION
    # =========================================================================
    
    async def authenticate(
        self,
        email: str,
        password: str,
        db_client
    ) -> AuthResult:
        """
        Authentifie un utilisateur.
        
        Args:
            email: Email de l'utilisateur
            password: Mot de passe en clair
            db_client: Client base de données
            
        Returns:
            AuthResult avec tokens si succès
        """
        # Récupérer l'utilisateur
        user_data = await db_client.get_user_by_email(email)
        
        if not user_data:
            return AuthResult(
                success=False,
                error="Email ou mot de passe incorrect"
            )
        
        # Reconstruire l'objet User
        user = User(
            id=user_data["id"],
            email=user_data["email"],
            hashed_password=user_data["hashed_password"],
            first_name=user_data.get("first_name", ""),
            last_name=user_data.get("last_name", ""),
            organization_id=user_data["organization_id"],
            role=UserRole(user_data.get("role", "assure")),
            is_active=user_data.get("is_active", True),
            is_verified=user_data.get("is_verified", False),
        )
        
        # Vérifier le statut
        if not user.is_active:
            return AuthResult(
                success=False,
                error="Compte désactivé"
            )
        
        # Vérifier le mot de passe
        if not self.verify_password(password, user.hashed_password):
            return AuthResult(
                success=False,
                error="Email ou mot de passe incorrect"
            )
        
        # Créer les tokens
        access_token, expires_at = self.create_access_token(user)
        refresh_token = self.create_refresh_token(user)
        
        # Mettre à jour last_login
        await db_client.update_user_last_login(user.id)
        
        # Mettre en cache
        self._user_cache[user.id] = user
        
        return AuthResult(
            success=True,
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
        )
    
    async def register(
        self,
        email: str,
        password: str,
        first_name: str,
        last_name: str,
        organization_id: str,
        role: UserRole,
        db_client
    ) -> AuthResult:
        """
        Inscrit un nouvel utilisateur.
        """
        # Vérifier si l'email existe déjà
        existing = await db_client.get_user_by_email(email)
        if existing:
            return AuthResult(
                success=False,
                error="Un compte existe déjà avec cet email"
            )
        
        # Vérifier que l'organisation existe
        org = await db_client.get_organization(organization_id)
        if not org:
            return AuthResult(
                success=False,
                error="Organisation non trouvée"
            )
        
        # Créer l'utilisateur
        user = User(
            email=email,
            hashed_password=self.hash_password(password),
            first_name=first_name,
            last_name=last_name,
            display_name=f"{first_name} {last_name}",
            organization_id=organization_id,
            role=role,
            is_active=True,
            is_verified=False,  # Nécessite vérification email
        )
        
        # Sauvegarder
        await db_client.create_user(user.to_dict(include_sensitive=True))
        
        # Générer les tokens
        access_token, expires_at = self.create_access_token(user)
        refresh_token = self.create_refresh_token(user)
        
        return AuthResult(
            success=True,
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
        )
    
    # =========================================================================
    # AUTHORIZATION
    # =========================================================================
    
    def check_permission(
        self,
        user: User,
        permission: str,
        resource_org_id: str = None
    ) -> bool:
        """
        Vérifie si un utilisateur a une permission.
        
        Args:
            user: Utilisateur
            permission: Permission requise
            resource_org_id: ID de l'organisation de la ressource
            
        Returns:
            True si autorisé
        """
        # Super admin peut tout faire
        if user.role == UserRole.SUPER_ADMIN:
            return True
        
        # Vérifier que l'utilisateur appartient à la bonne organisation
        if resource_org_id and user.organization_id != resource_org_id:
            return False
        
        # Vérifier la permission
        return user.has_permission(permission)
    
    def require_role(self, user: User, required_roles: list[UserRole]) -> bool:
        """Vérifie que l'utilisateur a l'un des rôles requis"""
        return user.role in required_roles
    
    # =========================================================================
    # SESSION MANAGEMENT
    # =========================================================================
    
    async def create_conversation_session(
        self,
        user: User,
        db_client,
        topic: str = "",
        user_context: dict = None
    ) -> ConversationSession:
        """
        Crée une nouvelle session de conversation.
        """
        session = ConversationSession(
            user_id=user.id,
            organization_id=user.organization_id,
            topic=topic,
            user_context_snapshot=user_context or {},
            status=SessionStatus.ACTIVE,
        )
        
        # Sauvegarder en base
        await db_client.create_session(session.to_dict())
        
        # Mettre en cache
        self._session_cache[session.id] = session
        
        return session
    
    async def get_session(
        self,
        session_id: str,
        user: User,
        db_client
    ) -> Optional[ConversationSession]:
        """
        Récupère une session si l'utilisateur y a accès.
        """
        # Vérifier le cache
        if session_id in self._session_cache:
            session = self._session_cache[session_id]
        else:
            # Charger depuis la base
            session_data = await db_client.get_session(session_id)
            if not session_data:
                return None
            
            session = ConversationSession(
                id=session_data["id"],
                user_id=session_data["user_id"],
                organization_id=session_data["organization_id"],
                topic=session_data.get("topic", ""),
                status=SessionStatus(session_data.get("status", "active")),
            )
            self._session_cache[session_id] = session
        
        # Vérifier les permissions
        # - Propriétaire peut toujours voir
        # - Assureur/Admin peut voir les sessions de son org
        if session.user_id == user.id:
            return session
        
        if user.role in [UserRole.ASSUREUR, UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            if session.organization_id == user.organization_id or user.role == UserRole.SUPER_ADMIN:
                return session
        
        return None
    
    async def end_session(
        self,
        session_id: str,
        user: User,
        db_client,
        status: SessionStatus = SessionStatus.COMPLETED
    ) -> bool:
        """Termine une session"""
        session = await self.get_session(session_id, user, db_client)
        if not session:
            return False
        
        session.status = status
        session.ended_at = datetime.utcnow()
        
        await db_client.update_session(session_id, {
            "status": status.value,
            "ended_at": session.ended_at.isoformat(),
        })
        
        # Mettre à jour le cache
        self._session_cache[session_id] = session
        
        return True


# =============================================================================
# DEPENDENCY INJECTION HELPERS
# =============================================================================

def get_current_user(token: str, auth_service: AuthService) -> Optional[User]:
    """
    Extrait l'utilisateur courant depuis le token.
    À utiliser comme dépendance FastAPI.
    """
    token_data = auth_service.decode_token(token)
    if not token_data:
        return None
    
    # Récupérer depuis le cache ou la base
    if token_data.user_id in auth_service._user_cache:
        return auth_service._user_cache[token_data.user_id]
    
    return None


def require_roles(*roles: UserRole):
    """
    Décorateur pour exiger certains rôles.
    
    Usage:
        @require_roles(UserRole.ASSUREUR, UserRole.ADMIN)
        async def view_analytics(...):
            ...
    """
    def decorator(func):
        async def wrapper(*args, user: User = None, **kwargs):
            if not user:
                raise PermissionError("Authentification requise")
            if user.role not in roles and user.role != UserRole.SUPER_ADMIN:
                raise PermissionError(f"Rôle requis: {[r.value for r in roles]}")
            return await func(*args, user=user, **kwargs)
        return wrapper
    return decorator


# =============================================================================
# SINGLETON
# =============================================================================

auth_service = AuthService()
