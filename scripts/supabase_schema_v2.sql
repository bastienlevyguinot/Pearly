-- =============================================================================
-- SCHÉMA SUPABASE POUR AGRICA CONSEILLER VIRTUEL v2.0
-- =============================================================================
-- 
-- Ce schéma centralise TOUTES les données:
-- - Organizations & Users (RBAC)
-- - Documents & Pipeline d'extraction
-- - Knowledge Graph (nœuds et relations)
-- - Arbre de décision
-- - Sessions de conversation et logs
-- - Feedback pour amélioration modèle
-- =============================================================================

-- Extension UUID
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- ORGANIZATIONS
-- =============================================================================

CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(100) UNIQUE NOT NULL,
    description TEXT,
    logo_url TEXT,
    primary_color VARCHAR(7) DEFAULT '#1E3A5F',
    
    -- Accès aux données
    allowed_products TEXT[] DEFAULT '{}',
    conventions_collectives TEXT[] DEFAULT '{}',
    
    -- Configuration
    max_users INTEGER DEFAULT 100,
    features_enabled TEXT[] DEFAULT ARRAY['query', 'history'],
    
    -- Métadonnées
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_organizations_slug ON organizations(slug);
CREATE INDEX IF NOT EXISTS idx_organizations_active ON organizations(is_active);

-- =============================================================================
-- USERS
-- =============================================================================

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password TEXT NOT NULL,
    first_name VARCHAR(100),
    last_name VARCHAR(100),
    display_name VARCHAR(200),
    avatar_url TEXT,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    role VARCHAR(20) DEFAULT 'assure' CHECK (role IN ('assure', 'assureur', 'admin', 'super_admin')),
    user_context_id UUID,
    department VARCHAR(100),
    specialties TEXT[] DEFAULT '{}',
    is_active BOOLEAN DEFAULT true,
    is_verified BOOLEAN DEFAULT false,
    last_login TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    preferences JSONB DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_organization ON users(organization_id);
CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);

-- =============================================================================
-- USER CONTEXTS (Données métier, pas PII)
-- =============================================================================

CREATE TABLE IF NOT EXISTS user_contexts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    age INTEGER,
    genre VARCHAR(10),
    situation_familiale VARCHAR(50),
    nb_enfants INTEGER DEFAULT 0,
    nb_ayants_droit INTEGER DEFAULT 0,
    conjoint_couvert BOOLEAN,
    categorie_pro VARCHAR(50),
    anciennete_annees INTEGER,
    temps_travail VARCHAR(20),
    convention_collective VARCHAR(100),
    code_convention VARCHAR(20),
    produit VARCHAR(100),
    code_produit VARCHAR(50),
    option_souscrite VARCHAR(50),
    regime_social VARCHAR(50),
    statut_beneficiaire VARCHAR(50),
    type_couverture VARCHAR(50),
    secteur_activite VARCHAR(100),
    taille_entreprise VARCHAR(50),
    departement_travail VARCHAR(10),
    has_previous_coverage BOOLEAN DEFAULT false,
    sinistres_recents INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_user_contexts_user ON user_contexts(user_id);
CREATE INDEX IF NOT EXISTS idx_user_contexts_organization ON user_contexts(organization_id);

-- =============================================================================
-- DOCUMENTS - Pipeline d'extraction
-- =============================================================================

CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Fichier source
    filename VARCHAR(500) NOT NULL,
    file_path TEXT,
    file_url TEXT,                          -- URL Supabase Storage
    file_size INTEGER,
    file_hash VARCHAR(64),                  -- SHA256 pour déduplication
    mime_type VARCHAR(100) DEFAULT 'application/pdf',
    
    -- Classification
    product_name VARCHAR(200),
    document_type VARCHAR(50) DEFAULT 'autres',
    insurer VARCHAR(100) DEFAULT 'AGRICA',
    convention_collective VARCHAR(100),
    effective_date DATE,
    
    -- Pipeline status
    pipeline_status VARCHAR(30) DEFAULT 'pending' CHECK (pipeline_status IN (
        'pending',              -- En attente
        'ocr_processing',       -- OCR en cours
        'ocr_completed',        -- OCR terminé
        'ai_processing',        -- Analyse IA en cours
        'ai_completed',         -- Analyse IA terminée
        'human_review',         -- En attente de validation humaine
        'validated',            -- Validé par humain
        'kg_processing',        -- Mise à jour KG en cours
        'completed',            -- Pipeline terminé
        'error'                 -- Erreur
    )),
    pipeline_error TEXT,
    
    -- Contenu extrait
    extracted_text TEXT,
    extracted_text_pages JSONB DEFAULT '[]',    -- Texte par page
    ocr_metadata JSONB DEFAULT '{}',            -- Infos OCR (pages, méthode, etc.)
    
    -- Analyse IA
    ai_extraction JSONB DEFAULT '{}',           -- Extraction structurée brute
    ai_confidence FLOAT DEFAULT 0,
    ai_model_used VARCHAR(100),
    
    -- Validation humaine
    human_corrections JSONB DEFAULT '{}',       -- Corrections apportées
    validated_by UUID REFERENCES users(id),
    validated_at TIMESTAMPTZ,
    validation_notes TEXT,
    
    -- Score de complétude
    completeness_score FLOAT DEFAULT 0,
    
    -- Métadonnées
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    processed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_documents_organization ON documents(organization_id);
CREATE INDEX IF NOT EXISTS idx_documents_pipeline_status ON documents(pipeline_status);
CREATE INDEX IF NOT EXISTS idx_documents_file_hash ON documents(file_hash);
CREATE INDEX IF NOT EXISTS idx_documents_convention ON documents(convention_collective);
CREATE INDEX IF NOT EXISTS idx_documents_product ON documents(product_name);

-- =============================================================================
-- GUARANTEES - Garanties extraites
-- =============================================================================

CREATE TABLE IF NOT EXISTS guarantees (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Identification
    code VARCHAR(50),                           -- Code interne (ex: "G001")
    name VARCHAR(200) NOT NULL,
    description TEXT,
    
    -- Classification
    category VARCHAR(100),                      -- "santé", "prévoyance", "retraite"
    sub_category VARCHAR(100),                  -- "hospitalisation", "optique", etc.
    coverage_type VARCHAR(50),
    
    -- Montants et taux
    amount VARCHAR(100),
    rate VARCHAR(100),
    base_calculation VARCHAR(200),              -- "Frais réels", "PMSS", etc.
    limit_amount VARCHAR(100),
    ceiling VARCHAR(100),
    
    -- Conditions
    waiting_period VARCHAR(100),
    age_conditions JSONB DEFAULT '{}',          -- {"min": 18, "max": 65}
    beneficiary_conditions TEXT[] DEFAULT '{}',
    other_conditions TEXT[] DEFAULT '{}',
    
    -- Source
    source_section VARCHAR(200),
    source_page INTEGER,
    source_text TEXT,
    
    -- Statut extraction
    extraction_confidence FLOAT DEFAULT 0,
    needs_review BOOLEAN DEFAULT false,
    is_validated BOOLEAN DEFAULT false,
    validated_by UUID REFERENCES users(id),
    validated_at TIMESTAMPTZ,
    
    -- Mots-clés pour recherche
    keywords TEXT[] DEFAULT '{}',
    
    -- Métadonnées
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guarantees_document ON guarantees(document_id);
CREATE INDEX IF NOT EXISTS idx_guarantees_organization ON guarantees(organization_id);
CREATE INDEX IF NOT EXISTS idx_guarantees_category ON guarantees(category);
CREATE INDEX IF NOT EXISTS idx_guarantees_needs_review ON guarantees(needs_review) WHERE needs_review = true;

-- =============================================================================
-- EXCLUSIONS - Exclusions extraites
-- =============================================================================

CREATE TABLE IF NOT EXISTS exclusions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    guarantee_id UUID REFERENCES guarantees(id) ON DELETE SET NULL,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Contenu
    description TEXT NOT NULL,
    category VARCHAR(100),
    keywords TEXT[] DEFAULT '{}',
    
    -- Source
    source_section VARCHAR(200),
    source_page INTEGER,
    
    -- Statut
    extraction_confidence FLOAT DEFAULT 0,
    needs_review BOOLEAN DEFAULT false,
    is_validated BOOLEAN DEFAULT false,
    
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_exclusions_document ON exclusions(document_id);
CREATE INDEX IF NOT EXISTS idx_exclusions_guarantee ON exclusions(guarantee_id);
CREATE INDEX IF NOT EXISTS idx_exclusions_organization ON exclusions(organization_id);

-- =============================================================================
-- INFORMATION GAPS - Informations manquantes à compléter
-- =============================================================================

CREATE TABLE IF NOT EXISTS information_gaps (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    guarantee_id UUID REFERENCES guarantees(id) ON DELETE SET NULL,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Description du manque
    field_name VARCHAR(100) NOT NULL,           -- Champ manquant
    field_type VARCHAR(50),                     -- "montant", "taux", "condition", etc.
    description TEXT,
    question_for_human TEXT,                    -- Question formatée pour l'assureur
    suggested_value TEXT,                       -- Valeur suggérée par l'IA
    
    -- Contexte
    context TEXT,                               -- Contexte où l'info manque
    source_section VARCHAR(200),
    
    -- Priorité
    severity VARCHAR(20) DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    priority INTEGER DEFAULT 2,
    
    -- Résolution
    status VARCHAR(20) DEFAULT 'pending' CHECK (status IN (
        'pending', 'in_progress', 'completed', 'not_applicable', 'rejected'
    )),
    completed_value TEXT,
    completed_by UUID REFERENCES users(id),
    completed_at TIMESTAMPTZ,
    completion_notes TEXT,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_gaps_document ON information_gaps(document_id);
CREATE INDEX IF NOT EXISTS idx_gaps_organization ON information_gaps(organization_id);
CREATE INDEX IF NOT EXISTS idx_gaps_status ON information_gaps(status);
CREATE INDEX IF NOT EXISTS idx_gaps_pending ON information_gaps(organization_id, status, severity) 
    WHERE status = 'pending';

-- =============================================================================
-- KNOWLEDGE GRAPH - Nœuds
-- =============================================================================

CREATE TABLE IF NOT EXISTS kg_nodes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Identification
    node_id VARCHAR(100) NOT NULL,              -- ID unique dans le graphe
    node_type VARCHAR(50) NOT NULL,             -- "produit", "garantie", "exclusion", "condition", "concept"
    
    -- Contenu
    label VARCHAR(300) NOT NULL,
    description TEXT,
    
    -- Propriétés dynamiques
    properties JSONB DEFAULT '{}',
    
    -- Source
    source_document_id UUID REFERENCES documents(id),
    source_guarantee_id UUID REFERENCES guarantees(id),
    
    -- Embeddings pour recherche sémantique
    embedding VECTOR(1536),                     -- Pour pgvector
    
    -- Métadonnées
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(organization_id, node_id)
);

CREATE INDEX IF NOT EXISTS idx_kg_nodes_organization ON kg_nodes(organization_id);
CREATE INDEX IF NOT EXISTS idx_kg_nodes_type ON kg_nodes(node_type);
CREATE INDEX IF NOT EXISTS idx_kg_nodes_node_id ON kg_nodes(node_id);
CREATE INDEX IF NOT EXISTS idx_kg_nodes_source_doc ON kg_nodes(source_document_id);

-- =============================================================================
-- KNOWLEDGE GRAPH - Relations
-- =============================================================================

CREATE TABLE IF NOT EXISTS kg_edges (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Relation
    source_node_id VARCHAR(100) NOT NULL,
    target_node_id VARCHAR(100) NOT NULL,
    relation_type VARCHAR(100) NOT NULL,        -- "couvre", "exclut", "requiert", "remplace", etc.
    
    -- Propriétés
    properties JSONB DEFAULT '{}',
    weight FLOAT DEFAULT 1.0,
    
    -- Source
    source_document_id UUID REFERENCES documents(id),
    
    -- Métadonnées
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(organization_id, source_node_id, target_node_id, relation_type)
);

CREATE INDEX IF NOT EXISTS idx_kg_edges_organization ON kg_edges(organization_id);
CREATE INDEX IF NOT EXISTS idx_kg_edges_source ON kg_edges(source_node_id);
CREATE INDEX IF NOT EXISTS idx_kg_edges_target ON kg_edges(target_node_id);
CREATE INDEX IF NOT EXISTS idx_kg_edges_relation ON kg_edges(relation_type);

-- =============================================================================
-- DECISION TREE - Arbre de décision
-- =============================================================================

CREATE TABLE IF NOT EXISTS decision_tree_nodes (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    
    -- Identification
    node_id VARCHAR(100) NOT NULL,
    parent_node_id VARCHAR(100),
    
    -- Type de nœud
    node_type VARCHAR(30) NOT NULL CHECK (node_type IN (
        'root',                 -- Racine
        'question',             -- Question à poser
        'condition',            -- Condition à évaluer
        'action',               -- Action à effectuer
        'answer',               -- Réponse finale
        'clarification',        -- Demande de clarification
        'escalation'            -- Escalade vers humain
    )),
    
    -- Contenu
    label VARCHAR(300) NOT NULL,
    description TEXT,
    question_text TEXT,                         -- Pour type 'question'
    answer_text TEXT,                           -- Pour type 'answer'
    
    -- Conditions
    condition_field VARCHAR(100),               -- Champ du contexte à évaluer
    condition_operator VARCHAR(20),             -- "eq", "gt", "lt", "in", "contains"
    condition_value JSONB,                      -- Valeur(s) de comparaison
    
    -- Liens vers sources
    linked_guarantee_ids UUID[] DEFAULT '{}',
    linked_kg_nodes TEXT[] DEFAULT '{}',
    
    -- Priorité et ordre
    priority INTEGER DEFAULT 0,
    sort_order INTEGER DEFAULT 0,
    
    -- Métadonnées
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    
    UNIQUE(organization_id, node_id)
);

CREATE INDEX IF NOT EXISTS idx_dt_nodes_organization ON decision_tree_nodes(organization_id);
CREATE INDEX IF NOT EXISTS idx_dt_nodes_parent ON decision_tree_nodes(parent_node_id);
CREATE INDEX IF NOT EXISTS idx_dt_nodes_type ON decision_tree_nodes(node_type);

-- =============================================================================
-- CONVERSATION SESSIONS
-- =============================================================================

CREATE TABLE IF NOT EXISTS conversation_sessions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    topic VARCHAR(200),
    detected_intent VARCHAR(100),
    user_context_snapshot JSONB DEFAULT '{}',
    status VARCHAR(30) DEFAULT 'active' CHECK (status IN (
        'active', 'completed', 'needs_review', 'escalated', 'feedback_received'
    )),
    total_messages INTEGER DEFAULT 0,
    avg_certitude_score FLOAT DEFAULT 0,
    min_certitude_score FLOAT DEFAULT 1,
    decision_tree_path TEXT[] DEFAULT '{}',
    escalation_requested BOOLEAN DEFAULT false,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    last_activity_at TIMESTAMPTZ DEFAULT NOW(),
    ended_at TIMESTAMPTZ,
    reviewed_by UUID REFERENCES users(id),
    reviewed_at TIMESTAMPTZ,
    review_notes TEXT,
    user_feedback VARCHAR(30),
    feedback_comment TEXT,
    feedback_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON conversation_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_organization ON conversation_sessions(organization_id);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON conversation_sessions(status);

-- =============================================================================
-- SESSION LOGS
-- =============================================================================

CREATE TABLE IF NOT EXISTS session_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES conversation_sessions(id) ON DELETE CASCADE,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    log_type VARCHAR(30) DEFAULT 'message',
    level VARCHAR(20) DEFAULT 'info',
    role VARCHAR(20),
    content TEXT,
    content_anonymized TEXT,
    certitude_score FLOAT,
    certitude_breakdown JSONB DEFAULT '{}',
    sources_used JSONB DEFAULT '[]',
    decision_tree_path TEXT[] DEFAULT '{}',
    kg_nodes_used TEXT[] DEFAULT '{}',
    processing_time_ms INTEGER DEFAULT 0,
    was_helpful BOOLEAN,
    correction_suggested TEXT,
    timestamp TIMESTAMPTZ DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_logs_session ON session_logs(session_id);
CREATE INDEX IF NOT EXISTS idx_logs_organization ON session_logs(organization_id);
CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON session_logs(timestamp);

-- =============================================================================
-- ESCALATIONS
-- =============================================================================

CREATE TABLE IF NOT EXISTS escalations (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id UUID REFERENCES conversation_sessions(id) ON DELETE CASCADE,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    created_by_user_id UUID REFERENCES users(id),
    reason TEXT NOT NULL,
    auto_generated BOOLEAN DEFAULT false,
    trigger_message_id UUID REFERENCES session_logs(id),
    assigned_to_user_id UUID REFERENCES users(id),
    assigned_at TIMESTAMPTZ,
    status VARCHAR(20) DEFAULT 'pending',
    resolution_notes TEXT,
    resolved_at TIMESTAMPTZ,
    resolved_by_user_id UUID REFERENCES users(id),
    priority INTEGER DEFAULT 2,
    tags TEXT[] DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_escalations_organization ON escalations(organization_id);
CREATE INDEX IF NOT EXISTS idx_escalations_status ON escalations(status);

-- =============================================================================
-- MODEL FEEDBACK - Pour amélioration du modèle
-- =============================================================================

CREATE TABLE IF NOT EXISTS model_feedback (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_log_id UUID REFERENCES session_logs(id),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    submitted_by_user_id UUID REFERENCES users(id),
    original_question TEXT,
    ai_response TEXT,
    ai_certitude_score FLOAT,
    is_correct BOOLEAN DEFAULT true,
    correction TEXT,
    missing_info TEXT[] DEFAULT '{}',
    suggested_sources TEXT[] DEFAULT '{}',
    category VARCHAR(100),
    tags TEXT[] DEFAULT '{}',
    status VARCHAR(20) DEFAULT 'pending',
    reviewed_at TIMESTAMPTZ,
    integrated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_feedback_organization ON model_feedback(organization_id);
CREATE INDEX IF NOT EXISTS idx_feedback_status ON model_feedback(status);

-- =============================================================================
-- PIPELINE JOBS - Suivi des jobs de pipeline
-- =============================================================================

CREATE TABLE IF NOT EXISTS pipeline_jobs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    
    -- Type et statut
    job_type VARCHAR(50) NOT NULL,              -- "full_pipeline", "ocr_only", "ai_only", "kg_update"
    status VARCHAR(30) DEFAULT 'pending' CHECK (status IN (
        'pending', 'running', 'completed', 'failed', 'cancelled'
    )),
    
    -- Progression
    current_stage VARCHAR(50),
    progress_percent INTEGER DEFAULT 0,
    
    -- Résultat
    result JSONB DEFAULT '{}',
    error_message TEXT,
    error_details JSONB DEFAULT '{}',
    
    -- Timing
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    processing_time_ms INTEGER,
    
    -- Utilisateur
    created_by UUID REFERENCES users(id),
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_organization ON pipeline_jobs(organization_id);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_document ON pipeline_jobs(document_id);
CREATE INDEX IF NOT EXISTS idx_pipeline_jobs_status ON pipeline_jobs(status);

-- =============================================================================
-- FUNCTIONS
-- =============================================================================

CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Triggers
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_organizations_updated_at') THEN
        CREATE TRIGGER update_organizations_updated_at BEFORE UPDATE ON organizations
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_users_updated_at') THEN
        CREATE TRIGGER update_users_updated_at BEFORE UPDATE ON users
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_documents_updated_at') THEN
        CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_guarantees_updated_at') THEN
        CREATE TRIGGER update_guarantees_updated_at BEFORE UPDATE ON guarantees
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_gaps_updated_at') THEN
        CREATE TRIGGER update_gaps_updated_at BEFORE UPDATE ON information_gaps
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_dt_nodes_updated_at') THEN
        CREATE TRIGGER update_dt_nodes_updated_at BEFORE UPDATE ON decision_tree_nodes
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'update_jobs_updated_at') THEN
        CREATE TRIGGER update_jobs_updated_at BEFORE UPDATE ON pipeline_jobs
        FOR EACH ROW EXECUTE FUNCTION update_updated_at();
    END IF;
END $$;

-- =============================================================================
-- VIEWS POUR ANALYTICS
-- =============================================================================

CREATE OR REPLACE VIEW documents_pipeline_status AS
SELECT 
    d.organization_id,
    o.name as organization_name,
    d.pipeline_status,
    COUNT(*) as count,
    AVG(d.completeness_score) as avg_completeness
FROM documents d
JOIN organizations o ON d.organization_id = o.id
GROUP BY d.organization_id, o.name, d.pipeline_status;

CREATE OR REPLACE VIEW pending_human_actions AS
SELECT 
    org.id as organization_id,
    org.name as organization_name,
    'document_review' as action_type,
    d.id as item_id,
    d.filename as item_name,
    d.created_at
FROM documents d
JOIN organizations org ON d.organization_id = org.id
WHERE d.pipeline_status = 'human_review'
UNION ALL
SELECT 
    org.id,
    org.name,
    'gap_completion',
    g.id,
    g.field_name,
    g.created_at
FROM information_gaps g
JOIN organizations org ON g.organization_id = org.id
WHERE g.status = 'pending'
UNION ALL
SELECT 
    org.id,
    org.name,
    'guarantee_validation',
    g.id,
    g.name,
    g.created_at
FROM guarantees g
JOIN organizations org ON g.organization_id = org.id
WHERE g.needs_review = true
ORDER BY created_at DESC;

-- =============================================================================
-- RLS (Row Level Security)
-- =============================================================================

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_contexts ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE guarantees ENABLE ROW LEVEL SECURITY;
ALTER TABLE exclusions ENABLE ROW LEVEL SECURITY;
ALTER TABLE information_gaps ENABLE ROW LEVEL SECURITY;
ALTER TABLE kg_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE kg_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE decision_tree_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversation_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE escalations ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE pipeline_jobs ENABLE ROW LEVEL SECURITY;

-- Politiques RLS
DROP POLICY IF EXISTS org_isolation ON users;
CREATE POLICY org_isolation ON users FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON documents;
CREATE POLICY org_isolation ON documents FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON guarantees;
CREATE POLICY org_isolation ON guarantees FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON exclusions;
CREATE POLICY org_isolation ON exclusions FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON information_gaps;
CREATE POLICY org_isolation ON information_gaps FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON kg_nodes;
CREATE POLICY org_isolation ON kg_nodes FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON kg_edges;
CREATE POLICY org_isolation ON kg_edges FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON decision_tree_nodes;
CREATE POLICY org_isolation ON decision_tree_nodes FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON conversation_sessions;
CREATE POLICY org_isolation ON conversation_sessions FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON session_logs;
CREATE POLICY org_isolation ON session_logs FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

DROP POLICY IF EXISTS org_isolation ON pipeline_jobs;
CREATE POLICY org_isolation ON pipeline_jobs FOR ALL
    USING (organization_id = current_setting('app.current_org_id', true)::uuid);

-- =============================================================================
-- DONNÉES INITIALES
-- =============================================================================

INSERT INTO organizations (id, name, slug, description, conventions_collectives)
VALUES (
    'a0000000-0000-0000-0000-000000000001',
    'AGRICA Demo',
    'agrica-demo',
    'Organisation de démonstration AGRICA',
    ARRAY['CCN52', 'CPCEA', 'ODA']
) ON CONFLICT (slug) DO NOTHING;

INSERT INTO users (id, email, hashed_password, first_name, last_name, organization_id, role, is_verified)
VALUES (
    'b0000000-0000-0000-0000-000000000001',
    'admin@agrica-demo.fr',
    '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/X4.2tPxXn4S2mZKXK',
    'Admin', 'AGRICA',
    'a0000000-0000-0000-0000-000000000001',
    'admin', true
) ON CONFLICT (email) DO NOTHING;

INSERT INTO users (id, email, hashed_password, first_name, last_name, organization_id, role, is_verified, department)
VALUES (
    'b0000000-0000-0000-0000-000000000002',
    'assureur@agrica-demo.fr',
    '$2b$12$92IXUNpkjO0rOQ5byMi.Ye4oKoEa3Ro9llC/.og/at2.uheWG/igi',
    'Jean', 'Assureur',
    'a0000000-0000-0000-0000-000000000001',
    'assureur', true, 'Service Client'
) ON CONFLICT (email) DO NOTHING;

INSERT INTO users (id, email, hashed_password, first_name, last_name, organization_id, role, is_verified)
VALUES (
    'b0000000-0000-0000-0000-000000000003',
    'assure@agrica-demo.fr',
    '$2b$12$5K.zMc.w/dXoKZZz0K.n2.3aSVr2EL5KfYN5L3V9QnQX9S1mz1xKW',
    'Marie', 'Dupont',
    'a0000000-0000-0000-0000-000000000001',
    'assure', true
) ON CONFLICT (email) DO NOTHING;
