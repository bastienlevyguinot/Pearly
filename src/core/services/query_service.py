"""
Service de requêtes pour l'API Assuré

Architecture:
- Anonymisation RGPD: fonctions regex déterministes (pas d'IA)
- Score de certitude: calcul mathématique (pas d'IA)
- Arbre de décision: matching de règles (pas d'IA)
- LLM: génération de réponse textuelle UNIQUEMENT

Flow:
1. Anonymisation (fonction)
2. Recherche KG
3. Matching arbre de décision
4. Génération réponse (LLM)
5. Calcul certitude (fonction)
6. Dé-anonymisation (fonction)
"""

import hashlib
import time
from typing import Optional
from datetime import datetime

from src.config import settings
from src.core.domain import (
    QueryRequest,
    QueryResponse,
    UserContext,
    Source,
    ClarificationRequest,
    CertitudeLevel,
)
from src.core.domain.user_context_referentiel import (
    UserContextReferentiel,
    create_user_context,
    CategorieProfessionnelle,
    TypeCouverture,
)
from src.core.security import anonymization_service
from src.core.services.certitude_calculator import (
    CertitudeCalculator,
    CertitudeFactors,
)
from src.infrastructure.database import db
from src.infrastructure.llm import gemini


class DecisionTree:
    """
    Arbre de décision pour le routage des questions.
    
    DÉTERMINISTE - Pas d'IA, uniquement du matching de règles.
    """
    
    # Définition de l'arbre de décision
    TREE = {
        "root": {
            "question": "Type de question",
            "branches": {
                "garanties": {
                    "keywords": ["garantie", "couvert", "prise en charge", "remboursé", "rembourse", "couverture"],
                    "next": "type_garantie"
                },
                "cotisations": {
                    "keywords": ["cotisation", "coût", "prix", "tarif", "combien", "paye", "payer", "montant"],
                    "next": "calcul_cotisation"
                },
                "sinistre": {
                    "keywords": ["sinistre", "accident", "arrêt", "maladie", "décès", "invalidité", "incapacité"],
                    "next": "gestion_sinistre"
                },
                "adhesion": {
                    "keywords": ["adhérer", "inscrire", "souscrire", "rejoindre", "bénéficier"],
                    "next": "process_adhesion"
                },
                "documents": {
                    "keywords": ["document", "attestation", "certificat", "justificatif", "bulletin"],
                    "next": "demande_document"
                }
            }
        },
        "type_garantie": {
            "question": "Type de garantie concernée",
            "branches": {
                "sante": {
                    "keywords": ["santé", "médical", "dentaire", "optique", "hospitalisation", "médecin"],
                    "rules": ["Vérifier le tableau des garanties santé", "Appliquer les taux de remboursement"]
                },
                "prevoyance": {
                    "keywords": ["prévoyance", "décès", "invalidité", "incapacité", "arrêt travail"],
                    "rules": ["Vérifier les conditions de prévoyance", "Calculer selon le salaire de référence"]
                },
                "retraite": {
                    "keywords": ["retraite", "pension", "cotisation retraite", "épargne"],
                    "rules": ["Vérifier les droits acquis", "Calculer selon l'ancienneté"]
                }
            }
        },
        "calcul_cotisation": {
            "question": "Calcul de cotisation",
            "branches": {
                "employeur": {
                    "keywords": ["employeur", "entreprise", "part patronale"],
                    "rules": ["Appliquer le barème employeur", "Vérifier la convention collective"]
                },
                "salarie": {
                    "keywords": ["salarié", "part salariale", "bulletin"],
                    "rules": ["Appliquer le barème salarié", "Vérifier la tranche de salaire"]
                }
            }
        },
        "gestion_sinistre": {
            "question": "Type de sinistre",
            "branches": {
                "arret_travail": {
                    "keywords": ["arrêt", "maladie", "accident travail"],
                    "rules": ["Vérifier le délai de carence", "Calculer les IJ selon le salaire"]
                },
                "deces": {
                    "keywords": ["décès", "capital décès", "rente"],
                    "rules": ["Vérifier les bénéficiaires désignés", "Calculer le capital selon le barème"]
                },
                "invalidite": {
                    "keywords": ["invalidité", "catégorie", "taux"],
                    "rules": ["Vérifier la catégorie SS", "Appliquer le barème invalidité"]
                }
            }
        },
        "process_adhesion": {
            "question": "Processus d'adhésion",
            "rules": ["Vérifier l'éligibilité", "Collecter les pièces justificatives", "Informer sur les délais"]
        },
        "demande_document": {
            "question": "Demande de document",
            "rules": ["Identifier le type de document", "Vérifier les droits d'accès", "Indiquer les délais"]
        }
    }
    
    @classmethod
    def match_path(cls, question: str, user_context: Optional[UserContextReferentiel] = None) -> dict:
        """
        Trouve le chemin dans l'arbre de décision.
        
        Retourne:
            dict avec:
            - path: liste des nœuds traversés
            - applicable_rules: règles à appliquer
            - matched_keywords: mots-clés détectés
            - coverage: couverture du matching (0.0 à 1.0)
        """
        question_lower = question.lower()
        path = ["root"]
        applicable_rules = []
        matched_keywords = []
        
        current_node = cls.TREE["root"]
        
        # Parcourir l'arbre
        while current_node and "branches" in current_node:
            best_match = None
            best_count = 0
            
            for branch_name, branch_config in current_node["branches"].items():
                keywords = branch_config.get("keywords", [])
                matches = [kw for kw in keywords if kw in question_lower]
                
                if len(matches) > best_count:
                    best_count = len(matches)
                    best_match = branch_name
                    matched_keywords.extend(matches)
            
            if best_match:
                path.append(best_match)
                branch_config = current_node["branches"][best_match]
                
                # Collecter les règles
                if "rules" in branch_config:
                    applicable_rules.extend(branch_config["rules"])
                
                # Passer au nœud suivant
                next_node = branch_config.get("next")
                if next_node and next_node in cls.TREE:
                    current_node = cls.TREE[next_node]
                    path.append(next_node)
                    if "rules" in current_node:
                        applicable_rules.extend(current_node["rules"])
                else:
                    break
            else:
                break
        
        # Calculer la couverture
        coverage = min(len(matched_keywords) / 3, 1.0) if matched_keywords else 0.0
        
        # Ajuster selon le contexte utilisateur
        if user_context:
            # Ajouter des règles contextuelles
            if user_context.type_couverture == TypeCouverture.SANTE:
                if "Vérifier le tableau des garanties santé" not in applicable_rules:
                    applicable_rules.append("Vérifier le tableau des garanties santé")
            elif user_context.type_couverture == TypeCouverture.PREVOYANCE:
                if "Vérifier les conditions de prévoyance" not in applicable_rules:
                    applicable_rules.append("Vérifier les conditions de prévoyance")
        
        return {
            "path": path,
            "applicable_rules": list(set(applicable_rules)),  # Dédupliquer
            "matched_keywords": list(set(matched_keywords)),
            "coverage": coverage
        }


class QueryService:
    """
    Service de traitement des requêtes assuré.
    
    Responsabilités:
    - Orchestration du flow de requête
    - PAS de calcul de score (délégué à CertitudeCalculator)
    - PAS d'anonymisation (délégué à anonymization_service)
    """
    
    def __init__(self):
        self.min_certitude = settings.min_certitude_score
        self.clarification_threshold = settings.ask_clarification_threshold
        self.certitude_calculator = CertitudeCalculator()
    
    def _search_kg(self, question: str, user_context: Optional[UserContextReferentiel] = None) -> dict:
        """
        Recherche dans le Knowledge Graph.
        
        Retourne:
            dict avec nodes, edges, guarantees, exclusions
        """
        nodes = []
        edges = []
        guarantees = []
        exclusions = []
        
        try:
            # Récupérer les documents depuis Supabase
            documents = db.get_documents(status="validated", limit=50)
            all_guarantees = db.get_guarantees()
            
            # Mots-clés de la question
            question_lower = question.lower()
            
            # Filtrer les garanties pertinentes
            for g in all_guarantees or []:
                g_name = (g.get("name") or "").lower()
                g_desc = (g.get("description") or "").lower()
                g_type = (g.get("coverage_type") or "").lower()
                
                # Matching basique
                if any(word in g_name or word in g_desc for word in question_lower.split() if len(word) > 3):
                    guarantees.append(g)
                    nodes.append({
                        "id": g.get("id"),
                        "type": "guarantee",
                        "name": g.get("name"),
                    })
                
                # Matching par contexte utilisateur
                if user_context and user_context.type_couverture:
                    if user_context.type_couverture.value.lower() in g_type:
                        if g not in guarantees:
                            guarantees.append(g)
            
            # Récupérer les exclusions pertinentes
            # (à implémenter avec la table exclusions)
            
            # Construire les edges entre documents et garanties
            for doc in documents or []:
                for g in guarantees:
                    if g.get("document_id") == doc.get("id"):
                        edges.append({
                            "from": doc.get("id"),
                            "to": g.get("id"),
                            "type": "contains"
                        })
            
        except Exception as e:
            pass  # Fallback silencieux
        
        return {
            "nodes": nodes,
            "edges": edges,
            "guarantees": guarantees,
            "exclusions": exclusions,
            "total_nodes": len(nodes),
            "total_edges": len(edges),
        }
    
    def _build_kg_context_for_llm(self, kg_result: dict) -> dict:
        """Formate le contexte KG pour le LLM"""
        return {
            "nodes": kg_result.get("nodes", [])[:20],
            "edges": kg_result.get("edges", [])[:20],
        }
    
    def _calculate_certitude_level(self, score: float) -> CertitudeLevel:
        """Détermine le niveau de certitude à partir du score"""
        if score >= 0.75:
            return CertitudeLevel.HIGH
        elif score >= 0.50:
            return CertitudeLevel.MEDIUM
        elif score >= 0.25:
            return CertitudeLevel.LOW
        return CertitudeLevel.UNKNOWN
    
    async def process_query(self, request: QueryRequest) -> QueryResponse:
        """
        Traite une requête assuré.
        
        Flow:
        1. Anonymisation RGPD (fonction déterministe)
        2. Création du contexte utilisateur standardisé
        3. Recherche Knowledge Graph
        4. Matching arbre de décision
        5. Appel LLM (génération texte uniquement)
        6. Calcul certitude MATHÉMATIQUE
        7. Dé-anonymisation (fonction déterministe)
        8. Construction de la réponse
        """
        start_time = time.time()
        
        # 1. Anonymisation RGPD (FONCTION, pas IA)
        anonymized_question = request.question
        user_context_ref: Optional[UserContextReferentiel] = None
        
        if settings.anonymize_data:
            pii_to_anonymize = {}
            if request.user_context:
                # Créer le référentiel standardisé
                user_context_ref = create_user_context(request.user_context.model_dump())
                pii_to_anonymize = user_context_ref.get_sensitive_fields()
            
            anon_result = anonymization_service.anonymize(
                request.question,
                request.session_id,
                pii_to_anonymize
            )
            anonymized_question = anon_result.anonymized_text
        else:
            if request.user_context:
                user_context_ref = create_user_context(request.user_context.model_dump())
        
        # 2. Recherche Knowledge Graph
        kg_result = self._search_kg(anonymized_question, user_context_ref)
        kg_context = self._build_kg_context_for_llm(kg_result)
        
        # 3. Matching arbre de décision (DÉTERMINISTE, pas IA)
        decision_tree_result = DecisionTree.match_path(anonymized_question, user_context_ref)
        
        # 4. Préparer le contexte utilisateur SAFE (sans PII)
        user_context_safe = {}
        if user_context_ref:
            user_context_safe = user_context_ref.to_safe_dict()
        
        # 5. Appel LLM (génération texte UNIQUEMENT)
        llm_response = gemini.answer_question(
            question=anonymized_question,
            kg_context=kg_context,
            decision_tree_context=decision_tree_result,
            user_context_safe=user_context_safe,
            relevant_guarantees=kg_result.get("guarantees", [])[:10],
            relevant_exclusions=kg_result.get("exclusions", [])[:10],
            conversation_history=request.conversation_history
        )
        
        # 6. Calcul de certitude MATHÉMATIQUE (pas IA!)
        factors = CertitudeFactors(
            sources_count=len(llm_response.get("sources_utilisees", [])),
            sources_with_excerpts=len([s for s in llm_response.get("sources_utilisees", []) if s.get("extrait")]),
            kg_nodes_found=kg_result.get("total_nodes", 0),
            kg_edges_found=kg_result.get("total_edges", 0),
            kg_total_available=50,  # Approximation
            missing_fields_count=len(llm_response.get("informations_manquantes", [])),
            total_expected_fields=10,  # Approximation
            user_context_coverage=user_context_ref.calculate_context_coverage() if user_context_ref else 0.0,
            decision_tree_path_length=len(decision_tree_result.get("path", [])),
            decision_tree_rules_matched=len(decision_tree_result.get("applicable_rules", [])),
            question_keywords_matched=len(decision_tree_result.get("matched_keywords", [])),
            question_total_keywords=max(len(anonymized_question.split()), 1),
            is_out_of_scope=llm_response.get("hors_sujet", False),
        )
        
        certitude_result = self.certitude_calculator.calculate(factors)
        certitude_score = certitude_result.score
        certitude_level = self._calculate_certitude_level(certitude_score)
        
        # 7. Dé-anonymisation (FONCTION, pas IA)
        answer_text = llm_response.get("reponse", "")
        if settings.anonymize_data:
            answer_text = anonymization_service.deanonymize(answer_text, request.session_id)
        
        # 8. Construire les sources
        sources = []
        for src in llm_response.get("sources_utilisees", []):
            sources.append(Source(
                document_id="",
                document_name=src.get("nom", ""),
                excerpt=src.get("extrait", ""),
                relevance_score=0.8 if src.get("extrait") else 0.5,  # Score basé sur présence d'extrait
            ))
        
        # 9. Déterminer si clarification nécessaire
        needs_clarification = certitude_score < self.clarification_threshold
        clarification_request = None
        
        if needs_clarification:
            suggestion = llm_response.get("suggestion_clarification")
            missing = llm_response.get("informations_manquantes", [])
            
            clarification_request = ClarificationRequest(
                question=suggestion or "Pouvez-vous préciser votre situation?",
                reason=f"Score de certitude: {certitude_score:.2f} (seuil: {self.clarification_threshold})",
                options=missing[:3] if missing else [],
            )
        
        # 10. Vérifier hors sujet
        has_issue = llm_response.get("hors_sujet", False)
        issue_description = "Question hors du périmètre AGRICA" if has_issue else None
        
        # 11. Temps de traitement
        processing_time = int((time.time() - start_time) * 1000)
        
        # 12. Logger la requête (données anonymisées)
        try:
            question_hash = hashlib.sha256(request.question.encode()).hexdigest()[:16]
            db.log_query(
                session_id=request.session_id,
                question_hash=question_hash,
                certitude_score=certitude_score,
                sources_count=len(sources),
                response_time_ms=processing_time,
                needed_clarification=needs_clarification,
            )
        except:
            pass  # Log non critique
        
        # 13. Nettoyer la session d'anonymisation
        if settings.anonymize_data:
            anonymization_service.clear_session(request.session_id)
        
        return QueryResponse(
            answer_text=answer_text,
            certitude_score=certitude_score,
            certitude_level=certitude_level,
            sources=sources,
            has_issue=has_issue,
            issue_description=issue_description,
            needs_clarification=needs_clarification,
            clarification_request=clarification_request,
            session_id=request.session_id,
            processing_time_ms=processing_time,
            model_used=llm_response.get("model", settings.llm_model),
            # Métadonnées supplémentaires
            certitude_breakdown={
                "score": certitude_result.score,
                "level": certitude_result.level.value,
                "factors": certitude_result.factors_breakdown,
                "formula": "weighted_sum(sources*0.25, kg*0.20, quality*0.15, user*0.15, tree*0.15, question*0.10)"
            },
            decision_tree_path=decision_tree_result.get("path", []),
        )


# Instance singleton
query_service = QueryService()
