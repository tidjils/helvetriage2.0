"""Tests des solutions proposées au patient et de la localisation."""

from pathlib import Path

import pytest

from assistant.core.langue import charger_contenus
from assistant.core.localisation import Localisateur
from assistant.core.orientation import Etablissement, charger_numeros, options_orientation
from assistant.service import ServiceConversations
from tests.aide import repondre_jusqua

RACINE = Path(__file__).parents[1]
NUMEROS = RACINE / "config" / "numeros_urgence.yaml"
_, TEXTES = charger_contenus("de")
PROCHE = Etablissement("Spital A (fictif)", 46.95, 7.44, telephone="+41 00 000 00 01",
                       adresse="Teststrasse 1", urgences="oui", distance_km=1.2)


def types(options):
    return [o["type"] for o in options]


def test_rouge_144_d_abord_puis_en_attendant_et_jamais_d_hopital():
    options = options_orientation("rouge", charger_numeros(NUMEROS, "BE"), TEXTES, "de",
                                  [PROCHE], ["143"])
    assert options[0]["telephone"] == "144" and options[0]["importance"] == "primaire"
    assert options[1]["etapes"]                           # « Während Sie warten »
    assert any(o["telephone"] == "143" for o in options)
    assert "etablissement" not in types(options)


def test_rouge_hopitaux_en_information_si_active():
    options = options_orientation("rouge", charger_numeros(NUMEROS), TEXTES, "de", [PROCHE],
                                  etablissements_en_rouge=True)
    carte = next(o for o in options if o["type"] == "etablissement")
    assert "zuerst die 144" in carte["description"]


def test_orange_plusieurs_solutions():
    options = options_orientation("orange", charger_numeros(NUMEROS, "VD"), TEXTES, "de",
                                  [PROCHE], ["145"], localisation_connue=True)
    assert types(options) == ["rappel", "appel", "etablissement", "appel", "appel"]
    assert options[1]["telephone"] == "145"
    assert options[2]["itineraire"].startswith("https://www.google.com/maps")
    assert options[3]["telephone"] == "058 6 116 116"          # médecin de garde VD
    assert options[-1]["telephone"] == "144"


def test_non_urgent_medecin_traitant_et_localisation_manquante():
    options = options_orientation("non_classe", charger_numeros(NUMEROS), TEXTES, "de")
    titres = [o["titre"] for o in options]
    assert "Ihre Hausärztin / Ihr Hausarzt" in titres
    assert "Nächste Notfallstation" in titres                  # invite à donner la PLZ
    assert options[-1]["telephone"] == "144"


@pytest.fixture
def localisateur():
    return Localisateur(None, RACINE / "data" / "localites_principales.yaml")


@pytest.mark.parametrize("texte, canton", [
    ("3011 Bern", "BE"), ("in Lausanne", "VD"), ("Genf", "GE"), ("St. Gallen", "SG"),
    ("ich bin in Zürich", "ZH"), ("Biel", "BE"),
])
def test_localites_principales(localisateur, texte, canton):
    assert localisateur.resoudre(texte).canton == canton


def test_localite_inconnue(localisateur):
    assert localisateur.resoudre("irgendwo") is None


def test_code_postal_avec_fichier_swisstopo(tmp_path):
    chemin = tmp_path / "localites.csv"
    chemin.write_text("plz,localite,canton,latitude,longitude\n"
                      "1950,Sion,VS,46.23,7.36\n", encoding="utf-8")
    lieu = Localisateur(chemin, RACINE / "data" / "localites_principales.yaml").resoudre("1950")
    assert lieu.localite == "Sion" and lieu.canton == "VS"


def test_parcours_complet_lausanne_donne_le_medecin_de_garde_vaudois():
    service = ServiceConversations()
    ident = service.creer()["id"]
    repondre_jusqua(service.sessions[ident].conversation,
                    {"localisation_texte": "1004 Lausanne", "sexe": "Mann"})
    service.envoyer(ident, "1")
    reponse = service.envoyer(ident, "nicht dabei")
    assert reponse["terminee"]
    telephones = [o["telephone"] for o in reponse["options"]]
    assert "058 6 116 116" in telephones and "144" in telephones
