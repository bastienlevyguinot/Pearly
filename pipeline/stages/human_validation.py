"""
Stage de validation humaine - Workflow de review et correction.

Ce module gère:
- La création de tâches de validation
- Le workflow de review
- La gestion des corrections
- L'approbation et rejet
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

from ..models import (
    PipelineDocument,
    ProcessingStage,
    DocumentState,
    ValidationStatus,
    ValidationTask,
    ValidationComment,
    MissingInformation,
)


@dataclass
class ValidationConfig:
    """Configuration pour la validation humaine"""
    storage_path: str = "./data/pending_reviews"
    auto_approve_threshold: float = 0.95  # Confiance min pour auto-approbation
    require_all_critical: bool = True      # Exiger résolution des manques critiques
    max_review_rounds: int = 3             # Nombre max de cycles de review
    notify_callback: Optional[Callable] = None  # Callback pour notifications


@dataclass
class ValidationSession:
    """Session de validation en cours"""
    session_id: str = ""
    document_id: str = ""
    reviewer: str = ""
    started_at: datetime = field(default_factory=datetime.now)
    items_reviewed: int = 0
    items_approved: int = 0
    items_rejected: int = 0
    corrections: list[dict] = field(default_factory=list)


class HumanValidationStage:
    """
    Stage de validation humaine pour review des extractions.
    
    Fonctionnalités:
    - Création de tâches de validation
    - Interface de review (CLI ou API)
    - Gestion des corrections
    - Workflow d'approbation
    """
    
    def __init__(self, config: Optional[ValidationConfig] = None):
        self.config = config or ValidationConfig()
        self._pending_tasks: dict[str, ValidationTask] = {}
        self._active_sessions: dict[str, ValidationSession] = {}
        Path(self.config.storage_path).mkdir(parents=True, exist_ok=True)
    
    def process(self, document: PipelineDocument) -> PipelineDocument:
        """
        Prépare un document pour validation humaine.
        
        Args:
            document: Le document à valider
            
        Returns:
            Le document avec tâches de validation créées
        """
        document.advance_stage(
            ProcessingStage.HUMAN_VALIDATION,
            "Préparation validation humaine"
        )
        document.state = DocumentState.REVIEW_REQUIRED
        
        # Créer les tâches de validation
        tasks = self._create_validation_tasks(document)
        
        # Sauvegarder les tâches
        for task in tasks:
            self._pending_tasks[task.task_id] = task
            self._save_task(task)
        
        document.validation_status = ValidationStatus.PENDING
        
        return document
    
    def _create_validation_tasks(self, document: PipelineDocument) -> list[ValidationTask]:
        """Crée les tâches de validation pour un document"""
        tasks = []
        
        if not document.extraction_result:
            return tasks
        
        extraction = document.extraction_result
        
        # Tâche 1: Review des extractions
        items_to_validate = [
            info.info_id for info in extraction.extracted_info
            if info.needs_validation
        ]
        
        if items_to_validate:
            task = ValidationTask(
                document_id=document.doc_id,
                task_type="extraction_review",
                items_to_validate=items_to_validate,
                priority=1,
            )
            tasks.append(task)
        
        # Tâche 2: Complétion des informations manquantes
        critical_missing = [
            m.info_id for m in extraction.missing_info
            if m.severity.value in ["critical", "high"]
        ]
        
        if critical_missing:
            task = ValidationTask(
                document_id=document.doc_id,
                task_type="missing_info",
                items_to_validate=critical_missing,
                priority=2,  # Plus prioritaire
            )
            tasks.append(task)
        
        return tasks
    
    def _save_task(self, task: ValidationTask) -> None:
        """Sauvegarde une tâche sur disque"""
        path = Path(self.config.storage_path) / f"task_{task.task_id}.json"
        
        data = {
            "task_id": task.task_id,
            "document_id": task.document_id,
            "task_type": task.task_type,
            "items_to_validate": task.items_to_validate,
            "status": task.status.value,
            "priority": task.priority,
            "created_at": task.created_at.isoformat(),
            "assigned_to": task.assigned_to,
        }
        
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def get_pending_tasks(self, document_id: Optional[str] = None) -> list[ValidationTask]:
        """Récupère les tâches en attente"""
        tasks = list(self._pending_tasks.values())
        
        if document_id:
            tasks = [t for t in tasks if t.document_id == document_id]
        
        # Trier par priorité (plus haut d'abord)
        tasks.sort(key=lambda t: t.priority, reverse=True)
        
        return tasks
    
    def start_review_session(
        self,
        task_id: str,
        reviewer: str,
        document: PipelineDocument,
    ) -> ValidationSession:
        """Démarre une session de review"""
        task = self._pending_tasks.get(task_id)
        if not task:
            raise ValueError(f"Tâche non trouvée: {task_id}")
        
        task.status = ValidationStatus.IN_REVIEW
        task.assigned_to = reviewer
        task.assigned_at = datetime.now()
        
        session = ValidationSession(
            session_id=f"session_{task_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            document_id=task.document_id,
            reviewer=reviewer,
        )
        
        self._active_sessions[session.session_id] = session
        
        return session
    
    def submit_review(
        self,
        session_id: str,
        document: PipelineDocument,
        approved_items: list[str],
        rejected_items: list[str],
        corrections: list[dict],
        comments: list[str],
    ) -> PipelineDocument:
        """
        Soumet une review.
        
        Args:
            session_id: ID de la session
            document: Le document reviewé
            approved_items: IDs des items approuvés
            rejected_items: IDs des items rejetés
            corrections: Corrections apportées
            comments: Commentaires généraux
        """
        session = self._active_sessions.get(session_id)
        if not session:
            raise ValueError(f"Session non trouvée: {session_id}")
        
        # Mettre à jour les extractions
        if document.extraction_result:
            for info in document.extraction_result.extracted_info:
                if info.info_id in approved_items:
                    info.validated = True
                    info.validated_by = session.reviewer
                elif info.info_id in rejected_items:
                    info.needs_validation = True
        
        # Appliquer les corrections
        for correction in corrections:
            self._apply_correction(document, correction, session.reviewer)
        
        # Ajouter les commentaires
        task_id = session_id.replace("session_", "").rsplit("_", 1)[0]
        task = self._pending_tasks.get(task_id)
        if task:
            for comment_text in comments:
                comment = ValidationComment(
                    author=session.reviewer,
                    content=comment_text,
                )
                task.comments.append(comment)
        
        # Mettre à jour la session
        session.items_reviewed = len(approved_items) + len(rejected_items)
        session.items_approved = len(approved_items)
        session.items_rejected = len(rejected_items)
        session.corrections = corrections
        
        # Déterminer le statut final
        if rejected_items:
            document.validation_status = ValidationStatus.NEEDS_CHANGES
        elif self._all_items_validated(document):
            document.validation_status = ValidationStatus.APPROVED
            self._complete_validation(document)
        
        return document
    
    def _apply_correction(
        self,
        document: PipelineDocument,
        correction: dict,
        reviewer: str,
    ) -> None:
        """Applique une correction à un document"""
        if not document.extraction_result:
            return
        
        target_id = correction.get("target_id")
        correction_type = correction.get("type")
        new_value = correction.get("new_value")
        
        if correction_type == "update_info":
            for info in document.extraction_result.extracted_info:
                if info.info_id == target_id:
                    info.corrections.append({
                        "old_value": info.content,
                        "new_value": new_value,
                        "corrected_by": reviewer,
                        "corrected_at": datetime.now().isoformat(),
                    })
                    info.content = new_value
                    break
        
        elif correction_type == "resolve_missing":
            for missing in document.extraction_result.missing_info:
                if missing.info_id == target_id:
                    missing.resolved = True
                    missing.resolved_value = new_value
                    missing.resolved_by = reviewer
                    missing.resolved_at = datetime.now()
                    break
    
    def _all_items_validated(self, document: PipelineDocument) -> bool:
        """Vérifie si tous les items sont validés"""
        if not document.extraction_result:
            return True
        
        # Vérifier les extractions
        for info in document.extraction_result.extracted_info:
            if info.needs_validation and not info.validated:
                return False
        
        # Vérifier les manques critiques
        if self.config.require_all_critical:
            for missing in document.extraction_result.missing_info:
                if missing.severity.value == "critical" and not missing.resolved:
                    return False
        
        return True
    
    def _complete_validation(self, document: PipelineDocument) -> None:
        """Complète la validation et passe à l'étape suivante"""
        document.state = DocumentState.VALIDATED
        document.advance_stage(
            ProcessingStage.TREE_GENERATION,
            "Validation humaine complétée"
        )
    
    def get_review_summary(self, document: PipelineDocument) -> dict:
        """Génère un résumé de review pour le document"""
        if not document.extraction_result:
            return {"error": "Pas de résultat d'extraction"}
        
        extraction = document.extraction_result
        
        summary = {
            "document_id": document.doc_id,
            "filename": document.filename,
            "product_name": extraction.product_name,
            "extraction_confidence": extraction.extraction_confidence,
            "items_to_review": {
                "total": len(extraction.extracted_info),
                "validated": len([i for i in extraction.extracted_info if i.validated]),
                "pending": len([i for i in extraction.extracted_info if i.needs_validation and not i.validated]),
            },
            "missing_info": {
                "total": len(extraction.missing_info),
                "critical": len([m for m in extraction.missing_info if m.severity.value == "critical"]),
                "resolved": len([m for m in extraction.missing_info if m.resolved]),
            },
            "guarantees": [],
            "missing_items": [],
        }
        
        # Lister les garanties pour review
        for info in extraction.extracted_info:
            if info.info_type.value == "guarantee":
                summary["guarantees"].append({
                    "id": info.info_id,
                    "title": info.title,
                    "content": info.content[:200] + "..." if len(info.content) > 200 else info.content,
                    "validated": info.validated,
                })
        
        # Lister les manques
        for missing in extraction.missing_info:
            if not missing.resolved:
                summary["missing_items"].append({
                    "id": missing.info_id,
                    "type": missing.info_type.value,
                    "description": missing.description,
                    "severity": missing.severity.value,
                    "question": missing.suggested_question,
                })
        
        return summary


class InteractiveReviewer:
    """Interface de review interactive en ligne de commande"""
    
    def __init__(self, validation_stage: HumanValidationStage):
        self.validation_stage = validation_stage
    
    def run_review(self, document: PipelineDocument, reviewer: str) -> PipelineDocument:
        """Exécute une review interactive"""
        print("\n" + "="*60)
        print("🔍 VALIDATION HUMAINE")
        print("="*60)
        
        summary = self.validation_stage.get_review_summary(document)
        
        print(f"\n📄 Document: {summary['filename']}")
        print(f"📦 Produit: {summary['product_name']}")
        print(f"📊 Confiance extraction: {summary['extraction_confidence']:.1%}")
        
        # Afficher les tâches
        tasks = self.validation_stage.get_pending_tasks(document.doc_id)
        print(f"\n📋 Tâches de validation: {len(tasks)}")
        
        approved = []
        rejected = []
        corrections = []
        comments = []
        
        for task in tasks:
            print(f"\n--- Tâche: {task.task_type} ---")
            
            # Démarrer la session
            session = self.validation_stage.start_review_session(
                task.task_id,
                reviewer,
                document,
            )
            
            if task.task_type == "extraction_review":
                a, r, c = self._review_extractions(document, task)
                approved.extend(a)
                rejected.extend(r)
                corrections.extend(c)
            
            elif task.task_type == "missing_info":
                corr = self._resolve_missing_info(document, task)
                corrections.extend(corr)
            
            # Soumettre la review
            document = self.validation_stage.submit_review(
                session.session_id,
                document,
                approved,
                rejected,
                corrections,
                comments,
            )
        
        print("\n✅ Validation terminée!")
        return document
    
    def _review_extractions(
        self,
        document: PipelineDocument,
        task: ValidationTask,
    ) -> tuple[list, list, list]:
        """Review des extractions"""
        approved = []
        rejected = []
        corrections = []
        
        if not document.extraction_result:
            return approved, rejected, corrections
        
        for info in document.extraction_result.extracted_info:
            if info.info_id not in task.items_to_validate:
                continue
            
            print(f"\n📌 {info.info_type.value.upper()}: {info.title}")
            print(f"   Contenu: {info.content[:150]}...")
            print(f"   Confiance: {info.confidence:.1%}")
            
            response = input("\n   [A]pprouver / [R]ejeter / [C]orriger ? ").strip().lower()
            
            if response == 'a':
                approved.append(info.info_id)
                print("   ✅ Approuvé")
            elif response == 'r':
                rejected.append(info.info_id)
                print("   ❌ Rejeté")
            elif response == 'c':
                new_value = input("   Nouvelle valeur: ").strip()
                corrections.append({
                    "target_id": info.info_id,
                    "type": "update_info",
                    "new_value": new_value,
                })
                approved.append(info.info_id)
                print("   🔄 Corrigé et approuvé")
            else:
                approved.append(info.info_id)  # Par défaut: approuver
        
        return approved, rejected, corrections
    
    def _resolve_missing_info(
        self,
        document: PipelineDocument,
        task: ValidationTask,
    ) -> list:
        """Résolution des informations manquantes"""
        corrections = []
        
        if not document.extraction_result:
            return corrections
        
        for missing in document.extraction_result.missing_info:
            if missing.info_id not in task.items_to_validate:
                continue
            
            print(f"\n⚠️  Information manquante ({missing.severity.value})")
            print(f"   Type: {missing.info_type.value}")
            print(f"   Description: {missing.description}")
            print(f"   Question suggérée: {missing.suggested_question}")
            
            value = input("\n   Valeur à ajouter (ou Entrée pour ignorer): ").strip()
            
            if value:
                corrections.append({
                    "target_id": missing.info_id,
                    "type": "resolve_missing",
                    "new_value": value,
                })
                print("   ✅ Résolu")
        
        return corrections
