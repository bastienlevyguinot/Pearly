from __future__ import annotations

from pathlib import Path

from advisor_graph import InsuranceAdvisorGraph, Person, Regime, Structure
from ingest.oda_into_advisor_graph import ingest_oda_tableau_garanties, load_parsed_oda_json


ODA_AM_JSON = Path("parsed/CCPMA santé ODA/82470 - ODA_Tableau de garanties_AM 2020.txt.json")
ODA_HAM_JSON = Path("parsed/CCPMA santé ODA/82471 - ODA_Tableau de garanties_HAM 2020.txt.json")


def find_guarantee_ids_by_keyword(g: InsuranceAdvisorGraph, keyword: str) -> list[str]:
    keyword = keyword.lower()
    hits: list[str] = []
    for node, attrs in g.G.nodes(data=True):
        if attrs.get("kind") != "guarantee":
            continue
        label = attrs["data"].label.lower()
        if keyword in label:
            hits.append(attrs["data"].guarantee_id)
    return hits


def run(regime: Regime) -> None:
    g = InsuranceAdvisorGraph()

    if regime == Regime.ALSACE_MOSELLE:
        parsed = load_parsed_oda_json(ODA_AM_JSON)
        product = "ODA_SANTE_2020_AM"
    else:
        parsed = load_parsed_oda_json(ODA_HAM_JSON)
        product = "ODA_SANTE_2020_HAM"

    ingest_oda_tableau_garanties(g, parsed=parsed, product=product)

    person = Person(person_id="p_oda", regime=regime, structure=Structure.FAMILLE)

    # Expérience concrète:
    # On veut une couverture "chambre particulière" (souvent '-' en Socle) et "médecines douces".
    # On prend le 1er match de chaque keyword (POC).
    chambre_ids = find_guarantee_ids_by_keyword(g, "Chambre particulière")
    med_douces_ids = find_guarantee_ids_by_keyword(g, "médecines douces")
    needs = [*(chambre_ids[:1]), *(med_douces_ids[:1])]

    print(f"\n=== ODA demo ({regime.value}) ===")
    print(f"needs (guarantee_ids)={needs}")
    if not needs:
        print("No needs found in parsed data for keywords; adjust keywords or inspect parsed JSON.")
        return

    rec = g.recommend_first_fit(person=person, needs=needs, product=product)
    if rec is None:
        print("❌ Aucun niveau ne couvre 100% des besoins (selon nos règles: cellule '-' => non couvert).")
        return

    print(f"✅ Niveau recommandé (premier qui couvre tout): {rec.offer.label}")
    print(f"📖 nb garanties fournies par ce niveau: {len(rec.provided_guarantees)}")
    print(f"🧠 Explication: {rec.explanation}")

    # Montrer le cheminement (CONSIDERED/RECOMMENDED)
    considered = []
    recommended = []
    for _, v, attrs in g.G.out_edges(person, data=True):
        if g.G.nodes[v].get("kind") != "offer":
            continue
        if attrs.get("rel") == "CONSIDERED":
            considered.append((v.price_rank, v.label, attrs.get("missing")))
        if attrs.get("rel") == "RECOMMENDED":
            recommended.append((v.price_rank, v.label, attrs.get("source")))
    considered.sort(key=lambda t: t[0])
    recommended.sort(key=lambda t: t[0])
    print(f"🧩 CONSIDERED: {considered}")
    print(f"🎯 RECOMMENDED: {recommended}")


if __name__ == "__main__":
    # Lancer sur AM et HAM
    if not ODA_AM_JSON.exists() or not ODA_HAM_JSON.exists():
        raise SystemExit(
            "Missing parsed JSON. Run:\n"
            "  python scripts/parse_all_txts.py Corpus_Offres-Produits_AGRICA --out-dir parsed\n"
        )

    run(Regime.ALSACE_MOSELLE)
    run(Regime.HORS_ALSACE_MOSELLE)

