# Decision Tree: Arbre de décision - N/A
# Version: 1.0.0
# Generated: 2026-01-31T12:18:33.469198

package insurance.n/a

default decision = "unknown"


decision = "not_covered" {
    input.request_type in ["hospitalisation", "optique", "dentaire", "consultation"]
}
