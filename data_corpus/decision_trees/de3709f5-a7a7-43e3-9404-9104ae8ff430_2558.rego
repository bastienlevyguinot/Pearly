# Decision Tree: Arbre de décision - Complémentaire Santé
# Version: 1.0.0
# Generated: 2026-01-31T12:19:04.189792

package insurance.2558

default decision = "unknown"


decision = "covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}


decision = "not_covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}
