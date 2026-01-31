#!/usr/bin/env python3
"""
CLI interactif pour poser des questions sur les contrats d'assurance.

Usage:
    # Mode interactif
    python -m cli.ask
    
    # Question unique
    python -m cli.ask "Suis-je couvert pour une hospitalisation ?"
    
    # Avec un Knowledge Graph pré-chargé
    python -m cli.ask --kg knowledge_graph.json "Ma question..."
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

# Ajouter le répertoire racine au path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.knowledge_graph import ContractKnowledgeGraph, build_insurance_ontology
from core.llm_extractor import create_llm_provider
from core.models import ConfidenceLevel, CoverageDecision
from core.query_service import QueryService, create_query_service
from core.rule_engine import InsuranceRuleEngine

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s: %(message)s",
)
logger = logging.getLogger(__name__)


# Couleurs pour le terminal
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'


def color(text: str, c: str) -> str:
    """Applique une couleur au texte"""
    return f"{c}{text}{Colors.ENDC}"


def print_response(response) -> None:
    """Affiche une réponse formatée"""
    
    print()
    print(color("─" * 60, Colors.CYAN))
    
    # Décision avec couleur
    decision_colors = {
        CoverageDecision.COVERED: Colors.GREEN,
        CoverageDecision.NOT_COVERED: Colors.RED,
        CoverageDecision.PARTIAL: Colors.YELLOW,
        CoverageDecision.CONDITIONAL: Colors.YELLOW,
        CoverageDecision.UNKNOWN: Colors.CYAN,
    }
    
    decision_emoji = {
        CoverageDecision.COVERED: "✓",
        CoverageDecision.NOT_COVERED: "✗",
        CoverageDecision.PARTIAL: "◐",
        CoverageDecision.CONDITIONAL: "⚠",
        CoverageDecision.UNKNOWN: "?",
    }
    
    dec_color = decision_colors.get(response.decision, Colors.CYAN)
    dec_emoji = decision_emoji.get(response.decision, "?")
    
    print(f"{color(dec_emoji, dec_color)} {color('Décision:', Colors.BOLD)} {color(response.summary, dec_color)}")
    
    # Confiance
    conf_colors = {
        ConfidenceLevel.HIGH: Colors.GREEN,
        ConfidenceLevel.MEDIUM: Colors.YELLOW,
        ConfidenceLevel.LOW: Colors.RED,
    }
    conf_color = conf_colors.get(response.confidence_level, Colors.CYAN)
    print(f"  {color('Confiance:', Colors.BOLD)} {color(response.confidence_level.value, conf_color)}")
    
    print()
    print(color("Réponse:", Colors.BOLD))
    print(response.answer_text)
    
    # Sources
    if response.source_references:
        print()
        print(color("Sources:", Colors.BOLD))
        for ref in response.source_references:
            print(f"  • {ref.get('clause_id', 'N/A')}")
            if "excerpt" in ref:
                print(f"    {color(ref['excerpt'][:100] + '...', Colors.CYAN)}")
    
    # Actions suggérées
    if response.suggested_actions:
        print()
        print(color("Actions suggérées:", Colors.BOLD))
        for action in response.suggested_actions:
            print(f"  → {action}")
    
    # Avertissement si validation nécessaire
    if response.needs_human_review:
        print()
        print(color("⚠ Cette réponse nécessite une vérification par un conseiller.", Colors.YELLOW))
    
    print(color("─" * 60, Colors.CYAN))
    print()


def interactive_mode(service: QueryService) -> None:
    """Mode interactif de questions/réponses"""
    
    print()
    print(color("=" * 60, Colors.HEADER))
    print(color("  🤖 Conseiller en Assurance Virtuelle", Colors.BOLD))
    print(color("=" * 60, Colors.HEADER))
    print()
    print("Posez vos questions sur vos contrats d'assurance.")
    print("Tapez 'quit' ou 'exit' pour quitter.")
    print("Tapez 'help' pour voir les exemples de questions.")
    print("Tapez 'stats' pour voir les statistiques.")
    print()
    
    while True:
        try:
            question = input(color("Vous: ", Colors.GREEN)).strip()
        except (EOFError, KeyboardInterrupt):
            print("\nAu revoir!")
            break
        
        if not question:
            continue
        
        if question.lower() in ("quit", "exit", "q"):
            print("Au revoir!")
            break
        
        if question.lower() == "help":
            print_help()
            continue
        
        if question.lower() == "stats":
            print_stats(service)
            continue
        
        # Poser la question
        try:
            response = service.ask(question)
            print_response(response)
        except Exception as e:
            print(color(f"Erreur: {e}", Colors.RED))


def print_help() -> None:
    """Affiche l'aide avec des exemples de questions"""
    
    print()
    print(color("Exemples de questions:", Colors.BOLD))
    print()
    print("  • Suis-je couvert pour une hospitalisation ?")
    print("  • Est-ce que mes lunettes sont remboursées ?")
    print("  • Quelle est ma couverture dentaire ?")
    print("  • Comment me faire rembourser mes frais médicaux ?")
    print("  • Qu'est-ce qui n'est pas couvert par mon contrat ?")
    print("  • Quelle est la franchise en cas d'accident ?")
    print()
    print(color("Conseils:", Colors.BOLD))
    print()
    print("  • Soyez précis sur le type de soin ou sinistre")
    print("  • Mentionnez si c'est suite à un accident ou une maladie")
    print("  • Indiquez votre situation si pertinent (salarié, TNS...)")
    print()


def print_stats(service: QueryService) -> None:
    """Affiche les statistiques"""
    
    stats = service.get_analytics_summary()
    
    print()
    print(color("Statistiques de la session:", Colors.BOLD))
    print()
    print(f"  Questions posées: {stats.get('total_queries', 0)}")
    print(f"  Réponses générées: {stats.get('total_responses', 0)}")
    print(f"  Feedbacks reçus: {stats.get('total_feedbacks', 0)}")
    
    if stats.get("intents_distribution"):
        print()
        print(color("  Distribution des intentions:", Colors.BOLD))
        for intent, count in stats["intents_distribution"].items():
            print(f"    {intent}: {count}")
    
    if stats.get("confidence_distribution"):
        print()
        print(color("  Distribution de la confiance:", Colors.BOLD))
        for level, count in stats["confidence_distribution"].items():
            print(f"    {level}: {count}")
    
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Posez des questions sur vos contrats d'assurance",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    
    parser.add_argument(
        "question",
        type=str,
        nargs="?",
        default=None,
        help="Question à poser (mode non-interactif)",
    )
    
    parser.add_argument(
        "--kg", "-k",
        type=Path,
        default=None,
        help="Fichier JSON du Knowledge Graph à charger",
    )
    
    parser.add_argument(
        "--llm",
        type=str,
        choices=["gemini", "mistral", "openai", "ollama", "mock", "none"],
        default="gemini",
        help="Provider LLM pour les réponses (défaut: gemini)",
    )
    
    parser.add_argument(
        "--api-key",
        type=str,
        default=None,
        help="Clé API pour le LLM",
    )
    
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Modèle LLM à utiliser",
    )
    
    parser.add_argument(
        "--contract", "-c",
        type=str,
        action="append",
        default=None,
        help="ID(s) de contrat à interroger (peut être répété)",
    )
    
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Mode verbeux",
    )
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Charger ou créer le Knowledge Graph
    kg = ContractKnowledgeGraph()
    kg_loaded = False
    
    # Priorité 1: fichier spécifié en argument
    if args.kg and args.kg.exists():
        kg.load_from_json(str(args.kg))
        logger.info(f"Knowledge Graph loaded from: {args.kg}")
        kg_loaded = True
    else:
        # Priorité 2: fichier par défaut s'il existe
        default_kg_paths = [
            Path("demo_knowledge_graph.json"),
            Path("knowledge_graph.json"),
            Path(ROOT / "demo_knowledge_graph.json"),
        ]
        
        for default_kg in default_kg_paths:
            if default_kg.exists():
                kg.load_from_json(str(default_kg))
                print(color(f"📚 Knowledge Graph chargé: {default_kg}", Colors.CYAN))
                kg_loaded = True
                break
    
    if not kg_loaded:
        # Construire l'ontologie de base + règles de démo
        build_insurance_ontology(kg)
        _add_demo_rules(kg)
        print(color("📚 Démarrage avec règles de démonstration", Colors.YELLOW))
    
    # Créer le LLM provider
    llm_provider = None
    if args.llm and args.llm != "none":
        llm_kwargs = {}
        
        # Clé API: priorité à l'argument, sinon variable d'env, sinon clé par défaut pour Gemini
        if args.api_key:
            llm_kwargs["api_key"] = args.api_key
        elif args.llm == "gemini":
            import os
            llm_kwargs["api_key"] = os.getenv("GEMINI_API_KEY", "REDACTED_API_KEY")
        
        if args.model:
            llm_kwargs["model"] = args.model
        
        try:
            llm_provider = create_llm_provider(args.llm, **llm_kwargs)
            if args.llm == "gemini":
                print(color("🤖 LLM Gemini activé pour des réponses enrichies", Colors.GREEN))
        except Exception as e:
            logger.warning(f"Failed to initialize LLM: {e}")
            print(color(f"⚠️ Erreur LLM: {e} - utilisation du mode basique", Colors.YELLOW))
    
    # Créer le service
    rule_engine = InsuranceRuleEngine(kg)
    service = QueryService(
        knowledge_graph=kg,
        rule_engine=rule_engine,
        llm_provider=llm_provider,
    )
    
    # Mode question unique ou interactif
    if args.question:
        response = service.ask(
            args.question,
            contract_ids=args.contract,
        )
        print_response(response)
    else:
        interactive_mode(service)


def _add_demo_rules(kg: ContractKnowledgeGraph) -> None:
    """Ajoute des règles de démonstration au KG"""
    from core.models import DecisionRule
    
    demo_rules = [
        DecisionRule(
            name="Hospitalisation couverte",
            description="Prise en charge des frais d'hospitalisation à 100% BR",
            conditions={
                "$or": [
                    {"risk_type": "hospitalisation"},
                    {"risk_type": {"$contains": "hôpital"}},
                    {"description": {"$contains": "hospitalisation"}},
                ]
            },
            outcome="covered",
            coverage_amount="100% Base de Remboursement",
            priority=100,
        ),
        DecisionRule(
            name="Optique couverte",
            description="Prise en charge des frais d'optique avec forfait annuel",
            conditions={
                "$or": [
                    {"risk_type": "optique"},
                    {"risk_type": {"$contains": "lunette"}},
                    {"description": {"$contains": "lunette"}},
                    {"description": {"$contains": "optique"}},
                    {"description": {"$contains": "verre"}},
                ]
            },
            outcome="covered",
            coverage_amount="200€/an",
            priority=100,
        ),
        DecisionRule(
            name="Consultations médicales couvertes",
            description="Prise en charge des consultations médicales",
            conditions={
                "$or": [
                    {"risk_type": "consultation"},
                    {"description": {"$contains": "médecin"}},
                    {"description": {"$contains": "consultation"}},
                    {"description": {"$contains": "docteur"}},
                ]
            },
            outcome="covered",
            coverage_amount="100% Base de Remboursement",
            priority=100,
        ),
        DecisionRule(
            name="Soins dentaires couverts",
            description="Prise en charge des soins dentaires",
            conditions={
                "$or": [
                    {"risk_type": "dentaire"},
                    {"description": {"$contains": "dentaire"}},
                    {"description": {"$contains": "dentiste"}},
                    {"description": {"$contains": "dent"}},
                ]
            },
            outcome="covered",
            coverage_amount="150% Base de Remboursement",
            priority=100,
        ),
        DecisionRule(
            name="Pharmacie couverte",
            description="Prise en charge des médicaments",
            conditions={
                "$or": [
                    {"risk_type": "pharmacie"},
                    {"description": {"$contains": "médicament"}},
                    {"description": {"$contains": "pharmacie"}},
                    {"description": {"$contains": "ordonnance"}},
                ]
            },
            outcome="covered",
            coverage_amount="100% Base de Remboursement",
            priority=100,
        ),
        DecisionRule(
            name="Exclusion chirurgie esthétique",
            description="La chirurgie esthétique n'est pas couverte",
            conditions={
                "$or": [
                    {"description": {"$contains": "esthétique"}},
                    {"description": {"$contains": "chirurgie esthétique"}},
                    {"risk_type": {"$contains": "esthétique"}},
                ]
            },
            outcome="not_covered",
            source_text="Article 6.1 - Exclusions: Sont exclus les actes de chirurgie esthétique de confort.",
            priority=200,  # Priorité haute pour les exclusions
        ),
        # Médecines douces et alternatives
        DecisionRule(
            name="Ostéopathie couverte",
            description="Prise en charge des séances d'ostéopathie",
            conditions={
                "$or": [
                    {"risk_type": "ostéopathie"},
                    {"description": {"$contains": "ostéopath"}},
                    {"description": {"$contains": "osteo"}},
                ]
            },
            outcome="covered",
            coverage_amount="4 séances/an, 50€/séance maximum",
            source_text="Article 4.7 - Médecines douces: Forfait de 200€/an pour ostéopathie, chiropractie, acupuncture (max 4 séances/an, 50€/séance).",
            priority=100,
        ),
        DecisionRule(
            name="Acupuncture couverte",
            description="Prise en charge des séances d'acupuncture",
            conditions={
                "$or": [
                    {"risk_type": "acupuncture"},
                    {"description": {"$contains": "acupuncture"}},
                ]
            },
            outcome="covered",
            coverage_amount="4 séances/an, 40€/séance maximum",
            source_text="Article 4.7 - Médecines douces: Forfait annuel pour acupuncture.",
            priority=100,
        ),
        # Prévoyance
        DecisionRule(
            name="Invalidité couverte",
            description="Couverture en cas d'invalidité permanente",
            conditions={
                "$or": [
                    {"risk_type": "invalidité"},
                    {"description": {"$contains": "invalidité"}},
                    {"description": {"$contains": "invalide"}},
                    {"description": {"$contains": "handicap"}},
                ]
            },
            outcome="covered",
            coverage_amount="Rente selon taux d'invalidité: 1ère catégorie 30% salaire, 2ème catégorie 50% salaire, 3ème catégorie 60% salaire",
            source_text="Article 5.2 - Invalidité: En cas d'invalidité reconnue par la Sécurité Sociale, versement d'une rente mensuelle proportionnelle au taux d'invalidité.",
            priority=100,
        ),
        DecisionRule(
            name="Incapacité temporaire couverte",
            description="Couverture en cas d'arrêt de travail",
            conditions={
                "$or": [
                    {"risk_type": "incapacité"},
                    {"description": {"$contains": "arrêt de travail"}},
                    {"description": {"$contains": "incapacité"}},
                    {"description": {"$contains": "maladie"}},
                ]
            },
            outcome="covered",
            coverage_amount="Indemnités journalières: 80% du salaire brut après franchise de 3 jours",
            source_text="Article 5.1 - Incapacité temporaire: Versement d'indemnités journalières à hauteur de 80% du salaire brut, après un délai de franchise de 3 jours.",
            priority=100,
        ),
        DecisionRule(
            name="Décès couvert",
            description="Capital décès versé aux bénéficiaires",
            conditions={
                "$or": [
                    {"risk_type": "décès"},
                    {"description": {"$contains": "décès"}},
                    {"description": {"$contains": "mort"}},
                ]
            },
            outcome="covered",
            coverage_amount="Capital décès: 200% du salaire annuel brut",
            source_text="Article 5.3 - Décès: En cas de décès du salarié, versement d'un capital aux bénéficiaires désignés égal à 200% du salaire annuel brut.",
            priority=100,
        ),
        # Maternité
        DecisionRule(
            name="Maternité couverte",
            description="Prise en charge des frais de maternité",
            conditions={
                "$or": [
                    {"risk_type": "maternité"},
                    {"description": {"$contains": "maternité"}},
                    {"description": {"$contains": "grossesse"}},
                    {"description": {"$contains": "accouchement"}},
                    {"description": {"$contains": "enceinte"}},
                ]
            },
            outcome="covered",
            coverage_amount="100% BR + forfait naissance de 300€",
            source_text="Article 4.6 - Maternité: Prise en charge à 100% BR des frais de maternité + forfait naissance de 300€.",
            priority=100,
        ),
    ]
    
    for rule in demo_rules:
        kg.add_rule(rule)


if __name__ == "__main__":
    main()
