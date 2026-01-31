### Objectif

Construire un **conseiller virtuel** qui transforme un corpus de documents d’assurance (barèmes, notices, conditions générales, tableaux de garanties) en une **base de connaissance** permettant de:

- **recommander** l’offre/contrat **au prix minimal** qui couvre des besoins (garanties/modules)
- **expliquer** le raisonnement (quels contrats ont été testés, pourquoi ils échouent, où se trouve la règle dans le doc)

Le dossier de travail est `Corpus_Offres-Produits_AGRICA/`.

### Pourquoi un graphe ?

Le graphe sert à stocker explicitement les relations:

- `Offer -> Guarantee` (PROVIDES)
- `PricingRule` (tarifs) avec contexte (régime, structure) et **source documentaire**

Ensuite, l’algorithme “prix minimal” devient un parcours “du moins cher au plus cher” en interrogeant le graphe.

### Installer les dépendances

```bash
python -m pip install -r requirements.txt
```

### Démo (sur Ref125)

Une démo runnable existe déjà (avec un extrait texte intégré du PDF Ref125):

```bash
python demo_ref125_santeplus.py
```

Elle recommande la **Formule Santé+ la moins chère** qui couvre les besoins demandés (ex: dentaire).

Source PDF: `Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.pdf`

### Extraire un PDF en texte (pour ingestion réelle)

Pour ingérer “vraiment” le corpus, on commence par extraire chaque PDF en `.txt`:

```bash
python scripts/extract_pdf_text.py "Corpus_Offres-Produits_AGRICA/CCN52/202201_BAREME_CCN 52_PREV SANTE RETRAITE SUPPL_Ref125.pdf"
```

Ça crée un fichier `.txt` à côté du PDF (avec des séparateurs `--- PAGE n ---`).

### Étendre au problème général

Les prochaines étapes typiques:

- ajouter des parseurs pour les **tableaux de garanties** (ex: ODA AM/HAM) et relier ces garanties aux offres
- ajouter les **exclusions / conditions / plafonds** comme nœuds et relations (ex: `EXCLUDES`, `REQUIRES`, `LIMITED_BY`)
- généraliser `PricingRule` (forfait €, %SAB, TA/TB/TC, %PMSS, etc.)
- produire des réponses avec des **citations** (page + extrait du texte source)

