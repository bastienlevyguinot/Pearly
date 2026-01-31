# Decision Tree: Arbre de décision - CCPMA PRÉVOYANCE Régime d’adhésion
# Version: 1.0.0
# Generated: 2026-01-31T12:21:33.789704

package insurance.1070– 01_2024

default decision = "unknown"


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "not_covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}
