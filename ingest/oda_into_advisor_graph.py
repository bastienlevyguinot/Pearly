from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from advisor_graph import Guarantee, InsuranceAdvisorGraph, Offer


RegimeLabel = Literal["ALSACE_MOSELLE", "HORS_ALSACE_MOSELLE"]


def _slugify(s: str) -> str:
    s = s.strip().lower()
    s = s.replace("’", "'")
    s = re.sub(r"[^a-z0-9àâçéèêëîïôûùüÿ]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    # éviter les IDs trop longs
    return s[:120] if len(s) > 120 else s


@dataclass(frozen=True)
class OdaRow:
    label: str
    socle: str
    intermediaire: str
    superieur: str


@dataclass(frozen=True)
class OdaParsed:
    regime: RegimeLabel
    rows: list[OdaRow]
    source_txt: str


def load_parsed_oda_json(path: Path) -> OdaParsed:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("doc_type") != "ODA_TABLEAU_GARANTIES_2020":
        raise ValueError(f"Not an ODA tableau garanties JSON: {path}")
    rows = [OdaRow(**r) for r in data["rows"]]
    return OdaParsed(regime=data["regime"], rows=rows, source_txt=data.get("source_txt", str(path)))


def ingest_oda_tableau_garanties(
    graph: InsuranceAdvisorGraph,
    parsed: OdaParsed,
    product: str,
) -> None:
    """
    Transforme un tableau ODA en règles "advisor_graph":
    - 3 Offers (Socle/Intermédiaire/Supérieur) avec price_rank 1..3
    - une Guarantee par ligne
    - des arêtes Offer->Guarantee avec attribute coverage=<valeur> quand la valeur n'est pas '-'
    """

    offers = [
        Offer(offer_id=f"{product}_socle", product=product, label=f"{product} - Socle", price_rank=1),
        Offer(offer_id=f"{product}_intermediaire", product=product, label=f"{product} - Intermédiaire", price_rank=2),
        Offer(offer_id=f"{product}_superieur", product=product, label=f"{product} - Supérieur", price_rank=3),
    ]
    for o in offers:
        graph.add_offer(o)

    source = f"ODA Tableau garanties 2020 ({parsed.regime}) | {Path(parsed.source_txt).name}"

    for row in parsed.rows:
        gid = f"oda_{_slugify(row.label)}"
        guar = Guarantee(guarantee_id=gid, label=row.label)
        graph.add_guarantee(guar)

        graph.link_offer_guarantee_with_coverage(offers[0].offer_id, guar, coverage=row.socle, source=source)
        graph.link_offer_guarantee_with_coverage(offers[1].offer_id, guar, coverage=row.intermediaire, source=source)
        graph.link_offer_guarantee_with_coverage(offers[2].offer_id, guar, coverage=row.superieur, source=source)

