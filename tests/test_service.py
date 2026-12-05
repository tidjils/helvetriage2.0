"""Tests du service (la logique derrière l'API)."""

import pytest

from assistant.service import ConversationIntrouvable, ServiceConversations


@pytest.fixture
def service():
    return ServiceConversations()


def test_creation_en_allemand_par_defaut(service):
    nouvelle = service.creer()
    assert nouvelle["urgence"] == "144" and "Bewusstsein" in nouvelle["message"]


def test_les_urgences_en_premier_dans_le_tableau_de_bord(service):
    calme = service.creer()["id"]
    service.envoyer(calme, "ja")
    urgent = service.creer()["id"]
    reponse = service.envoyer(urgent, "nein")
    assert reponse["terminee"] and reponse["niveau"] == "rouge"
    fiches = service.liste_fiches()
    assert [f["id"] for f in fiches] == [urgent, calme]
    assert fiches[0]["niveau_libelle"] == "ROT"


def test_fiche_detaillee(service):
    identifiant = service.creer()["id"]
    service.envoyer(identifiant, "nein")
    fiche = service.fiche(identifiant)
    assert fiche["regles"][0]["description"] == "Atmung nicht normal oder bewusstlos"
    assert "VORKONSULTATIONSBERICHT" in fiche["texte"]
    assert len(fiche["transcription"]) >= 3


def test_conversation_inconnue(service):
    with pytest.raises(ConversationIntrouvable):
        service.envoyer("inconnu", "ja")
