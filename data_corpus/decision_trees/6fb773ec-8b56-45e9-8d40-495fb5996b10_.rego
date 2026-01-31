# Decision Tree: Arbre de décision - 
# Version: 1.0.0
# Generated: 2026-01-31T12:21:05.483078

package insurance.

default decision = "unknown"


decision = "not_covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}
