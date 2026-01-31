from __future__ import annotations

from pathlib import Path

from advisor_graph import InsuranceAdvisorGraph, Person, Regime, Structure
from parsers.ref125_bareme import iter_offer_guarantee_edges_for_ref125, parse_ref125_text


REF125_TXT = Path(
    "Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.txt"
)


def build_graph_from_ref125_txt() -> InsuranceAdvisorGraph:
    txt = REF125_TXT.read_text(encoding="utf-8")
    parsed = parse_ref125_text(txt)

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


def show_trace(g: InsuranceAdvisorGraph, person: Person) -> None:
    considered = []
    recommended = []
    for _, v, attrs in g.G.out_edges(person, data=True):
        if g.G.nodes[v].get("kind") != "offer":
            continue
        if attrs.get("rel") == "CONSIDERED":
            considered.append((v.price_rank, v.label, attrs.get("missing")))
        if attrs.get("rel") == "RECOMMENDED":
            recommended.append((v.price_rank, v.label, attrs.get("price_eur_per_month"), attrs.get("source")))

    considered.sort(key=lambda t: t[0])
    recommended.sort(key=lambda t: t[0])

    print("\n--- TRACE (Person -> Offer) ---")
    for rank, label, missing in considered:
        print(f"- CONSIDERED rank={rank}: {label} | missing={missing}")
    for rank, label, price, source in recommended:
        print(f"- RECOMMENDED rank={rank}: {label} | price={price} €/mois/famille | source={source}")


def run_scenario(title: str, needs: list[str]) -> None:
    print(f"\n====================\nSCENARIO: {title}\nneeds={needs}\n====================")

    g = build_graph_from_ref125_txt()

    # "Expérience concrète": un salarié en Alsace-Moselle, avec tarification "/famille".
    person = Person(person_id="p1", regime=Regime.ALSACE_MOSELLE, structure=Structure.FAMILLE)

    rec = g.recommend_min_price(person=person, needs=needs, product="SantePlus")
    if rec is None:
        print("❌ Aucune offre Santé+ ne couvre ces besoins (ou prix introuvable).")
        show_trace(g, person)
        return

    print(f"✅ Contrat recommandé: {rec.offer.label}")
    print(f"💰 Prix: {rec.price_eur_per_month} €/mois/famille")
    print(f"📖 Garanties (modules) fournis: {rec.provided_guarantees}")
    print(f"🧠 Explication algo: {rec.explanation}")
    print(f"🔎 Sources: {rec.sources}")

    show_trace(g, person)


if __name__ == "__main__":
    if not REF125_TXT.exists():
        raise SystemExit(
            "Ref125 .txt not found. Run:\n"
            "  python scripts/extract_pdf_text.py \"Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.pdf\""
        )

    # 1) Besoin dentaire: la formule la moins chère qui contient Dentaire est F4 (16€)
    run_scenario("Besoin Dentaire (prix minimal)", ["Module_Soins", "Module_Dentaire"])

    # 2) Besoin Optique: F3 (16€) est la première formule qui contient Optique
    run_scenario("Besoin Optique (prix minimal)", ["Module_Soins", "Module_Optique"])

    # 3) Besoin complet (tous modules): seule F5 couvre tout (25€)
    run_scenario(
        "Besoin complet (tous modules)",
        ["Module_Soins", "Module_Hospitalisation_Transports", "Module_Optique", "Module_Dentaire"],
    )

