# 🤖 AGRICA - Conseiller en Assurance Virtuelle v2

Système d'intelligence artificielle pour le traitement et l'interrogation de contrats d'assurance avec pipeline centralisé sur Supabase.

## 🎯 Vue d'ensemble

Ce projet implémente une architecture **API-first** avec un pipeline complet de traitement des documents d'assurance:

1. **Upload** → **OCR** → **Extraction IA** → **Validation Humaine** → **Knowledge Graph** → **Arbre de Décision**

Tout est centralisé sur **Supabase** (PostgreSQL + Row Level Security).

---

## ✨ Fonctionnalités principales

### Pipeline de traitement
- 📄 **OCR intelligent** (pypdf natif + Tesseract fallback)
- 🧠 **Extraction IA** des garanties via Gemini/OpenAI
- ⚠️ **Détection des informations manquantes** (gaps)
- 👤 **Validation humaine** pour les cas incertains
- 🕸️ **Knowledge Graph** automatique
- 🌳 **Arbre de décision** pour guider les conversations

### API REST unifiée (`/api/`)
- `POST /api/pipeline/upload` - Upload et traitement complet
- `GET /api/pipeline/status/{job_id}` - Statut d'un job
- `GET /api/pipeline/human-review` - Éléments à valider
- `POST /api/pipeline/validate-guarantee` - Valider une garantie
- `POST /api/pipeline/complete-gap` - Compléter une info manquante
- `GET /api/kg/export` - Exporter le Knowledge Graph
- `GET /api/dt/navigate` - Naviguer dans l'arbre de décision

---

## 📁 Structure du projet

```
├── src/
│   ├── api/
│   │   └── pipeline_api.py       # API REST unifiée
│   │
│   ├── config.py                 # Configuration centralisée
│   │
│   ├── core/
│   │   └── services/
│   │       ├── ocr_service.py          # Extraction de texte
│   │       ├── ai_extraction_service.py # Extraction IA
│   │       ├── kg_builder_service.py   # Construction KG
│   │       ├── decision_tree_service.py # Construction arbre
│   │       └── pipeline_service.py     # Orchestration
│   │
│   └── infrastructure/
│       └── database/
│           └── supabase_client.py  # Client Supabase complet
│
├── Corpus_Offres-Produits_AGRICA/  # Documents sources
├── supabase_schema_v2.sql         # Schéma base de données
├── requirements.txt
└── .env.example
```

---

## 🚀 Installation

### 1. Cloner et installer

```bash
git clone <repo-url>
cd Hack-In-Saclay---Conseiller-en-Assurance-virtuelle

# Créer un environnement virtuel
python -m venv venv
source venv/bin/activate  # Linux/Mac
# ou: venv\Scripts\activate  # Windows

# Installer les dépendances
pip install -r requirements.txt

# Installer Tesseract (pour OCR fallback)
# macOS:
brew install tesseract tesseract-lang

# Ubuntu/Debian:
# sudo apt-get install tesseract-ocr tesseract-ocr-fra
```

### 2. Configuration

```bash
# Copier le fichier d'exemple
cp .env.example .env

# Éditer avec vos clés
nano .env
```

Variables requises:
```env
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_SERVICE_KEY=your-service-key
GEMINI_API_KEY=your-gemini-api-key
```

### 3. Base de données (Supabase)

1. Créer un projet sur [supabase.com](https://supabase.com)
2. Aller dans l'éditeur SQL
3. Copier et exécuter le contenu de `supabase_schema_v2.sql`

---

## 🏃 Lancement

```bash
# Démarrer l'API
python -m src.api.pipeline_api

# Ou avec uvicorn directement
uvicorn src.api.pipeline_api:app --reload --port 8000
```

L'API est disponible sur http://localhost:8000

- Documentation Swagger: http://localhost:8000/docs
- Health check: http://localhost:8000/health

---

## 📡 Utilisation de l'API

### 1. Upload d'un document

```bash
curl -X POST http://localhost:8000/api/pipeline/upload \
  -F "file=@mon_document.pdf" \
  -F "product_name=CCN 52 Santé" \
  -F "document_type=CG"
```

**Réponse si validation humaine nécessaire:**
```json
{
  "success": true,
  "stage": "human_review",
  "status": "pending_review",
  "job_id": "abc123",
  "document_id": "def456",
  "confidence": 0.72,
  "guarantees_created": 15,
  "gaps_detected": 3,
  "pending_actions": [...],
  "information_gaps": [
    {
      "field_name": "plafond_optique",
      "question_for_human": "Quel est le plafond annuel pour les montures ?",
      "severity": "high"
    }
  ]
}
```

### 2. Récupérer les éléments à valider

```bash
curl http://localhost:8000/api/pipeline/human-review
```

### 3. Valider une garantie

```bash
curl -X POST http://localhost:8000/api/pipeline/validate-guarantee \
  -H "Content-Type: application/json" \
  -d '{
    "guarantee_id": "xxx",
    "corrections": {"amount": "150€"},
    "notes": "Corrigé d'après le tableau page 5"
  }'
```

### 4. Compléter une information manquante

```bash
curl -X POST http://localhost:8000/api/pipeline/complete-gap \
  -H "Content-Type: application/json" \
  -d '{
    "gap_id": "xxx",
    "provided_value": "200€ par an",
    "notes": "Confirmé avec l'assureur"
  }'
```

### 5. Continuer après validation

```bash
curl -X POST http://localhost:8000/api/pipeline/continue \
  -H "Content-Type: application/json" \
  -d '{"document_id": "def456"}'
```

### 6. Naviguer dans l'arbre de décision

```bash
curl "http://localhost:8000/api/dt/navigate?node_label=categories"
```

### 7. Exporter le Knowledge Graph

```bash
curl http://localhost:8000/api/kg/export
```

---

## 🗄️ Schéma de base de données

### Tables principales

| Table | Description |
|-------|-------------|
| `organizations` | Multi-tenant |
| `users` | Utilisateurs avec rôles |
| `documents` | Documents uploadés avec statut pipeline |
| `guarantees` | Garanties extraites |
| `exclusions` | Exclusions extraites |
| `information_gaps` | Informations manquantes à compléter |
| `kg_nodes` | Nœuds du Knowledge Graph |
| `kg_edges` | Relations du Knowledge Graph |
| `decision_tree_nodes` | Nœuds de l'arbre de décision |
| `pipeline_jobs` | Jobs de traitement |

### Statuts du pipeline

```
pending → ocr_processing → ocr_completed → ai_processing → 
ai_completed → human_review → validated → kg_processing → completed
```

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                       API REST                               │
│                   (FastAPI + Pydantic)                       │
└────────────────────────┬────────────────────────────────────┘
                         │
┌────────────────────────▼────────────────────────────────────┐
│                   Pipeline Service                           │
│              (Orchestration du workflow)                     │
└────────────────────────┬────────────────────────────────────┘
                         │
        ┌────────────────┼────────────────┐
        │                │                │
        ▼                ▼                ▼
┌───────────────┐ ┌───────────────┐ ┌───────────────┐
│  OCR Service  │ │ AI Extraction │ │  KG Builder   │
│ (pypdf+OCR)   │ │   (Gemini)    │ │ (Graphe)      │
└───────────────┘ └───────────────┘ └───────────────┘
                                            │
                         ┌──────────────────┘
                         ▼
               ┌───────────────────┐
               │ Decision Tree     │
               │   Builder         │
               └───────────────────┘
                         │
                         ▼
               ┌───────────────────┐
               │     Supabase      │
               │   (PostgreSQL)    │
               │                   │
               │ • Documents       │
               │ • Guarantees      │
               │ • KG Nodes/Edges  │
               │ • DT Nodes        │
               │ • Info Gaps       │
               │ • Pipeline Jobs   │
               └───────────────────┘
```

---

## 🔐 Sécurité

- **Row Level Security (RLS)** sur toutes les tables
- Isolation par `organization_id`
- 4 rôles: `assure`, `assureur`, `admin`, `super_admin`
- JWT via Supabase Auth

---

## 📝 Licence

MIT License

---

## 🤝 Contribuer

1. Fork le projet
2. Créer une branche (`git checkout -b feature/amazing-feature`)
3. Commit (`git commit -m 'Add amazing feature'`)
4. Push (`git push origin feature/amazing-feature`)
5. Ouvrir une Pull Request
