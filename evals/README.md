### Objectif

Le dossier `evals/` contient le code pour **mesurer automatiquement** la qualité des réponses de ton IA, selon 4 leviers:

- **Validation numérique (exact match)**: chiffres critiques (tarifs, pourcentages, plafonds)
- **Similarité sémantique**: comparaison à une réponse de référence (FAQ / ground truth)
- **LLM-as-a-judge (optionnel)**: un LLM “juge” la fidélité à la source
- **Traceability**: vérifier que les bons nœuds/règles ont été consultés (logs/trace)

### Lancer une évaluation

Exemple sur un mini dataset Ref125:

```bash
python -m evals.run_evals --dataset evals/datasets/example_ref125.jsonl --out evals_report.json
```

### Format dataset (JSONL)

Chaque ligne = un objet JSON:

- `case_id` (str)
- `question` (str)
- `answer` (str)
- `reference_answer` (str, optionnel)
- `expected_numbers` (list[float], optionnel)
- `expected_nodes` (list[str], optionnel)
- `trace` (dict, optionnel) ex: `{"consulted_nodes":[...]}`
- `source` (dict, optionnel) ex: infos doc / ids

### Intégration “LLM-as-a-judge”

Le fichier `evals/metrics/judge.py` est un **placeholder**.
Branche ton code existant (appel au modèle juge) et retourne un `MetricResult` avec un score 0..1.

