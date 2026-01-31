"""
Script pour initialiser les tables KG et DT dans Supabase

Ce script utilise l'API REST pour créer les tables nécessaires.
IMPORTANT: Vous devez avoir la clé service_role (pas la clé anon)

Alternative: Exécutez directement le fichier scripts/create_kg_dt_tables.sql
dans le SQL Editor de la console Supabase.
"""

import os
import sys
from pathlib import Path
import requests

# Charger les variables d'environnement
from dotenv import load_dotenv
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")  # Clé service_role

if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
    print("❌ Variables SUPABASE_URL et SUPABASE_SERVICE_KEY requises")
    print("\nALTERNATIVE: Exécutez le script SQL directement dans Supabase:")
    print("1. Allez sur https://supabase.com/dashboard")
    print("2. Ouvrez votre projet")
    print("3. Allez dans 'SQL Editor'")
    print("4. Copiez le contenu de scripts/create_kg_dt_tables.sql")
    print("5. Exécutez le script")
    sys.exit(1)

# Lire le script SQL
sql_file = Path(__file__).parent / "create_kg_dt_tables.sql"
if not sql_file.exists():
    print(f"❌ Fichier SQL non trouvé: {sql_file}")
    sys.exit(1)

sql_content = sql_file.read_text()

# Exécuter le SQL via l'API REST
endpoint = f"{SUPABASE_URL}/rest/v1/rpc/sql"
headers = {
    "apikey": SUPABASE_SERVICE_KEY,
    "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
    "Content-Type": "application/json"
}

print("=" * 60)
print("  INITIALISATION DES TABLES KG & DT DANS SUPABASE")
print("=" * 60)

# Note: Cette méthode peut ne pas fonctionner car l'API REST ne permet pas
# l'exécution de DDL directement. Utilisez le SQL Editor à la place.

print("""
❗ Note: Les commandes CREATE TABLE doivent être exécutées via le SQL Editor.

Instructions:
1. Ouvrez la console Supabase: https://supabase.com/dashboard
2. Sélectionnez votre projet
3. Allez dans "SQL Editor" (icône base de données)
4. Créez une nouvelle requête
5. Collez le contenu de scripts/create_kg_dt_tables.sql
6. Cliquez sur "Run"

Le script créera les tables:
- kg_nodes (nœuds du Knowledge Graph)
- kg_edges (relations du Knowledge Graph)  
- decision_tree_nodes (nœuds de l'arbre de décision)

Avec leurs index et policies RLS.
""")

# Vérifier si les tables existent déjà
try:
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from src.infrastructure.database.supabase_client import db
    
    tables = ['kg_nodes', 'kg_edges', 'decision_tree_nodes']
    for table in tables:
        try:
            db.client.table(table).select('*').limit(1).execute()
            print(f"✅ Table {table} existe déjà")
        except Exception:
            print(f"❌ Table {table} n'existe pas - à créer")

except Exception as e:
    print(f"Erreur lors de la vérification: {e}")
