# Decision Tree: Arbre de décision - Contrat individuel complémentaire santé Evin
# Version: 1.0.0
# Generated: 2026-01-31T12:17:26.878469

package insurance.avenant 52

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
