#!/usr/bin/env python3
"""
Script pour réinitialiser les jobs failed et les remettre en pending.
"""
import os
import sys
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from supabase import create_client

SUPABASE_URL = os.getenv('SUPABASE_URL')
SUPABASE_KEY = os.getenv('SUPABASE_KEY')

if not SUPABASE_URL or not SUPABASE_KEY:
    print("ERROR: SUPABASE_URL et SUPABASE_KEY requis dans .env")
    sys.exit(1)

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# Récupérer les jobs failed
failed_jobs = supabase.table('pipeline_jobs').select('id, error_message, document_id').eq('status', 'failed').execute()
print(f"Jobs failed trouvés: {len(failed_jobs.data)}")

# Afficher les erreurs
for job in failed_jobs.data[:10]:
    print(f"  - Job {job['id'][:8]}: {job.get('error_message', 'Pas de message')[:100]}")

# Demander confirmation
if len(failed_jobs.data) > 0:
    print(f"\n>>> Réinitialiser {len(failed_jobs.data)} jobs failed? (y/n) ", end="")
    if input().strip().lower() == 'y':
        count = 0
        for job in failed_jobs.data:
            supabase.table('pipeline_jobs').update({
                'status': 'pending',
                'progress_percent': 0,
                'error_message': None,
                'started_at': None,
                'completed_at': None,
                'retry_count': 0
            }).eq('id', job['id']).execute()
            count += 1
        print(f"✓ {count} jobs réinitialisés en 'pending'")
    else:
        print("Annulé.")
else:
    print("Aucun job failed à réinitialiser.")

# Stats finales
pending = supabase.table('pipeline_jobs').select('id').eq('status', 'pending').execute()
completed = supabase.table('pipeline_jobs').select('id').eq('status', 'completed').execute()
failed = supabase.table('pipeline_jobs').select('id').eq('status', 'failed').execute()

print(f"\n=== Stats Pipeline ===")
print(f"  Pending:   {len(pending.data)}")
print(f"  Completed: {len(completed.data)}")
print(f"  Failed:    {len(failed.data)}")
