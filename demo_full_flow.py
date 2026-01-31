#!/usr/bin/env python3
"""
Démonstration complète du flux d'ingestion et de question/réponse.

Ce script montre:
1. Ingestion d'un document de contrat
2. Extraction des clauses (avec ou sans LLM)
3. Génération des règles de décision
4. Construction du Knowledge Graph
5. Questions/réponses utilisateur

Usage:
    python demo_full_flow.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Ajouter le répertoire racine au path
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.ingestion_pipeline import (
    ContractIngestionPipeline,
    HumanValidationStep,
    LLMExtractionStep,
    RuleGenerationStep,
    TextExtractionStep,
    create_fast_pipeline,
)
from core.knowledge_graph import ContractKnowledgeGraph, build_insurance_ontology
from core.llm_extractor import MockLLMProvider
from core.models import (
    ClauseType,
    ConfidenceLevel,
    Contract,
    CoverageDecision,
    DecisionRule,
    DocumentType,
    ExtractedClause,
    Guarantee,
)
from core.query_service import QueryService, create_query_service
from core.rule_engine import InsuranceRuleEngine


def print_header(title: str) -> None:
    """Affiche un header formaté"""
    print()
    print("=" * 60)
    print(f"  {title}")
    print("=" * 60)
    print()


def print_section(title: str) -> None:
    """Affiche un titre de section"""
    print()
    print(f"--- {title} ---")
    print()


# =============================================================================
# ÉTAPE 1: Création du Knowledge Graph avec données simulées
# =============================================================================

def setup_demo_knowledge_graph() -> ContractKnowledgeGraph:
    """Crée un Knowledge Graph avec des données de démonstration"""
    
    print_header("1️⃣ CRÉATION DU KNOWLEDGE GRAPH")
    
    kg = ContractKnowledgeGraph()
    
    # Construire l'ontologie sémantique
    print("📚 Construction de l'ontologie d'assurance...")
    build_insurance_ontology(kg)
    print(f"   ✓ {len(kg._risk_categories)} catégories de risques")
    print(f"   ✓ {len(kg._semantic_concepts)} concepts sémantiques")
    
    # Ajouter des contrats de démonstration
    print_section("Ajout des contrats de démonstration")
    
    # Contrat Santé Socle
    contrat_socle = Contract(
        contract_id="sante_ccn52_socle",
        product_name="Santé CCN52",
        product_code="CCN52",
        insurer="AGRICA",
        contract_type="santé",
        tier="Socle",
    )
    kg.add_contract(contrat_socle)
    print(f"   ✓ Contrat ajouté: {contrat_socle.product_name} - {contrat_socle.tier}")
    
    # Contrat Santé Intermédiaire
    contrat_inter = Contract(
        contract_id="sante_ccn52_inter",
        product_name="Santé CCN52",
        product_code="CCN52",
        insurer="AGRICA",
        contract_type="santé",
        tier="Intermédiaire",
    )
    kg.add_contract(contrat_inter)
    print(f"   ✓ Contrat ajouté: {contrat_inter.product_name} - {contrat_inter.tier}")
    
    # Contrat Santé Supérieur
    contrat_sup = Contract(
        contract_id="sante_ccn52_superieur",
        product_name="Santé CCN52",
        product_code="CCN52",
        insurer="AGRICA",
        contract_type="santé",
        tier="Supérieur",
    )
    kg.add_contract(contrat_sup)
    print(f"   ✓ Contrat ajouté: {contrat_sup.product_name} - {contrat_sup.tier}")
    
    # Lier les contrats (montée en gamme)
    kg.link_contract_upgrade(contrat_socle.contract_id, contrat_inter.contract_id)
    kg.link_contract_upgrade(contrat_inter.contract_id, contrat_sup.contract_id)
    
    # Ajouter des garanties
    print_section("Ajout des garanties")
    
    garanties = [
        Guarantee(
            guarantee_id="g_hospit",
            name="Hospitalisation",
            category="Frais de santé",
            description="Prise en charge des frais d'hospitalisation",
            coverage_amount="100% BR",
        ),
        Guarantee(
            guarantee_id="g_consult",
            name="Consultations médicales",
            category="Frais de santé",
            description="Consultations chez médecins et spécialistes",
            coverage_amount="100% BR",
        ),
        Guarantee(
            guarantee_id="g_dentaire",
            name="Soins dentaires",
            category="Frais de santé",
            description="Soins dentaires et prothèses",
            coverage_amount="150% BR",
        ),
        Guarantee(
            guarantee_id="g_optique",
            name="Optique",
            category="Frais de santé",
            description="Lunettes et lentilles",
            coverage_amount="200€/an",
        ),
        Guarantee(
            guarantee_id="g_pharmacie",
            name="Pharmacie",
            category="Frais de santé",
            description="Médicaments remboursés par la Sécurité Sociale",
            coverage_amount="100% BR",
        ),
    ]
    
    for g in garanties:
        kg.add_guarantee(g)
        print(f"   ✓ Garantie: {g.name} ({g.coverage_amount})")
        
        # Lier aux contrats (toutes les garanties pour tous les niveaux en démo)
        for contract_id in [contrat_socle.contract_id, contrat_inter.contract_id, contrat_sup.contract_id]:
            kg.link_contract_guarantee(contract_id, g.guarantee_id)
    
    return kg


# =============================================================================
# ÉTAPE 2: Ajout des règles de décision
# =============================================================================

def add_demo_rules(kg: ContractKnowledgeGraph) -> None:
    """Ajoute des règles de décision de démonstration"""
    
    print_header("2️⃣ GÉNÉRATION DES RÈGLES DE DÉCISION")
    
    rules = [
        # Règle d'hospitalisation
        DecisionRule(
            rule_id="rule_hospit_covered",
            name="Hospitalisation couverte",
            description="Couverture des frais d'hospitalisation suite à maladie ou accident",
            contract_id="sante_ccn52_socle",
            guarantee_id="g_hospit",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": {"$in": ["hospitalisation", "hôpital", "clinique"]}},
                    {"risk_concept": "risk_hospitalisation"},
                    {"description": {"$contains": "hospitalisation"}},
                    {"description": {"$contains": "hôpital"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="100% Base de Remboursement",
            coverage_details={
                "amount": "100% Base de Remboursement",
                "franchise": "0€",
                "plafond": "illimité",
            },
            source_text="Article 4.1 - Hospitalisation: Prise en charge à 100% de la base de remboursement Sécurité Sociale pour tout séjour hospitalier.",
        ),
        
        # Règle consultations
        DecisionRule(
            rule_id="rule_consult_covered",
            name="Consultations couvertes",
            description="Couverture des consultations médicales",
            contract_id="sante_ccn52_socle",
            guarantee_id="g_consult",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": {"$in": ["consultation", "médecin", "docteur", "spécialiste"]}},
                    {"risk_concept": "risk_consultations"},
                    {"description": {"$contains": "médecin"}},
                    {"description": {"$contains": "consultation"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="100% Base de Remboursement",
            coverage_details={
                "amount": "100% Base de Remboursement",
            },
            source_text="Article 4.2 - Consultations: Remboursement à 100% BR des consultations chez un médecin généraliste ou spécialiste.",
        ),
        
        # Règle dentaire
        DecisionRule(
            rule_id="rule_dentaire_covered",
            name="Soins dentaires couverts",
            description="Couverture des soins et prothèses dentaires",
            contract_id="sante_ccn52_socle",
            guarantee_id="g_dentaire",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": {"$in": ["dentaire", "dentiste", "dent", "prothèse dentaire"]}},
                    {"risk_concept": "risk_dentaire"},
                    {"description": {"$contains": "dentaire"}},
                    {"description": {"$contains": "dent"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="150% Base de Remboursement",
            coverage_details={
                "amount": "150% Base de Remboursement",
                "plafond": "500€/an pour prothèses",
            },
            source_text="Article 4.3 - Dentaire: Soins courants à 150% BR, prothèses dans la limite de 500€/an.",
        ),
        
        # Règle optique
        DecisionRule(
            rule_id="rule_optique_covered",
            name="Optique couverte",
            description="Couverture des équipements optiques",
            contract_id="sante_ccn52_socle",
            guarantee_id="g_optique",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": {"$in": ["optique", "lunettes", "verres", "lentilles"]}},
                    {"risk_concept": "risk_optique"},
                    {"description": {"$contains": "lunettes"}},
                    {"description": {"$contains": "optique"}},
                    {"description": {"$contains": "verres"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="200€/an",
            coverage_details={
                "amount": "200€/an",
                "frequency": "tous les 2 ans pour montures",
            },
            source_text="Article 4.4 - Optique: Forfait de 200€/an, renouvellement monture tous les 2 ans sauf changement de correction.",
        ),
        
        # Règle pharmacie
        DecisionRule(
            rule_id="rule_pharma_covered",
            name="Pharmacie couverte",
            description="Couverture des médicaments",
            contract_id="sante_ccn52_socle",
            guarantee_id="g_pharmacie",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": {"$in": ["pharmacie", "médicaments"]}},
                    {"risk_concept": "risk_pharmacie"},
                    {"description": {"$contains": "médicament"}},
                    {"description": {"$contains": "pharmacie"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="100% BR",
            coverage_details={
                "amount": "100% BR",
                "condition": "médicaments remboursés SS uniquement",
            },
            source_text="Article 4.5 - Pharmacie: Prise en charge à 100% BR des médicaments remboursés par la Sécurité Sociale.",
        ),
        
        # Règle d'exclusion: chirurgie esthétique
        DecisionRule(
            rule_id="rule_excl_esthetique",
            name="Exclusion chirurgie esthétique",
            description="La chirurgie esthétique de confort n'est pas couverte",
            contract_id="sante_ccn52_socle",
            priority=20,  # Priorité haute pour être évaluée en premier
            conditions={
                "$or": [
                    {"risk_type": {"$contains": "esthétique"}},
                    {"cause": {"$contains": "esthétique"}},
                    {"description": {"$contains": "chirurgie esthétique"}},
                    {"description": {"$contains": "esthétique"}},
                ]
            },
            outcome=CoverageDecision.NOT_COVERED,
            source_text="Article 6.1 - Exclusions: Sont exclus les actes de chirurgie esthétique de confort.",
        ),
        
        # Règle d'exclusion: sports dangereux
        DecisionRule(
            rule_id="rule_excl_sports",
            name="Exclusion sports dangereux",
            description="Les accidents lors de sports extrêmes ne sont pas couverts",
            contract_id="sante_ccn52_socle",
            priority=20,
            conditions={
                "$and": [
                    {"cause": {"$in": ["sport extrême", "parachutisme", "base jump", "alpinisme"]}},
                ]
            },
            outcome=CoverageDecision.NOT_COVERED,
            source_text="Article 6.2 - Exclusions: Accidents survenus lors de la pratique de sports extrêmes.",
        ),
        
        # Règle ostéopathie
        DecisionRule(
            rule_id="rule_osteo_covered",
            name="Ostéopathie couverte",
            description="Prise en charge des séances d'ostéopathie",
            contract_id="sante_ccn52_socle",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": "ostéopathie"},
                    {"description": {"$contains": "ostéopath"}},
                    {"description": {"$contains": "osteo"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="4 séances/an, 50€/séance maximum",
            source_text="Article 4.7 - Médecines douces: Forfait de 200€/an pour ostéopathie, chiropractie, acupuncture (max 4 séances/an, 50€/séance).",
        ),
        
        # Règle invalidité
        DecisionRule(
            rule_id="rule_invalidite_covered",
            name="Invalidité couverte",
            description="Couverture en cas d'invalidité permanente",
            contract_id="sante_ccn52_socle",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": "invalidité"},
                    {"description": {"$contains": "invalidité"}},
                    {"description": {"$contains": "invalide"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="Rente selon taux d'invalidité: 1ère catégorie 30% salaire, 2ème catégorie 50%, 3ème catégorie 60%",
            source_text="Article 5.2 - Invalidité: En cas d'invalidité reconnue par la Sécurité Sociale, versement d'une rente mensuelle proportionnelle au taux d'invalidité.",
        ),
        
        # Règle incapacité/arrêt de travail
        DecisionRule(
            rule_id="rule_incapacite_covered",
            name="Incapacité temporaire couverte",
            description="Couverture en cas d'arrêt de travail",
            contract_id="sante_ccn52_socle",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": "incapacité"},
                    {"description": {"$contains": "arrêt de travail"}},
                    {"description": {"$contains": "incapacité"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="Indemnités journalières: 80% du salaire brut après franchise de 3 jours",
            source_text="Article 5.1 - Incapacité temporaire: Versement d'indemnités journalières à hauteur de 80% du salaire brut, après un délai de franchise de 3 jours.",
        ),
        
        # Règle maternité
        DecisionRule(
            rule_id="rule_maternite_covered",
            name="Maternité couverte",
            description="Prise en charge des frais de maternité",
            contract_id="sante_ccn52_socle",
            priority=10,
            conditions={
                "$or": [
                    {"risk_type": "maternité"},
                    {"description": {"$contains": "maternité"}},
                    {"description": {"$contains": "grossesse"}},
                    {"description": {"$contains": "enceinte"}},
                ]
            },
            outcome=CoverageDecision.COVERED,
            coverage_amount="100% BR + forfait naissance de 300€",
            source_text="Article 4.6 - Maternité: Prise en charge à 100% BR des frais de maternité + forfait naissance de 300€.",
        ),
    ]
    
    for rule in rules:
        kg.add_rule(rule)
        outcome_icon = "✓" if rule.outcome == CoverageDecision.COVERED else "✗"
        print(f"   {outcome_icon} Règle: {rule.name}")
    
    print(f"\n   Total: {len(rules)} règles ajoutées")


# =============================================================================
# ÉTAPE 3: Démonstration du Query Service
# =============================================================================

def demo_query_service(kg: ContractKnowledgeGraph) -> None:
    """Démontre le service de questions/réponses"""
    
    print_header("3️⃣ DÉMONSTRATION QUESTIONS/RÉPONSES")
    
    # Créer le service avec Gemini
    from core.llm_extractor import GeminiProvider
    
    rule_engine = InsuranceRuleEngine(kg)
    
    # Utiliser Gemini pour des réponses plus naturelles
    try:
        llm_provider = GeminiProvider(api_key="REDACTED_API_KEY")
        print("🤖 LLM Gemini activé")
    except Exception as e:
        print(f"⚠️ Gemini non disponible ({e}), utilisation du mode basique")
        llm_provider = MockLLMProvider()
    
    service = create_query_service(
        knowledge_graph=kg,
        rule_engine=rule_engine,
        llm_provider=llm_provider,
    )
    
    # Questions de test
    questions = [
        "Suis-je couvert pour une hospitalisation ?",
        "Est-ce que mes lunettes sont remboursées ?",
        "J'ai besoin de soins dentaires, qu'est-ce qui est pris en charge ?",
        "Je veux faire de la chirurgie esthétique, suis-je couvert ?",
        "Comment faire pour me faire rembourser mes médicaments ?",
    ]
    
    for i, question in enumerate(questions, 1):
        print(f"\n{'─' * 60}")
        print(f"🙋 Question {i}: {question}")
        print(f"{'─' * 60}")
        
        response = service.ask(
            question,
            contract_ids=["sante_ccn52_socle"],
        )
        
        # Afficher la réponse
        decision_icons = {
            CoverageDecision.COVERED: "✅",
            CoverageDecision.NOT_COVERED: "❌",
            CoverageDecision.PARTIAL: "⚠️",
            CoverageDecision.CONDITIONAL: "⚡",
            CoverageDecision.UNKNOWN: "❓",
        }
        
        icon = decision_icons.get(response.decision, "❓")
        print(f"\n{icon} Décision: {response.summary}")
        print(f"   Confiance: {response.confidence_level.value}")
        
        print(f"\n📝 Réponse:")
        # Indenter la réponse
        for line in response.answer_text.split("\n"):
            print(f"   {line}")
        
        if response.source_references:
            print(f"\n📚 Sources:")
            for ref in response.source_references:
                print(f"   • {ref.get('clause_id', 'N/A')}")
        
        if response.needs_human_review:
            print(f"\n⚠️  Cette réponse nécessite une vérification humaine")


# =============================================================================
# ÉTAPE 4: Sauvegarde et statistiques
# =============================================================================

def save_and_show_stats(kg: ContractKnowledgeGraph) -> None:
    """Sauvegarde le KG et affiche les statistiques"""
    
    print_header("4️⃣ SAUVEGARDE ET STATISTIQUES")
    
    # Sauvegarder
    output_path = "demo_knowledge_graph.json"
    kg.save_to_json(output_path)
    print(f"💾 Knowledge Graph sauvegardé: {output_path}")
    
    # Statistiques
    stats = kg.get_stats()
    
    print("\n📊 Statistiques du Knowledge Graph:")
    print(f"   • Contrats: {stats['contracts']}")
    print(f"   • Garanties: {stats['guarantees']}")
    print(f"   • Exclusions: {stats['exclusions']}")
    print(f"   • Règles de décision: {stats['rules']}")
    print(f"   • Catégories de risque: {stats['risk_categories']}")
    print(f"   • Concepts sémantiques: {stats['semantic_concepts']}")
    print(f"   • Nœuds total: {stats['nodes']}")
    print(f"   • Relations: {stats['edges']}")


# =============================================================================
# MAIN
# =============================================================================

def main():
    print()
    print("🚀 " + "=" * 56 + " 🚀")
    print("   DÉMONSTRATION COMPLÈTE DU SYSTÈME D'IA ASSURANCE")
    print("🚀 " + "=" * 56 + " 🚀")
    
    # Étape 1: Créer le Knowledge Graph
    kg = setup_demo_knowledge_graph()
    
    # Étape 2: Ajouter les règles
    add_demo_rules(kg)
    
    # Étape 3: Démonstration Q&A
    demo_query_service(kg)
    
    # Étape 4: Sauvegarde
    save_and_show_stats(kg)
    
    print()
    print("=" * 60)
    print("  ✅ DÉMONSTRATION TERMINÉE")
    print("=" * 60)
    print()
    print("📖 Pour aller plus loin:")
    print("   • Ingérer vos propres documents: python -m cli.ingest <fichier>")
    print("   • Mode interactif: python -m cli.ask")
    print("   • Charger ce KG: python -m cli.ask --kg demo_knowledge_graph.json")
    print()


if __name__ == "__main__":
    main()
