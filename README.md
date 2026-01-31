# 🤖 Conseiller en Assurance Virtuelle - IA Insurance Advisor

Système d'intelligence artificielle pour la compréhension et l'interrogation de contrats d'assurance.

## 🎯 Vue d'ensemble

Ce projet implémente une architecture complète pour:

1. **Ingestion des contrats** - Extraction et structuration automatique des documents d'assurance
2. **Knowledge Graph** - Représentation des connaissances (garanties, exclusions, règles)
3. **Rule Engine** - Moteur de décision pour évaluer les couvertures
4. **Query Service** - Interface de questions/réponses en langage naturel

---

## 📁 Structure du projet

```
├── core/                    # Modules principaux
│   ├── models.py           # Modèles de données
│   ├── ingestion_pipeline.py   # Pipeline d'ingestion
│   ├── llm_extractor.py    # Extraction via LLM
│   ├── knowledge_graph.py  # Knowledge Graph
│   ├── rule_engine.py      # Moteur de règles
│   └── query_service.py    # Service Q&A
│
├── cli/                     # Outils en ligne de commande
│   ├── ingest.py           # CLI d'ingestion
│   └── ask.py              # CLI de questions
│
├── parsers/                 # Parseurs de documents spécifiques
│
├── Corpus_Offres-Produits_AGRICA/  # Documents sources
│
├── demo_full_flow.py       # Démonstration complète
└── requirements.txt
```

---

## 🚀 Installation

```bash
# Cloner le repo
git clone <repo-url>
cd Hack-In-Saclay---Conseiller-en-Assurance-virtuelle

# Installer les dépendances
pip install -r requirements.txt

# (Optionnel) Pour utiliser un LLM
export MISTRAL_API_KEY=your_api_key
# ou
export OPENAI_API_KEY=your_api_key
```

---

## 📖 Utilisation

### Démonstration rapide

```bash
# Lancer la démo complète du nouveau système
python demo_full_flow.py
```

### Ingestion de documents

```bash
# Ingérer un fichier
python -m cli.ingest path/to/contract.pdf --product "Santé+ CCN52" --insurer "AGRICA"

# Ingérer un dossier
python -m cli.ingest Corpus_Offres-Produits_AGRICA/ --recursive

# Avec extraction LLM
python -m cli.ingest contract.pdf --llm mistral --api-key $MISTRAL_API_KEY

# Sauvegarder le Knowledge Graph
python -m cli.ingest documents/ --output knowledge_graph.json
```

### Questions/Réponses

```bash
# Mode interactif
python -m cli.ask

# Question unique
python -m cli.ask "Suis-je couvert pour une hospitalisation ?"

# Avec KG pré-chargé
python -m cli.ask --kg knowledge_graph.json "Ma question..."
```

---

## 🏗️ Architecture

### Flux d'ingestion

```
PDF/Document
    ↓
[1. Text Extraction] → OCR / pypdf
    ↓
[2. LLM Extraction] → Clauses structurées (garanties, exclusions, conditions)
    ↓
[3. Validation] → Humaine ou automatique (selon confiance)
    ↓
[4. Rule Generation] → Règles de décision exécutables
    ↓
[5. KG Indexing] → Knowledge Graph
```

### Flux de question

```
Question utilisateur
    ↓
[1. Anonymisation] → Protection données personnelles
    ↓
[2. Intent Detection] → coverage_check, explanation, procedure...
    ↓
[3. Semantic Mapping] → Termes techniques
    ↓
[4. Rule Engine] → Évaluation des règles
    ↓
[5. LLM Explanation] → Réponse en langage naturel
    ↓
Réponse avec sources
```

---

## 🧩 Composants clés

### Pipeline d'ingestion

```python
from core.ingestion_pipeline import create_default_pipeline

pipeline = create_default_pipeline(
    llm_provider=my_llm,
    knowledge_graph=my_kg,
)

result = pipeline.run(
    file_path="contract.pdf",
    doc_type=DocumentType.CONDITIONS_GENERALES,
)
```

### Knowledge Graph

```python
from core.knowledge_graph import ContractKnowledgeGraph, build_insurance_ontology

kg = ContractKnowledgeGraph()
build_insurance_ontology(kg)

kg.add_contract(contract)
kg.add_guarantee(guarantee)
kg.save_to_json("kg.json")
```

### Rule Engine

```python
from core.rule_engine import InsuranceRuleEngine
from core.models import Claim

engine = InsuranceRuleEngine(knowledge_graph)

claim = Claim(risk_type="hospitalisation", cause="accident")
result = engine.evaluate_claim(claim, contract_id="my_contract")
print(result.decision)  # CoverageDecision.COVERED
```

### Query Service

```python
from core.query_service import create_query_service

service = create_query_service(kg, engine, llm)
response = service.ask("Suis-je couvert pour une hospitalisation ?")
print(response.answer_text)
```

---

## 🔧 Providers LLM

- `mistral` - Mistral AI API
- `openai` - OpenAI API  
- `ollama` - Modèles locaux
- `mock` - Pour tests

---

## 📊 Format des règles

```python
rule = DecisionRule(
    name="Hospitalisation couverte",
    conditions={
        "$or": [
            {"risk_type": {"$in": ["hospitalisation", "hôpital"]}},
        ]
    },
    outcome=CoverageDecision.COVERED,
    coverage_details={"amount": "100% BR"},
)
```

Opérateurs: `$eq`, `$ne`, `$in`, `$nin`, `$gt`, `$gte`, `$lt`, `$lte`, `$contains`, `$regex`, `$and`, `$or`, `$not`, `$exists`

---

## 📈 Démos existantes

```bash
# Nouvelle démo complète
python demo_full_flow.py

# Démo Ref125 (recommandation prix minimal)
python demo_ref125_santeplus.py

# Démo ODA
python demo_oda_experience.py
```

---

## 📝 Licence

MIT License - Projet Hack-In-Saclay
