### Projet (version actuelle)

Cette version du repo contient le dossier **`evals/`**, qui permet de **mesurer automatiquement** la qualité des réponses d’un système IA (conseiller assurance), selon 4 leviers :

- **Validation numérique** (exact match) : chiffres critiques (tarifs, pourcentages, plafonds)
- **Similarité sémantique** : comparaison avec une réponse de référence (FAQ / ground truth)
- **LLM-as-a-judge** (optionnel) : un modèle juge la fidélité à la source
- **Traceability** : vérifier que les bons nœuds/règles ont été consultés via une trace/log

### Lancer une évaluation

```bash
python -m evals.run_evals --dataset evals/datasets/example_ref125.jsonl --out evals_report.json
```

Voir aussi `evals/README.md` pour le format du dataset et l’intégration du “judge”.

