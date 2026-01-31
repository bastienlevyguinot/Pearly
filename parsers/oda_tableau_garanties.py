from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Optional


RegimeLabel = Literal["ALSACE_MOSELLE", "HORS_ALSACE_MOSELLE"]


@dataclass(frozen=True)
class GuaranteeRow:
    label: str
    socle: str
    intermediaire: str
    superieur: str


@dataclass(frozen=True)
class OdaGarantiesParsed:
    doc_type: str
    regime: RegimeLabel
    rows: list[GuaranteeRow]


_VALUE_RE = re.compile(
    r"(?:(?:\d{1,3}\s*%?\s*(?:BR|FR))|(?:\d+(?:,[0-9]+)?\s*€(?:\s*/\s*[\wàâçéèêëîïôûùüÿ-]+)?)|-)",
    flags=re.IGNORECASE,
)


def _guess_regime(text: str) -> Optional[RegimeLabel]:
    t = text.lower()
    if "alsace-moselle" in t and "hors" not in t.split("alsace-moselle")[0][-10:]:
        # Heuristique simple: titre "ALSACE-MOSELLE"
        if "tableau des garanties sante 2020" in t and "hors" not in t[:200]:
            return "ALSACE_MOSELLE"
    if "hors" in t and "alsace-moselle" in t:
        # souvent "HORS ALSACE-MOSELLE"
        if "tableau des garanties sante 2020 hors" in t:
            return "HORS_ALSACE_MOSELLE"
    # fallback: chercher dans les 300 premiers chars
    head = t[:400]
    if "hors" in head and "alsace-moselle" in head:
        return "HORS_ALSACE_MOSELLE"
    if "alsace-moselle" in head:
        return "ALSACE_MOSELLE"
    return None


def parse_oda_tableau_garanties_text(text: str) -> Optional[OdaGarantiesParsed]:
    """
    Parse (POC) des fichiers:
    - 82470 - ODA_Tableau de garanties_AM 2020.txt
    - 82471 - ODA_Tableau de garanties_HAM 2020.txt

    Objectif minimal: extraire des lignes de tableau sous la forme:
      <libellé> <base> <socle> <intermédiaire> <supérieur>
    et retenir les 3 dernières colonnes (Socle/Intermédiaire/Supérieur).

    IMPORTANT: c'est un parseur heuristique, utile pour bootstraper le graphe.
    """

    regime = _guess_regime(text)
    if regime is None:
        return None

    # On se limite grossièrement à partir de "NATURE DES RISQUES" (début tableau),
    # sinon on capte trop de texte narratif.
    start = text.find("NATURE DES RISQUES")
    table_text = text[start:] if start != -1 else text

    rows: list[GuaranteeRow] = []
    for raw_line in table_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("--- PAGE"):
            continue

        # extraire les "valeurs" (BR/FR, €..., ou '-')
        matches = list(_VALUE_RE.finditer(line))
        if len(matches) < 3:
            continue

        # On prend les 3 dernières valeurs comme Socle/Intermédiaire/Supérieur
        last3 = matches[-3:]
        socle = last3[0].group(0).strip().replace("  ", " ")
        inter = last3[1].group(0).strip().replace("  ", " ")
        sup = last3[2].group(0).strip().replace("  ", " ")

        label = line[: last3[0].start()].strip(" -:\t")
        # Filtre anti-bruit: éviter les lignes trop courtes ou purement techniques
        if len(label) < 4:
            continue

        rows.append(GuaranteeRow(label=label, socle=socle, intermediaire=inter, superieur=sup))

    if not rows:
        return None

    return OdaGarantiesParsed(doc_type="ODA_TABLEAU_GARANTIES_2020", regime=regime, rows=rows)

