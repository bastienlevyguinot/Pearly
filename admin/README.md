# Pearly Server - Admin Platform

Plateforme d'administration pour le conseiller en assurance virtuelle.

## 🚀 Déploiement sur Railway

### 1. Créer un nouveau projet sur Railway

1. Connectez-vous à [Railway](https://railway.app)
2. Cliquez sur **New Project** → **Deploy from GitHub repo**
3. Sélectionnez ce repository et la branche `production`
4. Dans les paramètres du service, définissez:
   - **Root Directory**: `admin`
   - **Start Command**: `uvicorn app:app --host 0.0.0.0 --port $PORT`

### 2. Configurer les variables d'environnement

Dans l'onglet **Variables** de Railway, ajoutez:

```
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
GEMINI_API_KEY=your-gemini-api-key
```

### 3. Déployer

Railway détectera automatiquement le `Procfile` et déploiera l'application.

## 📋 Endpoints disponibles

| Endpoint | Description |
|----------|-------------|
| `GET /` | Dashboard HTML |
| `GET /health` | Health check |
| `GET /api/organizations` | Liste des organisations |
| `POST /api/chat` | Chat avec l'IA |
| `GET /api/organizations/{id}/stats` | Statistiques |
| `POST /api/organizations/{id}/rebuild-all` | Rebuild KG + DT |

## 🛠 Développement local

```bash
cd admin
pip install -r requirements.txt
cp .env.example .env
# Éditer .env avec vos clés

uvicorn app:app --reload --port 8080
```

## 📦 Structure

```
admin/
├── app.py              # Application FastAPI principale
├── requirements.txt    # Dépendances Python
├── Procfile           # Configuration Railway
├── railway.json       # Settings Railway
├── nixpacks.toml      # Build configuration (OCR support)
├── static/            # Assets statiques
└── templates/         # Templates HTML
```

## 🔧 Technologies

- **FastAPI** - Framework web async
- **Supabase** - Base de données PostgreSQL + Storage
- **Google Gemini** - LLM pour le chat
- **Tesseract** - OCR pour extraction de documents
