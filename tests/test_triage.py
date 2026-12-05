"""Tests du moteur de triage : la sécurité avant tout.

Lancer avec :  pytest
"""

from pathlib import Path

import pytest

from assistant.core.dossier import DossierPatient
from assistant.core.triage import MoteurTriage

REGLES = Path(__file__).parents[1] / "data" / "regles_triage.yaml"


@pytest.fixture
def moteur():
    return MoteurTriage(REGLES)


def test_urgence_immediate_toujours_rouge(moteur):
    dossier = DossierPatient(urgence_immediate=True)
    assert moteur.evaluer(dossier).niveau == "rouge"


def test_aucune_regle_donne_non_classe_et_jamais_vert(moteur):
    dossier = DossierPatient(motif_texte="J'ai mal à la gorge")
    assert moteur.evaluer(dossier).niveau == "non_classe"


def test_seuil_de_tension(moteur):
    assert moteur.evaluer(DossierPatient(constantes={"pas": 65})).niveau == "rouge"


def test_combinaison_tension_et_pouls(moteur):
    tachycarde = DossierPatient(constantes={"pas": 95, "fc": 120})
    assert moteur.evaluer(tachycarde).niveau == "rouge"
    # Même tension, pouls normal : la règle combinée ne s'applique pas
    normal = DossierPatient(constantes={"pas": 95, "fc": 80})
    assert moteur.evaluer(normal).niveau == "non_classe"


def test_constante_inconnue_ne_declenche_rien(moteur):
    # Sans pouls mesuré, la règle « PAS ≤ 100 et FC > 100 » ne peut pas s'appliquer
    assert moteur.evaluer(DossierPatient(constantes={"pas": 95})).niveau == "non_classe"


def test_le_plus_grave_l_emporte(moteur):
    # Intoxication seule = orange ; avec détresse respiratoire = rouge
    assert moteur.evaluer(DossierPatient(symptomes={"intoxication"})).niveau == "orange"
    resultat = moteur.evaluer(DossierPatient(symptomes={"intoxication", "detresse_respiratoire"}))
    assert resultat.niveau == "rouge"
    assert {r["id"] for r in resultat.regles_declenchees} == {"intoxication", "detresse_respiratoire"}
    assert resultat.numeros_supplementaires == ["145"]


def test_un_des_symptomes(moteur):
    for symptome in ("signes_avc", "vertige_grave", "cephalee_brutale"):
        assert moteur.evaluer(DossierPatient(symptomes={symptome})).niveau == "rouge"


def test_valeurs_du_dossier_age_et_intensite(moteur):
    nourrisson = DossierPatient(age=0.17, constantes={"temperature": 38.2})
    assert moteur.evaluer(nourrisson).niveau == "orange"
    enfant = DossierPatient(age=4, constantes={"temperature": 38.2})
    assert moteur.evaluer(enfant).niveau == "non_classe"
    assert moteur.evaluer(DossierPatient(intensite=9)).niveau == "orange"


def test_chaque_regle_a_une_source():
    import yaml
    regles = yaml.safe_load(open(REGLES, encoding="utf-8"))["regles"]
    for regle in regles:
        assert regle.get("source"), regle["id"]
        assert regle.get("statut") in ("source", "a_valider"), regle["id"]
