-- =============================================================================
-- MISE À JOUR DES POLITIQUES RLS POUR PERMETTRE L'ÉCRITURE
-- =============================================================================
-- À exécuter dans la console SQL de Supabase pour permettre les tests

-- Supprimer les anciennes politiques restrictives
DROP POLICY IF EXISTS "Allow read for authenticated users" ON kg_nodes;
DROP POLICY IF EXISTS "Allow write for service role" ON kg_nodes;
DROP POLICY IF EXISTS "Allow read for authenticated users" ON kg_edges;
DROP POLICY IF EXISTS "Allow write for service role" ON kg_edges;
DROP POLICY IF EXISTS "Allow read for authenticated users" ON decision_tree_nodes;
DROP POLICY IF EXISTS "Allow write for service role" ON decision_tree_nodes;

-- Créer des politiques permissives pour le développement
-- (À remplacer par des politiques plus restrictives en production)

-- KG_NODES - Lecture et écriture pour tous
CREATE POLICY "Allow all operations" ON kg_nodes
    FOR ALL 
    USING (true)
    WITH CHECK (true);

-- KG_EDGES - Lecture et écriture pour tous
CREATE POLICY "Allow all operations" ON kg_edges
    FOR ALL 
    USING (true)
    WITH CHECK (true);

-- DECISION_TREE_NODES - Lecture et écriture pour tous
CREATE POLICY "Allow all operations" ON decision_tree_nodes
    FOR ALL 
    USING (true)
    WITH CHECK (true);

-- Vérification
SELECT tablename, policyname FROM pg_policies 
WHERE tablename IN ('kg_nodes', 'kg_edges', 'decision_tree_nodes');
