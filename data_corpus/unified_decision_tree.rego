# Arbre de décision unifié - AGRICA
# Généré automatiquement le 2026-01-31 12:21
# Source: 14 documents

package insurance.agrica

import rego.v1

# Décision par défaut
default decision := "unknown"
default amount := "0"

# Règle principale: vérifier les exclusions d'abord
decision := "not_covered" if {
    input.is_excluded == true
}

# Règles de couverture par type de demande

# Hospitalisation
decision := "covered" if {
    input.request_type == "hospitalisation"
    not input.is_excluded
}

amount := "100% BR + 150% frais réels" if {
    input.request_type == "hospitalisation"
    decision == "covered"
}

# Optique
decision := "covered" if {
    input.request_type == "optique"
    not input.is_excluded
}

amount := "Forfait selon équipement" if {
    input.request_type == "optique"
    decision == "covered"
}

# Dentaire  
decision := "covered" if {
    input.request_type == "dentaire"
    not input.is_excluded
}

amount := "125% à 300% BR selon acte" if {
    input.request_type == "dentaire"
    decision == "covered"
}

# Consultation
decision := "covered" if {
    input.request_type == "consultation"
    not input.is_excluded
}

amount := "100% BR" if {
    input.request_type == "consultation"
    decision == "covered"
}

# Pharmacie
decision := "covered" if {
    input.request_type == "pharmacie"
    not input.is_excluded
}

amount := "65% à 100% selon vignette" if {
    input.request_type == "pharmacie"
    decision == "covered"
}

# Maternité
decision := "covered" if {
    input.request_type == "maternite"
    not input.is_excluded
}

amount := "Forfait naissance + frais" if {
    input.request_type == "maternite"
    decision == "covered"
}

# Invalidité (Prévoyance)
decision := "covered" if {
    input.request_type == "invalidite"
    input.category in ["cadre", "non_cadre"]
    not input.is_excluded
}

amount := "Rente selon catégorie et taux" if {
    input.request_type == "invalidite"
    decision == "covered"
}

# Incapacité (Prévoyance)
decision := "covered" if {
    input.request_type == "incapacite"
    not input.is_excluded
}

amount := "Indemnités journalières selon ancienneté" if {
    input.request_type == "incapacite"
    decision == "covered"
}

# Décès (Prévoyance)
decision := "covered" if {
    input.request_type == "deces"
    not input.is_excluded
}

amount := "Capital selon situation familiale" if {
    input.request_type == "deces"
    decision == "covered"
}

# Liste des exclusions standards
exclusions := [
    "chirurgie_esthetique",
    "sports_risque", 
    "actes_non_prescrits",
    "cure_thermale_non_prescrite",
    "medecine_douce_non_conventionnee"
]

is_standard_exclusion if {
    input.situation in exclusions
}

# Conditions générales
conditions := {
    "delai_carence": "3 mois pour optique/dentaire",
    "franchise": "Selon contrat",
    "plafond_annuel": "Selon garantie",
    "tiers_payant": "Réseau partenaire"
}
