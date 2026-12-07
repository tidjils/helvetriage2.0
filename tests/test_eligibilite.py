"""Décisions d'audit : adresse pour tous, accès réservé (résidents assurés, touristes en Valais)."""

from pathlib import Path

import pytest

from assistant.core.conversation import Conversation
from assistant.core.langue import charger_contenus
from assistant.core.localisation import Localisateur
from assistant.core.orientation import charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from tests.aide import repondre_jusqua
from tests.test_rendez_vous import agenda

RACINE = Path(__file__).parents[1]
NUMEROS = RACINE / "config" / "numeros_urgence.yaml"


@pytest.fixture
def conversation():
    script, textes = charger_contenus("de")
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(NUMEROS), "de",
                        detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"),
                        localisateur=Localisateur(None, RACINE / "data" / "localites_principales.yaml"),
                        numeros_du_canton=lambda c: charger_numeros(NUMEROS, c),
                        agenda=agenda(), cantons_touristes=["VS"])


def test_a_l_etranger_seulement_le_112(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"en_suisse": "nein"})
    assert tour.terminee and conversation.dossier.eligibilite == "etranger"
    assert [o["telephone"] for o in tour.options] == ["112"]
    assert "144" not in tour.message
    assert conversation.dossier.nom is None                 # pas de questionnaire


def test_resident_assure_parcours_complet_avec_carte(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"localisation_texte": "Bundesplatz 3, 3011 Bern"})
    assert conversation.dossier.eligibilite == "resident" and conversation.dossier.canton == "BE"
    assert conversation.phase == "creneau"
    conversation.repondre("1")
    assert conversation.phase == "carte"                     # la carte est demandée


def test_touriste_en_valais_accepte_sans_carte(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"localisation_texte": "Avenue de Lausanne 3, 1950 Sion",
                                          "assure_suisse": "nein"})
    assert conversation.dossier.canton == "VS"               # « Lausanne » dans la rue ne trompe pas
    assert conversation.dossier.eligibilite == "touriste"
    assert conversation.phase == "creneau"
    tour = conversation.repondre("1")
    assert tour.terminee and conversation.dossier.carte_assurance is None   # pas de carte demandée


def test_touriste_hors_valais_numeros_seulement(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"localisation_texte": "Rue du Lac 4, 1003 Lausanne",
                                          "assure_suisse": "nein"})
    assert tour.terminee and conversation.dossier.eligibilite == "non_eligible"
    telephones = [o["telephone"] for o in tour.options]
    assert telephones[0] == "144" and "112" in telephones and "145" in telephones
    assert "058 6 116 116" in telephones                     # médecin de garde vaudois
    assert tour.choix == [] and conversation.dossier.nom is None


def test_urgence_passe_avant_l_eligibilite(conversation):
    conversation.demarrer()
    conversation.repondre("ja")
    conversation.repondre("079 123 45 67")         # téléphone
    conversation.repondre("Starke Brustschmerzen")          # avant même la question du pays
    tour = conversation.repondre("ja, jetzt")                # « en ce moment ? » -> oui
    assert tour.terminee and tour.niveau == "rouge"


def test_fiche_indique_le_type_d_acces(conversation):
    conversation.demarrer()
    repondre_jusqua(conversation, {"localisation_texte": "Bahnhofstrasse 1, Zermatt Sion",
                                   "assure_suisse": "nein"}, arret="nom")
    fiche = conversation.fiche()["patient"]
    assert fiche["eligibilite"] == "touriste" and fiche["eligibilite_libelle"] == "Feriengast (Kanton VS)"


@pytest.mark.parametrize("adresse, canton", [
    ("Avenue de Lausanne 3, 1950 Sion", "VS"),
    ("Rue de Berne 5, 1201 Genève", "GE"),
    ("Zürichstrasse 5, 3000 Bern", "BE"),
    ("Geneva", "GE"),
])
def test_adresse_la_localite_en_fin_d_adresse_gagne(adresse, canton):
    loc = Localisateur(None, RACINE / "data" / "localites_principales.yaml")
    assert loc.resoudre(adresse).canton == canton


@pytest.mark.parametrize("texte, attendu", [
    ("3 juillet 1980", "1980-07-03"),        # n'est plus lu comme « juin »
    ("3 juil. 1980", "1980-07-03"),
    ("March 14, 1965", "1965-03-14"),        # mois anglais dans le chat allemand (touristes)
    ("14. März 1965", "1965-03-14"),
    ("1er août 1990", "1990-08-01"),
])
def test_dates_dans_toutes_les_langues(texte, attendu):
    from assistant.core.dates import lire_date
    assert lire_date(texte, ["januar"]).isoformat() == attendu
