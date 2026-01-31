#!/usr/bin/env python3
"""Script pour supprimer les sessions de chat"""

import os
from dotenv import load_dotenv
load_dotenv()
from supabase import create_client

supabase = create_client(os.getenv('SUPABASE_URL'), os.getenv('SUPABASE_SERVICE_ROLE_KEY') or os.getenv('SUPABASE_KEY'))
org_id = 'c2b92003-705c-4a95-9ac6-a9dd3bb2be4c'

# Récupérer les IDs des sessions pour cette org
print('Récupération des sessions...')
sessions = supabase.table('conversation_sessions').select('id').eq('organization_id', org_id).execute()
session_ids = [s['id'] for s in sessions.data]
print(f'Trouvé {len(session_ids)} sessions')

# Supprimer les logs de session
if session_ids:
    print('Suppression des session_logs...')
    for sid in session_ids:
        try:
            supabase.table('session_logs').delete().eq('session_id', sid).execute()
        except:
            pass
    print('Session logs supprimés')

# Supprimer les sessions de chat
print('Suppression des sessions de chat...')
supabase.table('conversation_sessions').delete().eq('organization_id', org_id).execute()
print('Sessions supprimées')

# Vérification
s = supabase.table('conversation_sessions').select('id').eq('organization_id', org_id).execute()
print(f'Sessions restantes: {len(s.data)}')
