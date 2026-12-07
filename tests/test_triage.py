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


def test_quatre_niveaux_et_delais_de_rappel(moteur):
    assert [n for n in sorted(moteur.niveaux, key=moteur.ordre, reverse=True)] == \
        ["rouge", "orange", "jaune", "bleu", "non_classe"]
    assert moteur.delai_rappel("orange") == 15
    assert moteur.delai_rappel("jaune") == 30
    assert moteur.delai_rappel("bleu") is None and moteur.delai_rappel("rouge") is None


def test_fievre_bebe_selon_age(moteur):
    def niveau(age, temperature):
        return moteur.evaluer(DossierPatient(age=age, constantes={"temperature": temperature})).niveau
    assert niveau(0.1, 38.0) == "orange"      # moins de 3 mois
    assert niveau(0.4, 38.0) == "orange"      # 3 à 6 mois (à valider)
    assert niveau(0.4, 37.8) == "non_classe"
    assert niveau(0.7, 38.5) == "non_classe"  # plus de 6 mois : pas cette règle


def test_vertige_jaune_vertige_grave_rouge(moteur):
    assert moteur.evaluer(DossierPatient(symptomes={"vertige"})).niveau == "jaune"
    assert moteur.evaluer(DossierPatient(symptomes={"vertige", "vertige_grave"})).niveau == "rouge"


# -- Règles ajoutées à partir de sources publiques (NHS, Epi-Suisse…) ------------------
@pytest.mark.parametrize("symptomes, niveau", [
    ({"confusion"}, "rouge"),
    ({"etouffement"}, "rouge"),
    ({"accouchement"}, "rouge"),
    ({"eruption_non_effacable"}, "orange"),
    ({"fievre", "raideur_nuque"}, "orange"),
    ({"chute_hauteur"}, "orange"),
    ({"accident_grave"}, "orange"),
    ({"choc_tete", "signe_grave_tete"}, "orange"),
    ({"selles_noires", "vertige"}, "orange"),
    ({"grossesse", "saignement_vaginal", "vertige"}, "orange"),
    ({"hypoglycemie"}, "orange"),
    ({"douleur_testicule"}, "orange"),
    ({"retention_urinaire"}, "orange"),
    ({"selles_noires"}, "orange"),
    ({"grossesse", "saignement_vaginal"}, "orange"),
    ({"grossesse", "cephalee"}, "orange"),
    ({"choc_tete", "vomissement"}, "orange"),
    ({"electrocution"}, "orange"),
    ({"choc_tete"}, "jaune"),
    # seuls, ces signes ne servent qu'en combinaison
    ({"fievre"}, "non_classe"),
    ({"cephalee"}, "non_classe"),
    ({"grossesse"}, "non_classe"),
    ({"saignement_vaginal"}, "non_classe"),
])
def test_regles_sources_publiques(moteur, symptomes, niveau):
    assert moteur.evaluer(DossierPatient(symptomes=symptomes)).niveau == niveau


@pytest.mark.parametrize("constantes, niveau", [
    ({"spo2": 92}, "orange"),
    ({"spo2": 95}, "non_classe"),
    ({"glycemie": 3.5}, "orange"),
    ({"glycemie": 5.5}, "non_classe"),
    ({"pas": 185, "pad": 95}, "orange"),
    ({"pas": 160, "pad": 125}, "orange"),
])
def test_constantes_sources_publiques(moteur, constantes, niveau):
    assert moteur.evaluer(DossierPatient(constantes=constantes)).niveau == niveau


def test_chaque_regle_a_une_source(moteur):
    for regle in moteur.regles:
        assert regle.get("source"), regle["id"]
        assert regle.get("statut") in ("source", "a_valider"), regle["id"]


@pytest.mark.parametrize("dossier, niveau", [
    (DossierPatient(symptomes={"hemoptysie"}), "orange"),
    (DossierPatient(symptomes={"fievre", "chimiotherapie"}), "orange"),
    (DossierPatient(symptomes={"chimiotherapie"}, constantes={"temperature": 38.2}), "orange"),
    (DossierPatient(symptomes={"chimiotherapie"}), "non_classe"),
    (DossierPatient(symptomes={"urgence_oeil"}), "orange"),
    (DossierPatient(symptomes={"fracture_ouverte"}), "orange"),
    (DossierPatient(symptomes={"fracture"}), "orange"),
    (DossierPatient(symptomes={"plaie"}), "jaune"),
    (DossierPatient(constantes={"temperature": 40.1}), "jaune"),
    (DossierPatient(constantes={"temperature": 41}), "orange"),
    (DossierPatient(constantes={"temperature": 39.5}), "non_classe"),
])
def test_deuxieme_passe(moteur, dossier, niveau):
    assert moteur.evaluer(dossier).niveau == niveau


# -- Enfants (NHS, NICE, UKBB, Tox Info Suisse, OFSP) ----------------------------------
@pytest.mark.parametrize("dossier, niveau", [
    (DossierPatient(symptomes={"enfant", "fievre", "somnolence"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "peau_marbree"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "respiration_rapide"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "cri_anormal"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "refus_alimentaire"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "mou"}), "orange"),
    (DossierPatient(symptomes={"fievre", "photophobie"}), "orange"),
    (DossierPatient(symptomes={"fievre", "fontanelle_bombee"}), "orange"),
    (DossierPatient(symptomes={"choc_tete"}, age=0.5), "orange"),
    (DossierPatient(symptomes={"choc_tete"}, age=30), "jaune"),
    (DossierPatient(symptomes={"pile_bouton"}), "orange"),
    (DossierPatient(symptomes={"enfant", "respiration_rapide"}), "orange"),
    (DossierPatient(symptomes={"enfant", "couches_seches"}), "orange"),
    (DossierPatient(symptomes={"enfant", "cri_anormal"}), "orange"),
    (DossierPatient(symptomes={"fontanelle_bombee"}), "orange"),
    (DossierPatient(symptomes={"enfant"}, constantes={"temperature": 35.5}), "orange"),
    (DossierPatient(age=0.4, constantes={"temperature": 39.2}), "orange"),
    (DossierPatient(symptomes={"fievre", "voyage_tropical"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "maladie_chronique"}), "orange"),
    (DossierPatient(symptomes={"enfant", "fievre", "frissons"}), "jaune"),
    (DossierPatient(symptomes={"enfant", "fievre", "articulation_gonflee"}), "jaune"),
    # sans « enfant », ces signes seuls ne suffisent pas
    (DossierPatient(symptomes={"respiration_rapide"}), "non_classe"),
    (DossierPatient(symptomes={"fievre", "frissons"}), "non_classe"),
])
def test_regles_enfants(moteur, dossier, niveau):
    assert moteur.evaluer(dossier).niveau == niveau



def test_144_direct_seulement_quand_quelques_minutes_comptent(moteur):
    """Télémédecine : un médecin rappelle dans les 15 min et décide du 144.
    Le 144 direct est réservé à cette liste : la changer doit être une décision consciente."""
    assert {r["id"] for r in moteur.regles if r["niveau"] == "rouge"} == {
        "inconscience", "douleur_thoracique", "detresse_respiratoire", "cyanose", "signes_avc",
        "anaphylaxie", "hemorragie_grave", "convulsions", "brulure_grave", "idees_suicidaires",
        "hypotension_severe", "hypotension_tachycardie", "confusion_soudaine", "etouffement",
        "accouchement"}


def test_regles_passees_en_orange_signalees(moteur):
    for r in moteur.regles:
        if r.get("note_niveau"):                       # la source dit 999, le service a choisi orange
            assert r["niveau"] == "orange" and r["statut"] == "a_valider", r["id"]


# -- 2e série (déc. 2026) : situations fréquentes au téléphone --------------------------
@pytest.mark.parametrize("dossier, niveau", [
    (DossierPatient(symptomes={"fourmillements_un_cote"}), "orange"),
    (DossierPatient(symptomes={"palpitations"}), "orange"),
    (DossierPatient(symptomes={"palpitations", "douleur_thoracique"}), "rouge"),
    (DossierPatient(symptomes={"douleur_mollet"}), "jaune"),
    (DossierPatient(symptomes={"douleur_mollet", "operation_recente"}), "orange"),
    (DossierPatient(symptomes={"douleur_mollet", "detresse_respiratoire"}), "rouge"),
    (DossierPatient(symptomes={"operation_recente"}), "non_classe"),
    (DossierPatient(symptomes={"gorge_bloquee"}), "orange"),
    (DossierPatient(symptomes={"enfant", "ventre_dur"}), "orange"),
    (DossierPatient(symptomes={"ventre_dur"}), "non_classe"),
    (DossierPatient(symptomes={"occlusion"}), "orange"),
    (DossierPatient(symptomes={"urines_diminuees"}), "jaune"),
    (DossierPatient(symptomes={"urines_diminuees", "fievre"}), "orange"),
    (DossierPatient(symptomes={"enfant", "urines_diminuees"}), "orange"),
    (DossierPatient(symptomes={"fievre_prolongee"}), "jaune"),
    (DossierPatient(symptomes={"sueurs_nocturnes"}), "non_classe"),
    (DossierPatient(symptomes={"enfant", "fievre", "vaccin_recent"}), "jaune"),
    # un vaccin récent ne baisse jamais le niveau : bébé de 2 mois à 38,5 °C reste orange
    (DossierPatient(symptomes={"enfant", "fievre", "vaccin_recent"}, age=0.17,
                    constantes={"temperature": 38.5}), "orange"),
    (DossierPatient(symptomes={"vaccin_recent"}), "non_classe"),
])
def test_deuxieme_serie(moteur, dossier, niveau):
    assert moteur.evaluer(dossier).niveau == niveau
