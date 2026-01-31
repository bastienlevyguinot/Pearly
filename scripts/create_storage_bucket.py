#!/usr/bin/env python3
"""Script pour créer le bucket Supabase Storage"""
import os
from dotenv import load_dotenv
from supabase import create_client
load_dotenv()

supabase = create_client(os.getenv('SUPABASE_URL'), os.getenv('SUPABASE_SERVICE_ROLE_KEY'))

# Lister les buckets existants
try:
    buckets = supabase.storage.list_buckets()
    print('📦 Buckets existants:')
    for b in buckets:
        print(f'   - {b.name} (public: {b.public})')
    if not buckets:
        print('   (aucun bucket)')
except Exception as e:
    print(f'❌ Erreur listing buckets: {e}')

# Créer le bucket documents s'il n'existe pas
try:
    # Utiliser l'API correcte pour créer un bucket
    result = supabase.storage.create_bucket(id='documents', options={'public': False})
    print(f'✅ Bucket "documents" créé!')
except Exception as e:
    err_str = str(e)
    if 'already exists' in err_str.lower() or 'duplicate' in err_str.lower():
        print('ℹ️ Bucket "documents" existe déjà')
    else:
        print(f'⚠️ Erreur création bucket: {e}')
