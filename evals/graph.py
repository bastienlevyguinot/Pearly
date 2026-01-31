# Modélisation d'un document d'assurance via un "graphe de parcours".
#
# Nuance importante (objectif prix minimal):
# - Les CONTRATS sont des nœuds reliés entre eux (Socle -> Intermédiaire -> Supérieur)
#   : c'est un chemin de "montée en gamme".
# - Les GARANTIES (détails) sont branchées sur les contrats qui les proposent.
# - L'utilisateur "marche" sur le chemin, en partant du moins cher.
#   Il s'arrête dès que le contrat courant couvre tous ses besoins -> prix minimal.

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

import networkx as nx


class CoverageLevel(str, Enum):
    SOCLE = "Socle"
    INTERMEDIAIRE = "Intermédiaire"
    SUPERIEUR = "Supérieur"


class Regime(str, Enum):
    ALSACE_MOSELLE = "Alsace-Moselle"
    HORS_ALSACE_MOSELLE = "Hors Alsace-Moselle"


class Structure(str, Enum):
    UNIFORME = "Uniforme"
    ISOLE = "Isolé"
    FAMILLE = "Famille"
    ADULTE = "Adulte"
    ENFANT = "Enfant"


@dataclass(frozen=True, slots=True)
class Person:
    person_id: str
    name: str
    regime: Regime
    structure: Structure


@dataclass(frozen=True, slots=True)
class ContractTier:
    """
    Un contrat/niveau dans le catalogue, utilisé comme "étape" dans le cheminement.
    """

    tier_id: str
    level: CoverageLevel
    price_rank: int  # ordre croissant: 1=moins cher


@dataclass(frozen=True, slots=True)
class TariffRule:
    """
    Une règle tarifaire extraite d'un document (tableau).
    """

    rule_id: str
    regime: Regime
    level: CoverageLevel
    structure: Structure
    price: float
    unit: str = "% PMSS"

@dataclass(frozen=True, slots=True)
class Guarantee:
    guarantee_id: str
    label: str


@dataclass(frozen=True, slots=True)
class FitResult:
    person: Person
    chosen_tier: ContractTier
    price: float
    unit: str
    path: list[CoverageLevel]
    provided_guarantees: list[str]
    explanation: str


class InsuranceTraversalGraph:
    """
    Graphe orienté:
    - ContractTier -> ContractTier (UPGRADE) : chemin de montée en gamme
    - ContractTier -> Guarantee (PROVIDES) : garanties fournies à ce niveau
    - TariffRule : connaissance tarifaire issue du document
    """

    def __init__(self) -> None:
        self.G = nx.DiGraph()
        self._catalog_by_level: dict[CoverageLevel, ContractTier] = {}

    def add_person(self, person: Person) -> None:
        self.G.add_node(person, kind="person", data=person)

    def add_contract_tier(self, tier: ContractTier) -> None:
        self.G.add_node(tier, kind="contract_tier", data=tier)
        self._catalog_by_level[tier.level] = tier

    def link_upgrade(self, from_level: CoverageLevel, to_level: CoverageLevel) -> None:
        from_tier = self._catalog_by_level[from_level]
        to_tier = self._catalog_by_level[to_level]
        self.G.add_edge(from_tier, to_tier, rel="UPGRADE")

    def add_tariff_rule(self, rule: TariffRule) -> None:
        self.G.add_node(rule, kind="tariff_rule", data=rule)

    def add_guarantee(self, guarantee: Guarantee) -> None:
        self.G.add_node(guarantee, kind="guarantee", data=guarantee)

    def link_tier_guarantee(self, tier_level: CoverageLevel, guarantee: Guarantee) -> None:
        tier = self._catalog_by_level[tier_level]
        self.G.add_edge(tier, guarantee, rel="PROVIDES")

    def find_tariff_rule(self, person: Person, level: CoverageLevel) -> Optional[TariffRule]:
        # Simple scan (ok pour un POC). On peut indexer ensuite.
        for node, attrs in self.G.nodes(data=True):
            if attrs.get("kind") != "tariff_rule":
                continue
            rule: TariffRule = attrs["data"]
            if (
                rule.regime == person.regime
                and rule.level == level
                and rule.structure == person.structure
            ):
                return rule
        return None

    def provided_guarantees(self, level: CoverageLevel) -> list[str]:
        tier = self._catalog_by_level[level]
        provided: list[str] = []
        for n in self.G.neighbors(tier):
            attrs = self.G.nodes[n]
            if attrs.get("kind") != "guarantee":
                continue
            g: Guarantee = attrs["data"]
            provided.append(g.guarantee_id)
        return sorted(provided)

    def explain_price(self, person: Person, level: CoverageLevel) -> str:
        rule = self.find_tariff_rule(person, level)
        if not rule:
            return (
                "Information non trouvée dans le graphe: "
                f"regime={person.regime.value}, "
                f"niveau={level.value}, "
                f"structure={person.structure.value}."
            )

        return (
            f"Tarif: {rule.price}{rule.unit} "
            f"pour {level.value} / {person.structure.value} "
            f"en {person.regime.value}."
        )

    def find_best_fit(
        self,
        person: Person,
        user_needs: list[str],
        start_level: CoverageLevel = CoverageLevel.SOCLE,
    ) -> Optional[FitResult]:
        """
        Parcours le chemin de contrats (du moins cher au plus cher) et s'arrête
        au premier niveau qui couvre tous les besoins.
        => garantit le prix le plus bas (car on n'avance jamais "plus loin" que nécessaire).
        """
        current = self._catalog_by_level[start_level]
        path: list[CoverageLevel] = []

        while True:
            path.append(current.level)
            provided = self.provided_guarantees(current.level)
            missing = [need for need in user_needs if need not in provided]

            if not missing:
                rule = self.find_tariff_rule(person, current.level)
                if not rule:
                    return None

                return FitResult(
                    person=person,
                    chosen_tier=current,
                    price=rule.price,
                    unit=rule.unit,
                    path=path,
                    provided_guarantees=provided,
                    explanation=(
                        f"On démarre au {start_level.value} (le moins cher) et on monte uniquement si nécessaire. "
                        f"Ici, {current.level.value} est le premier niveau qui couvre tous les besoins {user_needs}."
                    ),
                )

            # Prochaine étape dans le chemin: suivre UPGRADE si elle existe
            next_tiers = [
                n
                for n in self.G.neighbors(current)
                if self.G.nodes[n].get("kind") == "contract_tier"
                and self.G.edges[current, n].get("rel") == "UPGRADE"
            ]
            if not next_tiers:
                return None
            current = next_tiers[0]


def seed_tariffs_alsace_moselle(graph: InsuranceTraversalGraph) -> None:
    # Données extraites du document 82469 pour Alsace-Moselle (exemple)
    data_am = [
        (CoverageLevel.SOCLE, Structure.UNIFORME, 0.79),
        (CoverageLevel.INTERMEDIAIRE, Structure.UNIFORME, 2.18),
        (CoverageLevel.SUPERIEUR, Structure.UNIFORME, 3.08),
        (CoverageLevel.SOCLE, Structure.ISOLE, 0.39),
        (CoverageLevel.INTERMEDIAIRE, Structure.ISOLE, 1.16),
        (CoverageLevel.SUPERIEUR, Structure.ISOLE, 1.59),
        (CoverageLevel.SOCLE, Structure.FAMILLE, 0.92),
        (CoverageLevel.INTERMEDIAIRE, Structure.FAMILLE, 2.57),
        (CoverageLevel.SUPERIEUR, Structure.FAMILLE, 3.48),
        (CoverageLevel.SOCLE, Structure.ADULTE, 0.39),
        (CoverageLevel.INTERMEDIAIRE, Structure.ADULTE, 1.16),
        (CoverageLevel.SUPERIEUR, Structure.ADULTE, 1.59),
        (CoverageLevel.SOCLE, Structure.ENFANT, 0.27),
        (CoverageLevel.INTERMEDIAIRE, Structure.ENFANT, 0.64),
        (CoverageLevel.SUPERIEUR, Structure.ENFANT, 0.87),
    ]

    for i, (lvl, struct, price) in enumerate(data_am, start=1):
        graph.add_tariff_rule(
            TariffRule(
                rule_id=f"tariff_am_{i}",
                regime=Regime.ALSACE_MOSELLE,
                level=lvl,
                structure=struct,
                price=price,
                unit="% PMSS",
            )
        )

def seed_catalog(graph: InsuranceTraversalGraph) -> None:
    # Nœuds contrats (chemin de progression)
    graph.add_contract_tier(ContractTier(tier_id="tier_socle", level=CoverageLevel.SOCLE, price_rank=1))
    graph.add_contract_tier(ContractTier(tier_id="tier_intermediaire", level=CoverageLevel.INTERMEDIAIRE, price_rank=2))
    graph.add_contract_tier(ContractTier(tier_id="tier_superieur", level=CoverageLevel.SUPERIEUR, price_rank=3))

    # Chemin de montée en gamme
    graph.link_upgrade(CoverageLevel.SOCLE, CoverageLevel.INTERMEDIAIRE)
    graph.link_upgrade(CoverageLevel.INTERMEDIAIRE, CoverageLevel.SUPERIEUR)

    # Garanties branchées sur les contrats (exemple)
    hospitalisation = Guarantee(guarantee_id="Hospitalisation_Base", label="Hospitalisation (base)")
    dentaire = Guarantee(guarantee_id="Dentaire_Renforcé", label="Dentaire (renforcé)")
    medecines = Guarantee(guarantee_id="Médecines_Douces", label="Médecines douces")
    chambre = Guarantee(guarantee_id="Chambre_Particulière", label="Chambre particulière")

    for g in (hospitalisation, dentaire, medecines, chambre):
        graph.add_guarantee(g)

    # Socle
    graph.link_tier_guarantee(CoverageLevel.SOCLE, hospitalisation)
    # Intermédiaire
    graph.link_tier_guarantee(CoverageLevel.INTERMEDIAIRE, hospitalisation)
    graph.link_tier_guarantee(CoverageLevel.INTERMEDIAIRE, dentaire)
    # Supérieur
    graph.link_tier_guarantee(CoverageLevel.SUPERIEUR, hospitalisation)
    graph.link_tier_guarantee(CoverageLevel.SUPERIEUR, dentaire)
    graph.link_tier_guarantee(CoverageLevel.SUPERIEUR, medecines)
    graph.link_tier_guarantee(CoverageLevel.SUPERIEUR, chambre)


if __name__ == "__main__":
    kg = InsuranceTraversalGraph()
    seed_catalog(kg)
    seed_tariffs_alsace_moselle(kg)  # tarifs du document (extrait AM)

    # Exemple: l'utilisateur "marche" sur le chemin et s'arrête au premier contrat
    # qui couvre ses besoins (=> prix minimal).
    person = Person(
        person_id="p1",
        name="Utilisateur",
        regime=Regime.ALSACE_MOSELLE,
        structure=Structure.FAMILLE,
    )
    kg.add_person(person)

    user_needs = ["Hospitalisation_Base", "Dentaire_Renforcé"]
    res = kg.find_best_fit(person, user_needs=user_needs, start_level=CoverageLevel.SOCLE)

    if res is None:
        print("Fin du graphe atteinte: aucun contrat ne couvre 100% des besoins.")
    else:
        print(f"Chemin parcouru: {[lvl.value for lvl in res.path]}")
        print(f"✅ Contrat minimum qui couvre tout: {res.chosen_tier.level.value}")
        print(f"💰 Prix: {res.price}{res.unit}")
        print(f"📖 Garanties: {res.provided_guarantees}")
        print(f"🧠 Explication: {res.explanation}")
        print(kg.explain_price(person, res.chosen_tier.level))