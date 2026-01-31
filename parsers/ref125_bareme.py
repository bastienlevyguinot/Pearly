from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from advisor_graph import Guarantee, Offer, PricingRule, Regime, Structure


@dataclass(frozen=True)
class Ref125Parsed:
    guarantees: list[Guarantee]
    offers: list[Offer]
    pricing_rules: list[PricingRule]


def _to_float_eur(s: str) -> float:
    # "64,50" -> 64.5 ; "129" -> 129.0
    s = s.strip().replace("€", "").replace(" ", "")
    s = s.replace(",", ".")
    return float(s)


def parse_ref125_text(ref125_text: str) -> Ref125Parsed:
    """
    Parse (POC) le document "202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.pdf"
    à partir d'un texte extrait.

    Ce parseur se concentre sur:
    - "Frais de Santé" (forfait mensuel, Alsace-Moselle vs hors Alsace-Moselle)
    - "Santé +" (Formules 1..5 avec modules + forfait €/mois/famille)
    """

    guarantees: dict[str, Guarantee] = {}
    offers: list[Offer] = []
    rules: list[PricingRule] = []

    # --- Santé+ : modules comme garanties ---
    module_ids = {
        "Module Soins": "Module_Soins",
        "Module Hospitalisation et Transports": "Module_Hospitalisation_Transports",
        "Module Optique": "Module_Optique",
        "Module Dentaire": "Module_Dentaire",
    }
    for label, gid in module_ids.items():
        guarantees[gid] = Guarantee(guarantee_id=gid, label=label)

    # Formules Santé+
    # Le texte extrait du PDF peut perdre les séparateurs de colonnes ("|") et casser des lignes.
    # On restreint d'abord au bloc "Santé +" pour éviter de matcher les autres "Formule" du doc.
    sante_plus_match = re.search(
        r"Santé\s*\+([\s\S]*?)(?:\n\s*Retraite|\n\s*COTISATIONS|\Z)",
        ref125_text,
        flags=re.IGNORECASE,
    )
    sante_plus_text = sante_plus_match.group(0) if sante_plus_match else ""

    # Exemple dans le texte extrait:
    # "Formule 4 Module Soins + Module Dentaire. Forfait 16 €/ mois /famille"
    formula_re = re.compile(
        r"Formule\s+(?P<num>[1-5])\s+(?P<mods>[\s\S]*?)\.\s*Forfait\s+(?P<eur>[0-9]+(?:,[0-9]+)?)\s*€",
        flags=re.IGNORECASE,
    )

    for m in formula_re.finditer(sante_plus_text):
        num = int(m.group("num"))
        mods_txt = m.group("mods")
        eur = _to_float_eur(m.group("eur"))

        offer_id = f"ref125_santeplus_f{num}"
        offers.append(Offer(offer_id=offer_id, product="SantePlus", label=f"Santé+ Formule {num}", price_rank=num))
        rules.append(
            PricingRule(
                rule_id=f"ref125_price_{offer_id}",
                offer_id=offer_id,
                regime=None,
                structure=Structure.FAMILLE,
                price_eur_per_month=eur,
                source="Ref125 (Santé+) - forfait €/mois/famille",
            )
        )

    # --- Frais de santé (base) : forfait selon régime ---
    # On cherche les lignes "Forfait hors Alsace-Moselle ... 129 €" et "Forfait Alsace-Moselle ... 94 €"
    # Le texte issu de PDF peut être bruité, donc on match de manière permissive.
    frais_sante_lines = [
        ("hors Alsace-Moselle", Regime.HORS_ALSACE_MOSELLE),
        ("Alsace-Moselle", Regime.ALSACE_MOSELLE),
    ]
    for label, regime in frais_sante_lines:
        m = re.search(
            rf"Forfait\s+{re.escape(label)}[\s\S]*?\bTotal\b[\s\S]*?\b(?P<eur>[0-9]+(?:,[0-9]+)?)\s*€",
            ref125_text,
            flags=re.IGNORECASE,
        )
        if not m:
            continue
        eur = _to_float_eur(m.group("eur"))
        offer_id = f"ref125_base_sante_{regime.value.replace(' ', '_').replace('-', '_')}".lower()
        offers.append(Offer(offer_id=offer_id, product="SanteBase", label=f"Santé (base) - {label}", price_rank=0))
        rules.append(
            PricingRule(
                rule_id=f"ref125_price_{offer_id}",
                offer_id=offer_id,
                regime=regime,
                structure=None,
                price_eur_per_month=eur,
                source="Ref125 (Frais de Santé) - Total forfait mensuel",
            )
        )

    return Ref125Parsed(
        guarantees=list(guarantees.values()),
        offers=offers,
        pricing_rules=rules,
    )


def iter_offer_guarantee_edges_for_ref125(parsed: Ref125Parsed) -> Iterable[tuple[str, str]]:
    """
    Reconstitue les liens Offer -> Guarantee pour Santé+ selon la description du document:
    - Formule 1: Module Soins
    - Formule 2: Module Soins + Module Hospitalisation et Transports
    - Formule 3: Module Soins + Module Optique
    - Formule 4: Module Soins + Module Dentaire
    - Formule 5: Module Soins + Module Hospitalisation et Transports + Module Optique + Module Dentaire
    """

    # Mapping conforme au tableau "Santé +"
    mapping = {
        "ref125_santeplus_f1": ["Module_Soins"],
        "ref125_santeplus_f2": ["Module_Soins", "Module_Hospitalisation_Transports"],
        "ref125_santeplus_f3": ["Module_Soins", "Module_Optique"],
        "ref125_santeplus_f4": ["Module_Soins", "Module_Dentaire"],
        "ref125_santeplus_f5": ["Module_Soins", "Module_Hospitalisation_Transports", "Module_Optique", "Module_Dentaire"],
    }
    for offer_id, gids in mapping.items():
        for gid in gids:
            yield (offer_id, gid)

