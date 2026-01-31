-- =============================================================================
-- CRÉATION DES TABLES KNOWLEDGE GRAPH ET DECISION TREE
-- =============================================================================
-- À exécuter dans la console SQL de Supabase

-- Extension Vector si pas déjà présente (pour les embeddings)
CREATE EXTENSION IF NOT EXISTS vector;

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
    
    -- Embeddings pour recherche sémantique (optionnel)
    -- embedding VECTOR(1536),                   -- Décommenter si pgvector installé
    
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
    description TEXT,                           -- Utilisé aussi pour stocker les options en JSON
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
-- RLS - Row Level Security (optionnel mais recommandé)
-- =============================================================================

-- Activer RLS sur les tables
ALTER TABLE kg_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE kg_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE decision_tree_nodes ENABLE ROW LEVEL SECURITY;

-- Politique pour lecture (tous les utilisateurs authentifiés peuvent lire)
CREATE POLICY "Allow read for authenticated users" ON kg_nodes
    FOR SELECT TO authenticated
    USING (true);

CREATE POLICY "Allow read for authenticated users" ON kg_edges
    FOR SELECT TO authenticated
    USING (true);

CREATE POLICY "Allow read for authenticated users" ON decision_tree_nodes
    FOR SELECT TO authenticated
    USING (true);

-- Politique pour écriture (admin et service role)
CREATE POLICY "Allow write for service role" ON kg_nodes
    FOR ALL TO service_role
    USING (true)
    WITH CHECK (true);

CREATE POLICY "Allow write for service role" ON kg_edges
    FOR ALL TO service_role
    USING (true)
    WITH CHECK (true);

CREATE POLICY "Allow write for service role" ON decision_tree_nodes
    FOR ALL TO service_role
    USING (true)
    WITH CHECK (true);

-- =============================================================================
-- VÉRIFICATION
-- =============================================================================
-- Exécuter après création pour vérifier:
-- SELECT count(*) FROM kg_nodes;
-- SELECT count(*) FROM kg_edges;
-- SELECT count(*) FROM decision_tree_nodes;
