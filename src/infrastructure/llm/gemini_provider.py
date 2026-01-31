"""
Provider LLM Gemini pour l'analyse et les réponses

IMPORTANT:
- L'IA génère UNIQUEMENT le contenu textuel
- Le score de certitude est calculé MATHÉMATIQUEMENT (voir certitude_calculator.py)
- L'anonymisation est faite par FONCTIONS (voir anonymization.py)
- L'IA reçoit des données DÉJÀ anonymisées
"""

import json
import time
from typing import Optional, Any
import google.generativeai as genai

from src.config import settings


class GeminiProvider:
    """
    Provider pour Google Gemini.
    
    L'IA est utilisée pour:
    1. Extraire des informations structurées des documents
    2. Générer des réponses textuelles aux questions
    3. Générer des questions pour combler les gaps
    
    L'IA NE fait PAS:
    - Calcul du score de certitude (fait mathématiquement)
    - Anonymisation des données (fait par fonctions regex)
    - Validation des données (fait par Pydantic)
    """
    
    def __init__(self):
        if settings.gemini_api_key:
            genai.configure(api_key=settings.gemini_api_key)
            self.model = genai.GenerativeModel(settings.llm_model)
        else:
            self.model = None
    
    def _call_with_retry(self, prompt: str, max_retries: int = None) -> str:
        """Appelle le modèle avec retry"""
        max_retries = max_retries or settings.llm_max_retries
        
        for attempt in range(max_retries):
            try:
                response = self.model.generate_content(
                    prompt,
                    generation_config=genai.GenerationConfig(
                        max_output_tokens=settings.llm_max_tokens,
                        temperature=settings.llm_temperature,
                    )
                )
                return response.text
            except Exception as e:
                if attempt == max_retries - 1:
                    raise
                time.sleep(2 ** attempt)  # Exponential backoff
        
        return ""
    
    def _clean_json_response(self, response: str) -> str:
        """Nettoie la réponse JSON du modèle"""
        text = response.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0]
        elif "```" in text:
            text = text.split("```")[1].split("```")[0]
        return text.strip()
    
    def analyze_document(self, text: str, filename: str) -> dict:
        """
        Analyse un document et extrait les informations structurées.
        
        Args:
            text: Contenu textuel du document
            filename: Nom du fichier
            
        Returns:
            Dict avec produit, garanties, exclusions, cotisations
        """
        prompt = f"""Analyse ce document d'assurance AGRICA et extrait les informations structurées.

Document: {filename}
Contenu:
{text[:15000]}

Réponds UNIQUEMENT en JSON strict avec cette structure:
{{
    "produit": "nom du produit/contrat",
    "type_document": "conditions_generales|notice_information|tableau_garanties|bareme_cotisations|reglement|avenant|autres",
    "assureur": "nom de l'assureur",
    "date_effet": "date d'effet si mentionnée (format YYYY-MM-DD ou null)",
    "resume": "résumé en 2-3 phrases",
    "garanties": [
        {{
            "nom": "nom de la garantie",
            "description": "description détaillée",
            "type_couverture": "sante|prevoyance|retraite|deces|invalidite|incapacite",
            "taux_ou_montant": "taux ou montant de remboursement",
            "conditions": ["condition1", "condition2"],
            "exclusions_specifiques": ["exclusion1"]
        }}
    ],
    "exclusions_generales": ["exclusion1", "exclusion2"],
    "cotisations": [
        {{
            "categorie": "cadre/non-cadre/tous",
            "base": "base de calcul",
            "taux": "taux de cotisation"
        }}
    ],
    "champs_manquants": ["champ1", "champ2"]
}}

JSON:"""

        try:
            response = self._call_with_retry(prompt)
            text = self._clean_json_response(response)
            return json.loads(text)
        except json.JSONDecodeError:
            return {"error": "JSON parsing failed", "raw": response[:500]}
        except Exception as e:
            return {"error": str(e)}
    
    def answer_question(
        self,
        question: str,
        kg_context: dict,
        decision_tree_context: dict,
        user_context_safe: dict,
        relevant_guarantees: list[dict],
        relevant_exclusions: list[dict],
        conversation_history: list[dict] = None
    ) -> dict:
        """
        Génère une réponse textuelle à une question.
        
        IMPORTANT: 
        - La question est DÉJÀ anonymisée (tokens [PII_...])
        - Le user_context ne contient PAS de données sensibles
        - Le score de certitude sera calculé APRÈS par certitude_calculator
        
        Args:
            question: Question anonymisée de l'utilisateur
            kg_context: Nœuds et relations pertinents du Knowledge Graph
            decision_tree_context: Chemin et règles de l'arbre de décision
            user_context_safe: Contexte utilisateur NON-sensible
            relevant_guarantees: Garanties pertinentes
            relevant_exclusions: Exclusions pertinentes
            conversation_history: Historique de conversation
            
        Returns:
            Dict avec réponse textuelle et sources (PAS de score de certitude)
        """
        
        # Formater l'historique
        history_text = ""
        if conversation_history:
            for msg in conversation_history[-5:]:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                history_text += f"\n{role.upper()}: {content}"
        
        # Formater les garanties
        guarantees_text = ""
        for g in relevant_guarantees[:10]:
            guarantees_text += f"\n- {g.get('name', 'N/A')}: {g.get('description', '')} (Taux: {g.get('reimbursement_rate', 'N/A')})"
        
        # Formater les exclusions
        exclusions_text = ""
        for e in relevant_exclusions[:10]:
            exclusions_text += f"\n- {e.get('description', '')}"
        
        # Formater l'arbre de décision
        decision_tree_text = ""
        if decision_tree_context:
            path = decision_tree_context.get("path", [])
            if path:
                decision_tree_text = f"""
ARBRE DE DÉCISION - Chemin identifié:
{' → '.join(path)}

Règles applicables:
"""
                for rule in decision_tree_context.get("applicable_rules", [])[:5]:
                    decision_tree_text += f"\n- {rule}"
        
        prompt = f"""Tu es un conseiller expert en assurance AGRICA. 
Réponds à la question de l'assuré de manière précise et professionnelle.

=== KNOWLEDGE GRAPH - CONTEXTE ===
Nœuds pertinents: {len(kg_context.get('nodes', []))}
Relations: {len(kg_context.get('edges', []))}

=== GARANTIES PERTINENTES ==={guarantees_text if guarantees_text else "\nAucune garantie spécifique identifiée"}

=== EXCLUSIONS PERTINENTES ==={exclusions_text if exclusions_text else "\nAucune exclusion spécifique identifiée"}

{decision_tree_text if decision_tree_text else "=== ARBRE DE DÉCISION ===\nPas de chemin spécifique identifié"}

=== PROFIL DE L'ASSURÉ ===
{json.dumps(user_context_safe, ensure_ascii=False, indent=2) if user_context_safe else "Non fourni"}

{f"=== HISTORIQUE ==={history_text}" if history_text else ""}

=== QUESTION ===
{question}

=== INSTRUCTIONS ===
1. Réponds de manière claire et empathique
2. Cite les sources (garanties, documents) avec des extraits
3. Si des informations manquent pour répondre précisément, indique-le
4. NE DONNE PAS de score de certitude (il sera calculé automatiquement)
5. Si la question est hors sujet, indique-le poliment

Réponds en JSON strict:
{{
    "reponse": "ta réponse détaillée en français",
    "sources_utilisees": [
        {{
            "type": "garantie|document|exclusion",
            "nom": "nom de la source",
            "extrait": "passage pertinent utilisé"
        }}
    ],
    "informations_manquantes": ["info1", "info2"] ou [],
    "hors_sujet": false,
    "suggestion_clarification": null ou "question de clarification si nécessaire"
}}

JSON:"""

        try:
            start_time = time.time()
            response = self._call_with_retry(prompt)
            processing_time = int((time.time() - start_time) * 1000)
            
            text = self._clean_json_response(response)
            result = json.loads(text)
            
            # Ajouter les métadonnées (PAS de score de certitude!)
            result["processing_time_ms"] = processing_time
            result["model"] = settings.llm_model
            result["kg_nodes_used"] = len(kg_context.get("nodes", []))
            result["decision_tree_path_found"] = bool(decision_tree_context.get("path"))
            
            return result
            
        except json.JSONDecodeError:
            return {
                "reponse": response[:1000] if response else "Erreur de traitement",
                "sources_utilisees": [],
                "informations_manquantes": [],
                "hors_sujet": False,
                "suggestion_clarification": None,
                "processing_time_ms": 0,
                "model": settings.llm_model,
                "error": "JSON parsing failed"
            }
        except Exception as e:
            return {
                "reponse": "Une erreur s'est produite lors du traitement de votre question.",
                "sources_utilisees": [],
                "informations_manquantes": [],
                "hors_sujet": False,
                "suggestion_clarification": None,
                "processing_time_ms": 0,
                "model": settings.llm_model,
                "error": str(e)
            }
    
    def generate_gap_questions(self, document_name: str, missing_fields: list[str]) -> list[str]:
        """Génère des questions pour combler les manques d'information"""
        prompt = f"""Pour le document d'assurance AGRICA "{document_name}", génère 2-3 questions précises et professionnelles pour obtenir les informations manquantes.

Informations manquantes: {', '.join(missing_fields)}

Les questions doivent être:
- Claires et compréhensibles
- Spécifiques au domaine de l'assurance
- Formulées poliment

Réponds UNIQUEMENT en JSON:
{{"questions": ["question1", "question2", "question3"]}}

JSON:"""

        try:
            response = self._call_with_retry(prompt)
            text = self._clean_json_response(response)
            data = json.loads(text)
            return data.get("questions", [])
        except:
            return [f"Pourriez-vous préciser {field}?" for field in missing_fields[:3]]
    
    def check_coherence(self, document_analysis: dict) -> dict:
        """Vérifie la cohérence d'une analyse de document"""
        prompt = f"""Vérifie la cohérence de cette analyse de document d'assurance.

Analyse:
{json.dumps(document_analysis, ensure_ascii=False, indent=2)[:5000]}

Réponds UNIQUEMENT en JSON:
{{
    "coherent": true/false,
    "issues": ["problème1", "problème2"],
    "suggestions": ["suggestion1", "suggestion2"]
}}

JSON:"""

        try:
            response = self._call_with_retry(prompt)
            text = self._clean_json_response(response)
            return json.loads(text)
        except:
            return {"coherent": True, "issues": [], "suggestions": []}


# Instance singleton
gemini = GeminiProvider()
