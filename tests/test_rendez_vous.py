"""Tests de l'agenda (créneaux de rappel) et de la carte d'assurance."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from assistant.core.agenda import Agenda, libelle_creneau
from assistant.core.conversation import Conversation
from assistant.core.langue import charger_contenus, charger_yaml
from assistant.core.orientation import charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from tests.aide import repondre_jusqua

RACINE = Path(__file__).parents[1]
ZURICH = ZoneInfo("Europe/Zurich")
CONFIG = charger_yaml(RACINE / "config" / "settings.yaml")["agenda"]
_, TEXTES = charger_contenus("de")
# Jeudi 3 décembre 2026, 14h05 (heure suisse)
JEUDI = datetime(2026, 12, 3, 14, 5, tzinfo=ZURICH)
CARTE_VALIDE = "80756012345678901234"


def agenda(maintenant=JEUDI):
    return Agenda(CONFIG, maintenant=lambda: maintenant)


def test_creneaux_respectent_delai_et_duree():
    creneaux = agenda().prochains(3)
    assert [c.strftime("%H:%M") for c in creneaux] == ["14:40", "15:00", "15:20"]


def test_vendredi_soir_on_passe_au_samedi_puis_au_lundi():
    vendredi_soir = datetime(2026, 12, 4, 17, 50, tzinfo=ZURICH)
    creneaux = agenda(vendredi_soir).prochains(12)
    assert creneaux[0] == datetime(2026, 12, 5, 9, 0, tzinfo=ZURICH)        # samedi 9h
    assert creneaux[-1].weekday() == 0                                      # lundi (dimanche fermé)


def test_creneau_reserve_n_est_plus_propose():
    a = agenda()
    premier = a.prochains(1)[0]
    assert a.reserver(premier)
    assert not a.reserver(premier)
    assert premier not in a.prochains(3)


def test_libelle_en_allemand():
    assert libelle_creneau(datetime(2026, 12, 3, 14, 40, tzinfo=ZURICH), TEXTES) == "Do, 03.12. um 14:40"


@pytest.fixture
def conversation():
    script, textes = charger_contenus("de")
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), "de",
                        detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"),
                        agenda=agenda())


def jusqu_au_creneau(c):
    c.demarrer()
    return repondre_jusqua(c, {"sexe": "Mann"})


def test_fin_non_urgente_propose_trois_creneaux_cliquables(conversation):
    tour = jusqu_au_creneau(conversation)
    assert not tour.terminee and "Termin" in tour.message
    assert [ch["valeur"] for ch in tour.choix] == ["1", "2", "3", "autres"]
    assert tour.choix[0]["libelle"] == "Do, 03.12. um 14:40"


def test_choix_puis_carte_valide(conversation):
    jusqu_au_creneau(conversation)
    tour = conversation.repondre("2")
    assert "Do, 03.12. um 15:00" in tour.message and "Versichertenkarte" in tour.message
    tour = conversation.repondre("8075 6012 3456 7890 1234")       # espaces acceptés
    assert tour.terminee
    assert conversation.dossier.carte_assurance == CARTE_VALIDE
    rappel = tour.options[0]
    assert rappel["type"] == "rappel" and "15:00" in rappel["description"]
    assert conversation.fiche()["patient"]["rendez_vous_libelle"] == "Do, 03.12. um 15:00"


def test_carte_20_chiffres_et_prefixe(conversation):
    jusqu_au_creneau(conversation)
    conversation.repondre("1")
    tour = conversation.repondre("807560123")
    assert not tour.terminee and "20 Ziffern" in tour.message and "9 Ziffern" in tour.message
    tour = conversation.repondre("12345678901234567890")
    assert not tour.terminee and "beginnt immer mit 807560" in tour.message
    tour = conversation.repondre(CARTE_VALIDE)
    assert tour.terminee and conversation.dossier.carte_assurance == CARTE_VALIDE


def test_carte_dix_erreurs_puis_on_continue(conversation):
    jusqu_au_creneau(conversation)
    conversation.repondre("1")
    for i in range(9):
        assert not conversation.repondre("123").terminee
    tour = conversation.repondre("123")                 # 10e erreur
    assert tour.terminee and conversation.dossier.carte_assurance is None
    assert "beim Rückruf" in tour.message


def test_autres_creneaux(conversation):
    jusqu_au_creneau(conversation)
    tour = conversation.repondre("autres")
    assert tour.choix[0]["libelle"] == "Do, 03.12. um 15:40"


def test_reponse_incomprise_repropose(conversation):
    jusqu_au_creneau(conversation)
    tour = conversation.repondre("morgen vielleicht")
    assert "1, 2 oder 3" in tour.message and tour.choix[0]["libelle"] == "Do, 03.12. um 14:40"


def test_pas_de_carte_sur_soi(conversation):
    jusqu_au_creneau(conversation)
    conversation.repondre("1")
    tour = conversation.repondre("Ich habe sie nicht dabei")
    assert tour.terminee and "beim Rückruf" in tour.message


def test_orange_pas_de_creneau_rappel_prioritaire(conversation):
    conversation.demarrer()
    tour = repondre_jusqua(conversation, {"motif_texte": "Er ist sehr schläfrig", "sexe": "Mann"})
    assert tour.terminee and tour.niveau == "orange" and tour.choix == []
