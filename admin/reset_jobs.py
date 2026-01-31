#!/usr/bin/env python3
"""Script pour réinitialiser les jobs de documents sans texte extrait"""

from supabase import create_client
import os
from dotenv import load_dotenv
load_dotenv()

supabase = create_client(os.getenv('SUPABASE_URL'), os.getenv('SUPABASE_KEY'))

# Compter les documents sans texte extrait
docs = supabase.table('documents').select('id, filename, extracted_text').execute()
without_text = [d for d in docs.data if not d.get('extracted_text')]
print(f'Documents sans texte extrait: {len(without_text)}')

# Afficher les 5 premiers
for d in without_text[:5]:
    print(f'  - {d["filename"]}')

# Réinitialiser les jobs completed dont le document n'a pas de texte
doc_ids_without_text = [d['id'] for d in without_text]
if doc_ids_without_text:
    jobs = supabase.table('pipeline_jobs').select('id, document_id, status').in_('document_id', doc_ids_without_text).eq('status', 'completed').execute()
    print(f'Jobs à réinitialiser: {len(jobs.data)}')
    
    for job in jobs.data:
        supabase.table('pipeline_jobs').update({
            'status': 'pending',
            'progress_percent': 0,
            'started_at': None,
            'completed_at': None
        }).eq('id', job['id']).execute()
    
    print('Jobs réinitialisés avec succès!')
else:
    print('Aucun document à traiter')
