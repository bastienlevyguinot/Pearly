"""
Service de vérification du statut du pipeline

Vérifie que le système est correctement configuré:
- Documents uploadés et traités
- Knowledge Graph construit
- Arbre de décision disponible
"""

from dataclasses import dataclass
from typing import Optional
from datetime import datetime

from src.infrastructure.database import db


@dataclass
class PipelineStatus:
    """État actuel du pipeline"""
    # Documents
    has_documents: bool = False
    documents_count: int = 0
    processed_documents_count: int = 0
    
    # Knowledge Graph
    has_knowledge_graph: bool = False
    kg_nodes_count: int = 0
    kg_edges_count: int = 0
    
    # Garanties
    has_guarantees: bool = False
    guarantees_count: int = 0
    
    # Gaps
    pending_gaps_count: int = 0
    
    # État global
    is_ready_for_queries: bool = False
    is_configured: bool = False
    
    # Messages
    missing_steps: list[str] = None
    warnings: list[str] = None
    
    # Timestamp
    checked_at: str = None
    
    def __post_init__(self):
        if self.missing_steps is None:
            self.missing_steps = []
        if self.warnings is None:
            self.warnings = []
        if self.checked_at is None:
            self.checked_at = datetime.utcnow().isoformat()


class PipelineStatusService:
    """Service pour vérifier l'état du pipeline"""
    
    def __init__(self):
        self._cache: Optional[PipelineStatus] = None
        self._cache_timestamp: Optional[datetime] = None
        self._cache_ttl_seconds = 30  # Cache pendant 30 secondes
    
    def get_status(self, force_refresh: bool = False) -> PipelineStatus:
        """
        Récupère le statut actuel du pipeline
        
        Args:
            force_refresh: Force le rafraîchissement du cache
            
        Returns:
            PipelineStatus avec l'état complet du système
        """
        # Vérifier le cache
        if not force_refresh and self._cache and self._cache_timestamp:
            age = (datetime.utcnow() - self._cache_timestamp).total_seconds()
            if age < self._cache_ttl_seconds:
                return self._cache
        
        status = PipelineStatus()
        
        try:
            # Vérifier les documents
            stats = db.get_statistics()
            
            status.documents_count = stats.get("documents", {}).get("total", 0)
            status.processed_documents_count = stats.get("documents", {}).get("by_status", {}).get("processed", 0)
            status.has_documents = status.processed_documents_count > 0
            
            # Vérifier le Knowledge Graph
            status.kg_nodes_count = stats.get("knowledge_graph", {}).get("total_nodes", 0)
            # Estimer les edges (on n'a pas ce champ dans les stats actuelles)
            status.kg_edges_count = 0  # TODO: Ajouter aux stats
            status.has_knowledge_graph = status.kg_nodes_count > 0
            
            # Vérifier les garanties
            status.guarantees_count = stats.get("guarantees", {}).get("total", 0)
            status.has_guarantees = status.guarantees_count > 0
            
            # Vérifier les gaps
            status.pending_gaps_count = stats.get("information_gaps", {}).get("by_status", {}).get("pending", 0)
            
        except Exception as e:
            # Fallback: vérifier les fichiers locaux
            status = self._check_local_files(status)
        
        # Déterminer l'état global
        status.missing_steps = []
        status.warnings = []
        
        if not status.has_documents:
            status.missing_steps.append("Aucun document traité. Uploadez des documents via POST /api/v1/documents")
        
        if not status.has_knowledge_graph:
            status.missing_steps.append("Knowledge Graph non construit. Les documents doivent être analysés.")
        
        if not status.has_guarantees:
            status.missing_steps.append("Aucune garantie extraite. Vérifiez que les documents contiennent des informations de garanties.")
        
        if status.pending_gaps_count > 5:
            status.warnings.append(f"{status.pending_gaps_count} manques d'information à compléter pour améliorer les réponses.")
        
        # Le système est prêt si on a au moins des documents traités et un KG
        status.is_ready_for_queries = status.has_documents and status.has_knowledge_graph
        status.is_configured = status.has_documents
        
        # Mettre en cache
        self._cache = status
        self._cache_timestamp = datetime.utcnow()
        
        return status
    
    def _check_local_files(self, status: PipelineStatus) -> PipelineStatus:
        """Vérifie les fichiers locaux en fallback"""
        import json
        from pathlib import Path
        
        base_path = Path(__file__).parent.parent.parent.parent
        
        # Vérifier knowledge_graph.json
        kg_paths = [
            base_path / "output_corpus_analysis" / "knowledge_graph.json",
            base_path / "data" / "knowledge_graph.json",
            base_path / "knowledge_graph.json",
        ]
        
        for kg_path in kg_paths:
            if kg_path.exists():
                try:
                    with open(kg_path) as f:
                        kg = json.load(f)
                    status.kg_nodes_count = len(kg.get("nodes", []))
                    status.kg_edges_count = len(kg.get("edges", []))
                    status.has_knowledge_graph = status.kg_nodes_count > 0
                    
                    # Compter les garanties dans le KG
                    guarantees = [n for n in kg.get("nodes", []) if n.get("type") == "guarantee"]
                    status.guarantees_count = len(guarantees)
                    status.has_guarantees = status.guarantees_count > 0
                    break
                except:
                    pass
        
        # Vérifier corpus_analysis_results.json pour les documents
        analysis_paths = [
            base_path / "output_corpus_analysis" / "corpus_analysis_results.json",
            base_path / "data" / "corpus_analysis_results.json",
        ]
        
        for analysis_path in analysis_paths:
            if analysis_path.exists():
                try:
                    with open(analysis_path) as f:
                        data = json.load(f)
                    if isinstance(data, list):
                        status.documents_count = len(data)
                        status.processed_documents_count = len(data)
                        status.has_documents = status.documents_count > 0
                    break
                except:
                    pass
        
        # Vérifier le dossier corpus
        corpus_path = base_path / "Corpus_Offres-Produits_AGRICA"
        if corpus_path.exists():
            pdf_files = list(corpus_path.rglob("*.pdf")) + list(corpus_path.rglob("*.txt"))
            if pdf_files and not status.has_documents:
                status.documents_count = len(pdf_files)
                # Pas encore traités si on arrive ici
                status.warnings.append(f"{len(pdf_files)} fichiers sources trouvés mais non traités.")
        
        return status
    
    def is_ready(self) -> bool:
        """Vérifie rapidement si le système est prêt"""
        return self.get_status().is_ready_for_queries
    
    def require_ready(self) -> None:
        """
        Lève une exception si le système n'est pas prêt
        
        Raises:
            PipelineNotReadyError
        """
        status = self.get_status()
        if not status.is_ready_for_queries:
            raise PipelineNotReadyError(status)
    
    def invalidate_cache(self) -> None:
        """Invalide le cache pour forcer un rafraîchissement"""
        self._cache = None
        self._cache_timestamp = None


class PipelineNotReadyError(Exception):
    """Exception levée quand le pipeline n'est pas prêt"""
    
    def __init__(self, status: PipelineStatus):
        self.status = status
        self.missing_steps = status.missing_steps
        message = "Le système n'est pas configuré. " + " ".join(status.missing_steps)
        super().__init__(message)


# Instance globale
pipeline_status = PipelineStatusService()
