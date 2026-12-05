"""Tests de l'orientation (Suisse) : numéros, annuaire et règles de sécurité sur les adresses."""

import csv
from pathlib import Path

import pytest

from assistant.core.langue import charger_contenus
from assistant.core.orientation import (Etablissement, SourceAnnuaire, SourceEtablissements,
                                        charger_numeros, etablissements_proches,
                                        message_orientation)

NUMEROS = Path(__file__).parents[1] / "config" / "numeros_urgence.yaml"
_, TEXTES_FR = charger_contenus("fr")
_, TEXTES_DE = charger_contenus("de")


class SourceFactice(SourceEtablissements):
    """Établissements fictifs, pour tester sans réseau."""

    def rechercher(self, latitude, longitude, rayon_km):
        return [
            Etablissement("Hôpital Loin", 46.30, 6.20, telephone="+41 00 000 00 01"),
            Etablissement("Hôpital Proche", 46.21, 6.15, telephone="+41 00 000 00 02", horaires="24/7"),
            Etablissement("Hôpital Moyen", 46.25, 6.16),
        ]


@pytest.fixture
def annuaire(tmp_path):
    chemin = tmp_path / "annuaire.csv"
    lignes = [
        {"nom": "Hôpital A (fictif)", "type": "hopital", "urgences": "oui", "telephone": "+41 00 000 00 10",
         "canton": "VD", "latitude": "46.52", "longitude": "6.63"},
        {"nom": "Clinique B (fictive)", "type": "clinique", "urgences": "inconnu", "telephone": "",
         "canton": "VD", "latitude": "46.53", "longitude": "6.64"},
        {"nom": "Hôpital C (fictif, loin)", "type": "hopital", "urgences": "oui", "telephone": "",
         "canton": "ZH", "latitude": "47.37", "longitude": "8.54"},
    ]
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=lignes[0].keys())
        w.writeheader()
        w.writerows(lignes)
    return chemin


def test_numeros_nationaux():
    numeros = charger_numeros(NUMEROS)
    assert numeros["urgence_medicale"]["numero"] == "144"
    assert numeros["general"]["numero"] == "112"


def test_garde_vaud_et_canton_non_renseigne():
    assert charger_numeros(NUMEROS, "VD")["garde"]["numero"] == "058 6 116 116"
    assert charger_numeros(NUMEROS, "ZH")["garde"]["numero"] == "0800 33 66 55"
    assert charger_numeros(NUMEROS, "GE")["garde"] is None


def test_vert_sans_numero_de_garde_renvoie_au_medecin_traitant():
    message = message_orientation("vert", charger_numeros(NUMEROS, "GE"), TEXTES_FR, "fr")
    assert "médecin traitant" in message and "144" in message


def test_tri_par_distance():
    proches = etablissements_proches(SourceFactice(), 46.20, 6.14, nombre=2)
    assert [e.nom for e in proches] == ["Hôpital Proche", "Hôpital Moyen"]


def test_rouge_jamais_d_adresse():
    proches = etablissements_proches(SourceFactice(), 46.20, 6.14)
    message = message_orientation("rouge", charger_numeros(NUMEROS, "VD"), TEXTES_FR, "fr", proches)
    assert "144" in message
    assert "Hôpital" not in message


def test_orange_numero_puis_etablissements():
    proches = etablissements_proches(SourceFactice(), 46.20, 6.14)
    message = message_orientation("orange", charger_numeros(NUMEROS, "GE"), TEXTES_FR, "fr", proches)
    assert message.index("144") < message.index("Hôpital Proche")
    assert "accompagné" in message


def test_annuaire_strict_ne_garde_que_les_urgences_confirmees(annuaire):
    proches = etablissements_proches(SourceAnnuaire(annuaire, urgences_seulement=True), 46.52, 6.63)
    assert [e.nom for e in proches] == ["Hôpital A (fictif)"]


def test_annuaire_confirmes_d_abord_et_cliniques_exclues(tmp_path):
    chemin = tmp_path / "a.csv"
    chemin.write_text(
        "nom,type,urgences,telephone,latitude,longitude\n"
        "Spital proche non confirme,hopital,inconnu,,46.521,6.631\n"
        "Spital plus loin confirme,hopital,oui,+41 00 000 00 20,46.55,6.65\n"
        "Clinique,clinique,inconnu,,46.520,6.630\n"
        "Reha sans urgences,hopital,non,,46.520,6.630\n", encoding="utf-8")
    proches = etablissements_proches(SourceAnnuaire(chemin), 46.52, 6.63)
    assert [e.nom for e in proches] == ["Spital plus loin confirme", "Spital proche non confirme"]



def test_orientation_en_allemand():
    proches = etablissements_proches(SourceFactice(), 46.20, 6.14)
    rouge = message_orientation("rouge", charger_numeros(NUMEROS), TEXTES_DE, "de", proches)
    assert "144" in rouge and "Spital" in rouge and "Hôpital" not in rouge
    vert = message_orientation("vert", charger_numeros(NUMEROS, "VD"), TEXTES_DE, "de")
    assert "058 6 116 116" in vert and "Waadt" in vert


def test_numeros_supplementaires_meme_en_rouge():
    message = message_orientation("rouge", charger_numeros(NUMEROS), TEXTES_DE, "de",
                                  numeros_supplementaires=["143"])
    assert "144" in message and "143" in message and "Dargebotene Hand" in message
