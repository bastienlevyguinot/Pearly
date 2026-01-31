-- Migration 003: Human Validations & Anonymized Messages
-- Date: 2026-01-31
-- Description: Ajouter la table human_validations pour la validation humaine
--              et la colonne anonymized_content dans session_logs

-- =============================================================================
-- TABLE: human_validations
-- Stocke les demandes de validation humaine générées par l'IA
-- =============================================================================

CREATE TABLE IF NOT EXISTS human_validations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    
    -- Type de validation
    validation_type VARCHAR(50) NOT NULL,  -- 'missing_info', 'ambiguous_extraction', 'verification_needed', 'info_missing_user_report'
    
    -- Données extraites par l'IA
    field_name VARCHAR(255),
    extracted_value TEXT,
    ai_confidence DECIMAL(3,2),  -- 0.00 à 1.00
    ai_comment TEXT,
    context_snippet TEXT,  -- Extrait du document pour contexte
    
    -- Statut de validation
    status VARCHAR(20) DEFAULT 'pending',  -- 'pending', 'validated', 'rejected', 'corrected'
    
    -- Réponse du validateur humain
    validated_value TEXT,
    validator_id UUID REFERENCES users(id) ON DELETE SET NULL,
    validator_comment TEXT,
    validated_at TIMESTAMPTZ,
    
    -- Métadonnées
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index pour les requêtes fréquentes
CREATE INDEX IF NOT EXISTS idx_human_validations_org ON human_validations(organization_id);
CREATE INDEX IF NOT EXISTS idx_human_validations_doc ON human_validations(document_id);
CREATE INDEX IF NOT EXISTS idx_human_validations_status ON human_validations(status);
CREATE INDEX IF NOT EXISTS idx_human_validations_type ON human_validations(validation_type);

-- =============================================================================
-- ALTER TABLE: session_logs
-- Ajouter la colonne anonymized_content pour l'audit RGPD
-- =============================================================================

-- Ajouter la colonne si elle n'existe pas
DO $$ 
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns 
        WHERE table_name = 'session_logs' AND column_name = 'anonymized_content'
    ) THEN
        ALTER TABLE session_logs ADD COLUMN anonymized_content TEXT;
        COMMENT ON COLUMN session_logs.anonymized_content IS 'Version anonymisée du message (envoyée au LLM) pour audit RGPD';
    END IF;
END $$;

-- =============================================================================
-- COMMENTS
-- =============================================================================

COMMENT ON TABLE human_validations IS 'Demandes de validation humaine générées par l''IA lors de l''extraction de documents ou signalées par les utilisateurs';
COMMENT ON COLUMN human_validations.validation_type IS 'Type: missing_info (info manquante), ambiguous_extraction (extraction incertaine), verification_needed (vérification requise), info_missing_user_report (signalé par utilisateur)';
COMMENT ON COLUMN human_validations.ai_confidence IS 'Score de confiance de l''IA dans l''extraction (0.00 à 1.00)';
COMMENT ON COLUMN human_validations.context_snippet IS 'Extrait du document où l''information devrait se trouver';

-- =============================================================================
-- RLS POLICIES (si RLS est activé)
-- =============================================================================

-- Activer RLS si pas déjà fait
ALTER TABLE human_validations ENABLE ROW LEVEL SECURITY;

-- Supprimer les policies existantes avant de les recréer
DROP POLICY IF EXISTS "Admins can manage all validations" ON human_validations;
DROP POLICY IF EXISTS "Users can view own org validations" ON human_validations;

-- Policy pour les admins (accès complet)
CREATE POLICY "Admins can manage all validations" ON human_validations
    FOR ALL USING (true);

-- Policy pour les utilisateurs de l'organisation
CREATE POLICY "Users can view own org validations" ON human_validations
    FOR SELECT USING (
        organization_id IN (
            SELECT organization_id FROM users WHERE id = auth.uid()
        )
    );
