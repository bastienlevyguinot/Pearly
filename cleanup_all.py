#!/usr/bin/env python3
"""Script de nettoyage complet - Supprime tous les documents du S3 et de la DB"""

import os
import sys
from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

org_id = "c2b92003-705c-4a95-9ac6-a9dd3bb2be4c"

print("=== NETTOYAGE COMPLET ===")
print()

# 1. Lister les fichiers dans le bucket
print("1. Listage des fichiers dans le bucket...")
try:
    files = supabase.storage.from_('documents').list(org_id)
    print(f"   Trouvé {len(files)} fichiers dans le bucket")
    
    # Supprimer tous les fichiers
    if files:
        file_paths = [f"{org_id}/{f['name']}" for f in files]
        print(f"   Suppression de {len(file_paths)} fichiers...")
        result = supabase.storage.from_('documents').remove(file_paths)
        print(f"   ✅ Fichiers supprimés du Storage")
except Exception as e:
    print(f"   ⚠️ Erreur Storage: {e}")

# 2. Supprimer les garanties
print("\n2. Suppression des garanties...")
try:
    result = supabase.table("guarantees").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ Garanties supprimées")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 3. Supprimer les pipeline jobs
print("\n3. Suppression des pipeline jobs...")
try:
    result = supabase.table("pipeline_jobs").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ Pipeline jobs supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 4. Supprimer les KG edges
print("\n4. Suppression des KG edges...")
try:
    result = supabase.table("kg_edges").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ KG edges supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 5. Supprimer les KG nodes
print("\n5. Suppression des KG nodes...")
try:
    result = supabase.table("kg_nodes").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ KG nodes supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 6. Supprimer les decision tree nodes
print("\n6. Suppression des decision tree nodes...")
try:
    result = supabase.table("decision_tree_nodes").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ Decision tree nodes supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 7. Supprimer les documents
print("\n7. Suppression des documents...")
try:
    result = supabase.table("documents").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ Documents supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 8. Supprimer les session_logs
print("\n8. Suppression des session_logs...")
try:
    sessions = supabase.table("conversation_sessions").select("id").eq("organization_id", org_id).execute()
    for s in sessions.data:
        supabase.table("session_logs").delete().eq("session_id", s["id"]).execute()
    print(f"   ✅ Session logs supprimés")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

# 9. Supprimer les sessions de chat
print("\n9. Suppression des sessions de chat...")
try:
    result = supabase.table("conversation_sessions").delete().eq("organization_id", org_id).execute()
    print(f"   ✅ Sessions supprimées")
except Exception as e:
    print(f"   ⚠️ Erreur: {e}")

print("\n=== NETTOYAGE TERMINÉ ===")

# Vérification
print("\n=== VÉRIFICATION ===")
docs = supabase.table("documents").select("id").eq("organization_id", org_id).execute()
guarantees = supabase.table("guarantees").select("id").eq("organization_id", org_id).execute()
jobs = supabase.table("pipeline_jobs").select("id").eq("organization_id", org_id).execute()
kg_nodes = supabase.table("kg_nodes").select("id").eq("organization_id", org_id).execute()
dt_nodes = supabase.table("decision_tree_nodes").select("id").eq("organization_id", org_id).execute()
sessions = supabase.table("conversation_sessions").select("id").eq("organization_id", org_id).execute()

print(f"Documents restants: {len(docs.data)}")
print(f"Garanties restantes: {len(guarantees.data)}")
print(f"Pipeline jobs restants: {len(jobs.data)}")
print(f"KG nodes restants: {len(kg_nodes.data)}")
print(f"DT nodes restants: {len(dt_nodes.data)}")
print(f"Sessions restantes: {len(sessions.data)}")
