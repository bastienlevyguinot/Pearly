from __future__ import annotations

from pathlib import Path

from advisor_graph import InsuranceAdvisorGraph, Person, Regime, Structure
from parsers.ref125_bareme import iter_offer_guarantee_edges_for_ref125, parse_ref125_text


# NOTE: Ici on met un extrait texte (issu du PDF Ref125) pour que la démo soit runnable
# même si tu n'as pas encore lancé l'extraction PDF->texte.
# Source doc: `Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.pdf`
REF125_TEXT_SNIPPET = """
Convention Collective Nationale de 1952 – Avenant 51

Frais de Santé** | Forfait hors Alsace-Moselle
Part employeur 64,50 € Part salariale 64,50 € Total 129 €
Forfait Alsace-Moselle
Part employeur 47 € Part salariale 47 € Total 94 €

Santé +  |
☐ Formule 1 | Module Soins. | Forfait 10 €/ mois /famille
☐ Formule 2 | Module Soins + Module Hospitalisation et Transports. | Forfait 16 €/ mois /famille
☐ Formule 3 | Module Soins + Module Optique. | Forfait 16 €/ mois /famille
☐ Formule 4 | Module Soins + Module Dentaire. | Forfait 16 €/ mois /famille
☐ Formule 5 | Module Soins + Module Hospitalisation et Transports + Module Optique + Module Dentaire. | Forfait 25 €/ mois /famille
"""

REF125_EXTRACTED_TXT_PATH = Path(
    "Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.txt"
)


def build_graph_from_ref125_text(ref_text: str) -> InsuranceAdvisorGraph:
    parsed = parse_ref125_text(ref_text)
    g = InsuranceAdvisorGraph()

    for guar in parsed.guarantees:
        g.add_guarantee(guar)

    for offer in parsed.offers:
        g.add_offer(offer)

    for rule in parsed.pricing_rules:
        g.add_pricing_rule(rule)

    # Liens offres -> garanties (Santé+)
    gid_by_id = {guar.guarantee_id: guar for guar in parsed.guarantees}
    for offer_id, gid in iter_offer_guarantee_edges_for_ref125(parsed):
        if gid in gid_by_id:
            g.link_offer_guarantee(offer_id, gid_by_id[gid])

    return g


if __name__ == "__main__":
    # Si l'extraction PDF->texte a été lancée, on préfère le .txt réel.
    ref_text = (
        REF125_EXTRACTED_TXT_PATH.read_text(encoding="utf-8")
        if REF125_EXTRACTED_TXT_PATH.exists()
        else REF125_TEXT_SNIPPET
    )
    g = build_graph_from_ref125_text(ref_text)

    # Cas d'usage: l'utilisateur veut un contrat optionnel Santé+ qui couvre du dentaire,
    # et on veut minimiser le prix: Formule 4 (16€) est meilleure que Formule 5 (25€).
    person = Person(person_id="p1", regime=Regime.ALSACE_MOSELLE, structure=Structure.FAMILLE)
    needs = ["Module_Soins", "Module_Dentaire"]

    rec = g.recommend_min_price(person=person, needs=needs, product="SantePlus")
    if rec is None:
        print("Aucune offre trouvée.")
    else:
        print(f"✅ Recommandation: {rec.offer.label}")
        print(f"💰 Prix: {rec.price_eur_per_month} €/mois/famille")
        print(f"📖 Garanties: {rec.provided_guarantees}")
        print(f"🧠 Explication: {rec.explanation}")
        print(f"🔎 Sources: {rec.sources}")

        # Montrer que les relations Person -> Offer ont bien été écrites dans le graphe
        considered = []
        recommended = []
        for _, v, attrs in g.G.out_edges(person, data=True):
            if g.G.nodes[v].get("kind") != "offer":
                continue
            if attrs.get("rel") == "CONSIDERED":
                considered.append((v.label, attrs.get("missing")))
            if attrs.get("rel") == "RECOMMENDED":
                recommended.append((v.label, attrs.get("price_eur_per_month"), attrs.get("source")))

        print(f"\n🧩 Offres considérées (avec manquants): {considered}")
        print(f"🎯 Offre recommandée (prix, source): {recommended}")

