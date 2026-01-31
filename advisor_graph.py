from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

import networkx as nx


class Regime(str, Enum):
    ALSACE_MOSELLE = "Alsace-Moselle"
    HORS_ALSACE_MOSELLE = "Hors Alsace-Moselle"


class Structure(str, Enum):
    # Dans ton corpus, certains tarifs sont "/famille"; on garde Structure pour généraliser.
    FAMILLE = "Famille"
    ISOLE = "Isolé"
    UNIFORME = "Uniforme"
    ADULTE = "Adulte"
    ENFANT = "Enfant"


@dataclass(frozen=True, slots=True)
class Person:
    person_id: str
    regime: Regime
    structure: Structure


@dataclass(frozen=True, slots=True)
class Guarantee:
    guarantee_id: str
    label: str


@dataclass(frozen=True, slots=True)
class Offer:
    """
    Une offre/contrat (au sens du catalogue): ex "Santé+ Formule 4".
    """

    offer_id: str
    product: str
    label: str
    price_rank: int  # ordre de test (ou ordre logique dans le catalogue)


@dataclass(frozen=True, slots=True)
class PricingRule:
    """
    Règle tarifaire extraite du document.
    Pour rester simple: prix forfaitaire mensuel en euros.
    (On étendra ensuite à %SAB, TA/TB/TC, %PMSS, etc.)
    """

    rule_id: str
    offer_id: str
    regime: Optional[Regime]
    structure: Optional[Structure]
    price_eur_per_month: float
    source: str  # ex: "Ref125 p.1"


@dataclass(frozen=True, slots=True)
class Recommendation:
    offer: Offer
    price_eur_per_month: float
    provided_guarantees: list[str]
    explanation: str
    sources: list[str]

@dataclass(frozen=True, slots=True)
class FitRecommendation:
    """
    Recommandation "first-fit" (parcours en ordre croissant) sans nécessiter un prix.
    Utile quand on a les garanties (tableaux) mais pas encore les barèmes (OCR manquant).
    """

    offer: Offer
    provided_guarantees: list[str]
    explanation: str
    sources: list[str]


class InsuranceAdvisorGraph:
    """
    Graphe de connaissance:
    - Offer -> Guarantee (PROVIDES)
    - PricingRule comme nœud séparé (pour traçabilité source)

    Reco: on choisit l'offre au prix minimal qui couvre tous les besoins.
    """

    def __init__(self) -> None:
        self.G = nx.DiGraph()
        self._offers_by_id: dict[str, Offer] = {}
        self._persons_by_id: dict[str, Person] = {}

    def add_offer(self, offer: Offer) -> None:
        self._offers_by_id[offer.offer_id] = offer
        self.G.add_node(offer, kind="offer", data=offer)

    def add_person(self, person: Person) -> None:
        """
        Ajoute un nœud Person dans le graphe (utile pour matérialiser les relations).
        """
        self._persons_by_id[person.person_id] = person
        self.G.add_node(person, kind="person", data=person)

    def add_guarantee(self, g: Guarantee) -> None:
        self.G.add_node(g, kind="guarantee", data=g)

    def link_offer_guarantee(self, offer_id: str, guarantee: Guarantee) -> None:
        offer = self._offers_by_id[offer_id]
        # `coverage` et `source` peuvent être ajoutés ultérieurement via `set_edge_attributes`
        # ou en appelant directement `G.add_edge(...)` avec des attributs.
        self.G.add_edge(offer, guarantee, rel="PROVIDES")

    def link_offer_guarantee_with_coverage(
        self,
        offer_id: str,
        guarantee: Guarantee,
        coverage: str,
        source: Optional[str] = None,
    ) -> None:
        """
        Variante "rule-based": matérialise la règle de couverture sur l'arête Offer -> Guarantee.
        Exemple `coverage`: "300 % BR" ou "30€ /jour".

        Convention:
        - coverage == "-" => non couvert (on n'ajoute pas l'arête)
        """
        if coverage.strip() == "-":
            return
        offer = self._offers_by_id[offer_id]
        attrs: dict[str, object] = {"rel": "PROVIDES", "coverage": coverage}
        if source:
            attrs["source"] = source
        self.G.add_edge(offer, guarantee, **attrs)

    def add_pricing_rule(self, rule: PricingRule) -> None:
        self.G.add_node(rule, kind="pricing_rule", data=rule)

    def link_person_offer(
        self,
        person: Person,
        offer: Offer,
        rel: str,
        **attrs: object,
    ) -> None:
        """
        Enregistre explicitement une relation Person -> Offer dans le graphe.
        Exemples de `rel`:
        - CONSIDERED: offre testée, mais pas forcément retenue
        - RECOMMENDED: offre retenue
        """
        if person.person_id not in self._persons_by_id:
            self.add_person(person)
        self.G.add_edge(person, offer, rel=rel, **attrs)

    def offer_guarantees(self, offer: Offer) -> list[str]:
        provided: list[str] = []
        for n in self.G.neighbors(offer):
            if self.G.nodes[n].get("kind") != "guarantee":
                continue
            edge = self.G.edges[offer, n]
            # Si on stocke une règle sur l'arête, on ignore explicitement les non-couverts.
            cov = edge.get("coverage")
            if isinstance(cov, str) and cov.strip() == "-":
                continue
            g: Guarantee = self.G.nodes[n]["data"]
            provided.append(g.guarantee_id)
        return sorted(provided)

    def find_price(self, offer: Offer, person: Person) -> Optional[PricingRule]:
        # Simple scan (POC). Ensuite, indexation.
        for node, attrs in self.G.nodes(data=True):
            if attrs.get("kind") != "pricing_rule":
                continue
            rule: PricingRule = attrs["data"]
            if rule.offer_id != offer.offer_id:
                continue
            if rule.regime is not None and rule.regime != person.regime:
                continue
            if rule.structure is not None and rule.structure != person.structure:
                continue
            return rule
        return None

    def _sources_for_needs(self, offer: Offer, needs: list[str]) -> list[str]:
        sources: list[str] = []
        for n in self.G.neighbors(offer):
            if self.G.nodes[n].get("kind") != "guarantee":
                continue
            g: Guarantee = self.G.nodes[n]["data"]
            if g.guarantee_id not in needs:
                continue
            src = self.G.edges[offer, n].get("source")
            if isinstance(src, str) and src:
                sources.append(src)
        return sorted(set(sources))

    def recommend_first_fit(
        self,
        person: Person,
        needs: list[str],
        product: Optional[str] = None,
    ) -> Optional[FitRecommendation]:
        """
        Parcours "first-fit" (ordre price_rank) et s'arrête sur la première offre
        qui couvre tous les besoins. Ne dépend PAS des PricingRule.
        """

        offers = [
            attrs["data"]
            for _, attrs in self.G.nodes(data=True)
            if attrs.get("kind") == "offer" and (product is None or attrs["data"].product == product)
        ]
        offers.sort(key=lambda o: o.price_rank)

        tried: list[str] = []
        for offer in offers:
            provided = self.offer_guarantees(offer)
            missing = [n for n in needs if n not in provided]
            tried.append(f"{offer.label} missing={missing}")

            self.link_person_offer(
                person,
                offer,
                rel="CONSIDERED",
                needs=list(needs),
                missing=list(missing),
            )

            if missing:
                continue

            self.link_person_offer(
                person,
                offer,
                rel="RECOMMENDED",
                needs=list(needs),
                source=self._sources_for_needs(offer, needs),
            )

            return FitRecommendation(
                offer=offer,
                provided_guarantees=provided,
                explanation=(
                    f"Parcours en ordre croissant (price_rank): on teste et on s'arrête sur la première offre "
                    f"qui couvre tous les besoins {needs}. Offres testées: {tried}."
                ),
                sources=self._sources_for_needs(offer, needs),
            )

        return None

    def recommend_min_price(
        self,
        person: Person,
        needs: list[str],
        product: Optional[str] = None,
    ) -> Optional[Recommendation]:
        # 1) Liste des offres candidates
        offers = [
            attrs["data"]
            for _, attrs in self.G.nodes(data=True)
            if attrs.get("kind") == "offer" and (product is None or attrs["data"].product == product)
        ]
        offers.sort(key=lambda o: o.price_rank)

        # 2) Test "du moins cher au plus cher" (price_rank = ordre de test)
        tried: list[str] = []
        for offer in offers:
            provided = self.offer_guarantees(offer)
            missing = [n for n in needs if n not in provided]
            tried.append(f"{offer.label} missing={missing}")
            # On matérialise le parcours: la personne a "considéré" cette offre
            # avec une explication des besoins manquants.
            self.link_person_offer(
                person,
                offer,
                rel="CONSIDERED",
                needs=list(needs),
                missing=list(missing),
            )
            if missing:
                continue

            rule = self.find_price(offer, person)
            if rule is None:
                # On a les garanties mais pas le prix -> on conserve la trace
                self.link_person_offer(
                    person,
                    offer,
                    rel="REJECTED_NO_PRICE",
                    needs=list(needs),
                )
                continue

            # L'offre est retenue: on ajoute une arête explicite RECOMMENDED avec le tarif + source
            self.link_person_offer(
                person,
                offer,
                rel="RECOMMENDED",
                needs=list(needs),
                price_eur_per_month=rule.price_eur_per_month,
                source=rule.source,
            )

            return Recommendation(
                offer=offer,
                price_eur_per_month=rule.price_eur_per_month,
                provided_guarantees=provided,
                explanation=(
                    f"Parcours en prix croissant: on teste les offres dans l'ordre price_rank et on s'arrête "
                    f"sur la première qui couvre tous les besoins {needs}. "
                    f"Offres testées: {tried}."
                ),
                sources=[rule.source],
            )

        return None

