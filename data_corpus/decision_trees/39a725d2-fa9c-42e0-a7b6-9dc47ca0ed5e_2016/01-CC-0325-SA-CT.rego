# Decision Tree: Arbre de décision - Régime frais de santé
# Version: 1.0.0
# Generated: 2026-01-31T12:20:32.464749

package insurance.2016/01_cc_0325_sa_ct

default decision = "unknown"


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "not_covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}
