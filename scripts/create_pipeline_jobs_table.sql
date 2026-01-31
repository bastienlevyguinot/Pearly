-- =============================================================================
-- PIPELINE JOBS - Suivi des jobs de traitement
-- =============================================================================

CREATE TABLE IF NOT EXISTS pipeline_jobs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    
    -- Type de job
    job_type VARCHAR(50) NOT NULL CHECK (job_type IN (
        'ocr',              -- Extraction OCR
        'parsing',          -- Parsing du texte
        'extraction',       -- Extraction structurée (IA)
        'kg_build',         -- Construction Knowledge Graph
        'dt_build',         -- Construction Decision Tree
        'embedding',        -- Génération embeddings
        'validation',       -- Validation humaine
        'full_pipeline'     -- Pipeline complet
    )),
    
    -- Statut
    status VARCHAR(30) NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending',          -- En attente
        'queued',           -- Dans la file d'attente
        'running',          -- En cours d'exécution
        'completed',        -- Terminé avec succès
        'failed',           -- Échec
        'cancelled',        -- Annulé
        'paused'            -- En pause
    )),
    
    -- Progression
    progress_percent INTEGER DEFAULT 0 CHECK (progress_percent >= 0 AND progress_percent <= 100),
    current_step VARCHAR(100),
    total_steps INTEGER DEFAULT 1,
    current_step_number INTEGER DEFAULT 0,
    
    -- Résultats
    result JSONB DEFAULT '{}',
    error_message TEXT,
    error_details JSONB,
    
    -- Métriques
    items_processed INTEGER DEFAULT 0,
    items_total INTEGER DEFAULT 0,
    
    -- Timing
    created_at TIMESTAMPTZ DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    estimated_completion TIMESTAMPTZ,
    
    -- Worker info
    worker_id VARCHAR(100),
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3
);

-- Index pour les requêtes fréquentes
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_organization ON pipeline_jobs(organization_id);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_document ON pipeline_jobs(document_id);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_status ON pipeline_jobs(status);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_type ON pipeline_jobs(job_type);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_created ON pipeline_jobs(created_at DESC);

-- RLS Policies
ALTER TABLE pipeline_jobs ENABLE ROW LEVEL SECURITY;

-- Permettre toutes les opérations (pour dev)
CREATE POLICY "Allow all operations on pipeline_jobs" ON pipeline_jobs
    FOR ALL USING (true) WITH CHECK (true);

-- =============================================================================
-- STORAGE BUCKET pour les documents (à exécuter séparément dans Supabase)
-- =============================================================================
-- Note: Les commandes Storage doivent être exécutées via l'API Supabase ou le dashboard
-- 
-- INSERT INTO storage.buckets (id, name, public) 
-- VALUES ('documents', 'documents', false);
-- 
-- CREATE POLICY "Allow authenticated uploads" ON storage.objects
--     FOR INSERT TO authenticated
--     WITH CHECK (bucket_id = 'documents');
-- 
-- CREATE POLICY "Allow authenticated downloads" ON storage.objects
--     FOR SELECT TO authenticated
--     USING (bucket_id = 'documents');
