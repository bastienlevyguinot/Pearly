#!/usr/bin/env python3
"""
Script pour nettoyer TOUTES les données de test de Supabase.
Garde uniquement la structure des tables.
"""

import os
import sys
from dotenv import load_dotenv

# Charger les variables d'environnement
load_dotenv()

from supabase import create_client

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
    print("❌ Variables SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY requises")
    sys.exit(1)

supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

# Tables à nettoyer (dans l'ordre pour respecter les contraintes de clés étrangères)
TABLES_TO_CLEAN = [
    "pipeline_jobs",
    "conversation_sessions", 
    "kg_edges",
    "kg_nodes",
    "decision_tree_nodes",
    "guarantees",
    "documents",
    "users",
    "organizations"
]

def clean_all_data():
    """Supprime toutes les données de toutes les tables"""
    print("🧹 NETTOYAGE DE TOUTES LES DONNÉES DE TEST")
    print("=" * 60)
    
    for table in TABLES_TO_CLEAN:
        try:
            # Compter avant
            count_before = len(supabase.table(table).select("id").execute().data or [])
            
            if count_before > 0:
                # Supprimer toutes les lignes
                supabase.table(table).delete().neq("id", "00000000-0000-0000-0000-000000000000").execute()
                print(f"   ✅ {table:30} : {count_before} lignes supprimées")
            else:
                print(f"   ⏭️  {table:30} : déjà vide")
                
        except Exception as e:
            print(f"   ❌ {table:30} : ERREUR - {e}")
    
    print("=" * 60)
    print("✅ Nettoyage terminé!")
    print("\n📋 Prochaines étapes:")
    print("   1. Uploadez vos documents dans Supabase Storage (bucket 'documents')")
    print("   2. L'interface admin détectera automatiquement les nouveaux fichiers")
    print("   3. Cliquez sur 'Analyser' pour lancer le pipeline sur chaque document")
    print("   4. Le Knowledge Graph et Decision Tree seront construits automatiquement")

def clean_storage():
    """Supprime tous les fichiers du bucket documents"""
    print("\n🗂️  NETTOYAGE DU STORAGE S3...")
    try:
        # Lister les fichiers
        files = supabase.storage.from_("documents").list()
        if files:
            for f in files:
                if f.get("name"):
                    supabase.storage.from_("documents").remove([f["name"]])
                    print(f"   🗑️  Supprimé: {f['name']}")
        print("   ✅ Storage nettoyé")
    except Exception as e:
        print(f"   ⚠️  Erreur storage (peut-être vide): {e}")

if __name__ == "__main__":
    confirm = input("⚠️  ATTENTION: Ceci va supprimer TOUTES les données. Continuer? (oui/non): ")
    if confirm.lower() == "oui":
        clean_all_data()
        clean_storage()
    else:
        print("❌ Annulé")
