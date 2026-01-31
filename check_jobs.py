#!/usr/bin/env python3
from supabase import create_client
from collections import Counter

supabase = create_client(
    'https://fwaoqjvdwrejjnxvfvkd.supabase.co', 
    'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZ3YW9xanZkd3JlampueHZmdmtkIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NDg2MDk2NjgsImV4cCI6MjA2NDE4NTY2OH0.BZPmwCD4CKujhUmf50svDNwKWzzLQwrpbdEPe2VqX0g'
)

jobs = supabase.table('pipeline_jobs').select('*').order('created_at', desc=True).execute()
print(f"Total jobs: {len(jobs.data)}")
print(f"Par statut: {dict(Counter(j['status'] for j in jobs.data))}")

pending = [j for j in jobs.data if j['status'] == 'pending']
processing = [j for j in jobs.data if j['status'] == 'processing']
completed = [j for j in jobs.data if j['status'] == 'completed']
failed = [j for j in jobs.data if j['status'] == 'failed']

print(f"\n📋 Pending: {len(pending)}")
print(f"⏳ Processing: {len(processing)}")
print(f"✅ Completed: {len(completed)}")
print(f"❌ Failed: {len(failed)}")

if processing:
    print("\n⏳ Jobs en cours:")
    for j in processing[:5]:
        print(f"  - {j['job_type']} | org: {j.get('organization_id', 'N/A')[:8]}... | started: {j.get('started_at', 'N/A')}")
