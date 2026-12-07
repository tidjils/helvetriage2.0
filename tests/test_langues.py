"""Parcours complets en français et en anglais (l'allemand est couvert ailleurs)."""

from pathlib import Path

import pytest
import yaml

from assistant.core.conversation import Conversation
from assistant.core.langue import charger_contenus
from assistant.core.orientation import charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from assistant.service import ServiceConversations
from tests.aide import repondre_jusqua
from tests.test_rendez_vous import agenda

RACINE = Path(__file__).parents[1]

REPONSES = {
    "fr": {"urgence_immediate": "oui", "motif_texte": "Mal de gorge", "en_suisse": "oui", "localisation_texte": "Rue du Lac 4, Lausanne", "assure_suisse": "oui",
           "nom": "Dupont", "prenom": "Marie", "date_naissance": "1er mars 1980", "sexe": "Femme",
           "email": "marie.dupont@exemple.ch", "debut": "depuis hier", "evolution": "pareil",
           "appareils": "aucun", "antecedents": "aucun", "traitements": "aucun", "allergies": "aucune",
           "grossesse": "non", "remarques": "non"},
    "en": {"urgence_immediate": "yes", "motif_texte": "Sore throat", "en_suisse": "yes", "localisation_texte": "Seestrasse 4, Zurich", "assure_suisse": "yes",
           "nom": "Smith", "prenom": "John", "date_naissance": "March 14, 1965", "sexe": "Man",
           "email": "john.smith@example.com", "debut": "since yesterday", "evolution": "the same",
           "appareils": "none", "antecedents": "none", "traitements": "none", "allergies": "none",
           "remarques": "no"},
}


def nouvelle(langue):
    script, textes = charger_contenus(langue)
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), langue,
                        detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"),
                        agenda=agenda())


@pytest.mark.parametrize("langue", ["de", "fr", "en"])
def test_memes_cles_et_memes_questions_que_l_allemand(langue):
    def cles(d, p=""):
        return set().union(*([{p + k} | cles(v, p + k + ".") for k, v in d.items()]
                             if isinstance(d, dict) else [set()]))
    de = yaml.safe_load(open(RACINE / "data" / "de" / "textes.yaml", encoding="utf-8"))
    autre = yaml.safe_load(open(RACINE / "data" / langue / "textes.yaml", encoding="utf-8"))
    assert cles(de) == cles(autre)
    s_de, _ = charger_contenus("de")
    s, t = charger_contenus(langue)
    assert [q["champ"] for q in s["questions"]] == [q["champ"] for q in s_de["questions"]]
    assert all(isinstance(m, str) for m in t["oui"] + t["non"])      # « no » YAML ≠ False


@pytest.mark.parametrize("langue", ["fr", "en"])
def test_parcours_complet_jusqu_a_la_carte(langue):
    c = nouvelle(langue)
    c.demarrer()
    tour = repondre_jusqua(c, REPONSES[langue])
    assert c.phase == "creneau" and len(tour.choix) == 4      # 3 créneaux + « autres »
    attendu = {"fr": "jeu. 03.12 à 14:40", "en": "Thu, 03.12. at 14:40"}[langue]
    assert tour.choix[0]["libelle"] == attendu
    assert c.dossier.date_naissance is not None and c.dossier.email
    c.repondre("1")
    tour = c.repondre("80756012345678901234")
    assert tour.terminee and c.dossier.carte_assurance == "80756012345678901234"


def test_anglais_douleur_thoracique_rouge_en_anglais():
    c = nouvelle("en")
    c.demarrer()
    c.repondre("yes")
    c.repondre("079 123 45 67")         # téléphone
    c.repondre("I have chest pain spreading to my left arm")
    tour = c.repondre("yes")                                 # happening right now
    assert tour.terminee and tour.niveau == "rouge"
    assert "Call 144" in tour.message
    assert "Chest pain / pressure" in c.fiche()["symptomes"]


def test_anglais_negation():
    c = nouvelle("en")
    c.demarrer()
    c.repondre("yes")
    c.repondre("079 123 45 67")         # téléphone
    tour = c.repondre("Cough, but no chest pain and not short of breath")
    assert not tour.terminee and c.dossier.symptomes == set()


def test_anglais_securite_non_donne_rouge():
    c = nouvelle("en")
    c.demarrer()
    tour = c.repondre("No, he doesn't respond")
    assert tour.terminee and tour.niveau == "rouge"


def test_anglais_intoxication_145_en_anglais():
    c = nouvelle("en")
    c.demarrer()
    c.repondre("yes")
    c.repondre("079 123 45 67")         # téléphone
    tour = c.repondre("My son drank bleach")
    assert "145" in tour.message and "Tox Info Suisse (poisoning)" in tour.message


def test_service_cree_une_conversation_dans_la_langue_demandee():
    service = ServiceConversations()
    assert "Before we start" in service.creer("en")["message"]
    assert "Avant tout" in service.creer("fr")["message"]
    assert "Bevor wir beginnen" in service.creer()["message"]


def test_service_refuse_une_langue_inconnue():
    with pytest.raises(ValueError):
        ServiceConversations().creer("xx")


def test_vue_medecin_dans_sa_langue_reponses_du_patient_intactes():
    service = ServiceConversations()
    ident = service.creer("en")["id"]
    service.envoyer(ident, "yes")
    service.envoyer(ident, "079 123 45 67")
    service.envoyer(ident, "Chest pain")
    fiche_de = service.fiche(ident, "de")
    assert fiche_de["langue"] == "en"
    assert fiche_de["niveau_libelle"] == "ROT"
    assert "Schmerzen / Druck in der Brust" in fiche_de["symptomes"]
    assert fiche_de["patient"]["motif"] == "Chest pain"            # le texte du patient, tel quel
    assert service.fiche(ident)["niveau_libelle"] == "RED"          # par défaut : langue du patient
    resume = service.liste_fiches("fr")[0]
    assert resume["langue"] == "en" and resume["niveau_libelle"] == "ROUGE"


def test_conversation_sans_reponse_pas_dans_la_liste_du_medecin():
    service = ServiceConversations()
    service.creer("de")                          # ouverte puis abandonnée (changement de langue)
    ident = service.creer("fr")["id"]
    assert service.liste_fiches() == []
    service.envoyer(ident, "oui")
    assert [f["id"] for f in service.liste_fiches()] == [ident]
