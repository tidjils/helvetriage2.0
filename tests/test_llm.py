"""Branchement LLM : connecteur Claude (sans réseau) et garde-fous dans la conversation."""

import json

import pytest

from assistant.core.conversation import Conversation
from assistant.core.langue import RACINE, charger_contenus
from assistant.core.orientation import charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from assistant.llm.base import Analyse, ClientLLM
from assistant.llm.claude import ClientClaude

CONNUS = {"douleur_thoracique": "Douleur thoracique", "detresse_respiratoire": "Difficulté à respirer",
          "fievre": "Fièvre"}


def reponse_api(objet) -> dict:
    texte = objet if isinstance(objet, str) else json.dumps(objet)
    return {"content": [{"type": "text", "text": texte}]}


# -- Connecteur Claude -------------------------------------------------------------------

def test_analyse_garde_seulement_les_signes_et_statuts_connus():
    envoyes = []

    def envoyer(corps):
        envoyes.append(corps)
        return reponse_api({"symptomes": {"douleur_thoracique": "passe", "fievre": "nie",
                                          "appendicite": "present",          # pas dans la liste
                                          "detresse_respiratoire": "grave"}})  # statut inconnu
    client = ClientClaude("claude-haiku-5-5", envoyer=envoyer)
    analyse = client.analyser("j'avais mal à la poitrine hier, pas de fièvre", CONNUS, "fr")
    assert analyse.symptomes == {"douleur_thoracique": "passe", "fievre": "nie"}
    assert analyse.trouves() == {"douleur_thoracique"}                  # « nié » ignoré
    corps = envoyes[0]
    assert corps["model"] == "claude-haiku-5-5"
    assert "temperature" not in corps                     # interdit quand le modèle réfléchit (400)
    # seul le message en cours part vers l'API (pas de nom, d'adresse, de date de naissance)
    assert corps["messages"] == [{"role": "user", "content": "j'avais mal à la poitrine hier, pas de fièvre"}]


def test_json_entoure_de_texte_accepte():
    client = ClientClaude("m", envoyer=lambda c: reponse_api(
        'Voici : {"symptomes": {"detresse_respiratoire": "present"}} fin'))
    assert client.analyser("jarive pa a respiré", CONNUS, "fr").trouves() == {"detresse_respiratoire"}


@pytest.mark.parametrize("envoyer", [
    lambda c: (_ for _ in ()).throw(TimeoutError("réseau")),   # panne réseau
    lambda c: reponse_api("je ne sais pas"),                    # pas de JSON
    lambda c: {"error": {"type": "credit_balance_too_low"}},     # crédits épuisés
])
def test_panne_on_continue_sans_llm(envoyer):
    client = ClientClaude("m", envoyer=envoyer)
    assert client.analyser("mal à la poitrine", CONNUS, "fr").trouves() == set()


def test_symptome_actuel():
    client = ClientClaude("m", envoyer=lambda c: reponse_api({"reponse": "passe"}))
    assert client.symptome_actuel("c'était hier soir, là ça va", ["Douleur thoracique"], "fr") == "passe"
    client = ClientClaude("m", envoyer=lambda c: reponse_api({"reponse": "inconnu"}))
    assert client.symptome_actuel("euh", ["Douleur thoracique"], "fr") is None


def test_sans_cle_erreur_claire(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValueError, match="LLM_API_KEY"):
        ClientClaude("m")


# -- Garde-fous dans la conversation -------------------------------------------------------

class LLMTest(ClientLLM):
    def __init__(self, analyse=None, actuel=None, panne=False):
        self.analyse, self.actuel, self.panne = analyse or {}, actuel, panne

    def extraire_informations(self, message, dossier):
        pass

    def formuler_question(self, question, dossier):
        return question

    def analyser(self, message, symptomes_connus, langue):
        if self.panne:
            raise RuntimeError("API indisponible")
        return Analyse(self.analyse)

    def symptome_actuel(self, reponse, symptomes, langue):
        return self.actuel


def conversation(llm, langue="fr"):
    script, textes = charger_contenus(langue)
    return Conversation(MoteurTriage(RACINE / "data" / "regles_triage.yaml"), script, textes,
                        charger_numeros(RACINE / "config" / "numeros_urgence.yaml"), langue, llm=llm,
                        detecteur=DetecteurSymptomes(RACINE / "data" / "symptomes.yaml"))


def debut(c, motif):
    c.demarrer()
    c.repondre("oui")
    c.repondre("079 123 45 67")
    return c.repondre(motif)


def test_llm_comprend_une_faute_que_les_mots_cles_ratent():
    c = conversation(LLMTest({"detresse_respiratoire": "present"}))
    tour = debut(c, "jarive pa a respiré")
    assert "detresse_respiratoire" in c.dossier.symptomes
    assert "en ce moment" in tour.message                 # vérification avant le 144


def test_llm_ne_retire_jamais_un_signe_des_mots_cles():
    c = conversation(LLMTest({"douleur_thoracique": "nie"}))     # le LLM se trompe
    debut(c, "j'ai mal à la poitrine")
    assert "douleur_thoracique" in c.dossier.symptomes    # les mots-clés l'emportent


def test_llm_en_panne_les_mots_cles_suffisent():
    c = conversation(LLMTest(panne=True))
    tour = debut(c, "j'ai mal à la poitrine")
    assert "en ce moment" in tour.message


def test_reponse_pas_claire_comprise_par_le_llm_comme_passee():
    c = conversation(LLMTest(actuel="passe"))
    debut(c, "j'ai eu mal à la poitrine")
    tour = c.repondre("là ça va mieux")                   # aucun mot-clé clair : le LLM comprend « passé »
    assert not tour.terminee and c.triage.niveau == "orange"


def test_reponse_pas_claire_et_llm_hesitant_144():
    c = conversation(LLMTest(actuel=None))
    debut(c, "j'ai eu mal à la poitrine")
    c.repondre("là ça va mieux")                          # ambigu, LLM hésitant : on redemande
    tour = c.repondre("bof")
    assert tour.terminee and tour.niveau == "rouge"       # toujours ambigu : 144


def test_oui_explicite_le_llm_ne_peut_pas_annuler_le_144():
    c = conversation(LLMTest(actuel="passe"))
    debut(c, "j'ai mal à la poitrine")
    tour = c.repondre("oui")
    assert tour.terminee and tour.niveau == "rouge"


def test_service_claude_sans_cle_mode_mots_cles(monkeypatch, tmp_path):
    from assistant.service import ServiceConversations
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    service = ServiceConversations(base=":memory:")
    service.config["llm"] = {"fournisseur": "claude", "modele": "claude-haiku-5-5"}
    assert service._llm_par_defaut() is None


def test_erreur_http_affiche_la_raison_donnee_par_l_api():
    import io
    import urllib.error

    def envoyer(corps):
        corps_erreur = io.BytesIO(b'{"type":"error","error":{"type":"invalid_request_error","message":"model: not found"}}')
        raise urllib.error.HTTPError("https://api.anthropic.com/v1/messages", 400, "Bad Request", {}, corps_erreur)
    client = ClientClaude("m", envoyer=envoyer)
    assert client.analyser("mal à la poitrine", CONNUS, "fr").trouves() == set()
    assert client.derniere_erreur == "HTTP 400 : model: not found"


def test_service_auto_active_claude_si_cle(monkeypatch):
    from assistant.llm.claude import ClientClaude
    from assistant.service import ServiceConversations
    monkeypatch.setenv("LLM_API_KEY", "cle-de-test")
    service = ServiceConversations(base=":memory:")
    service.config["llm"] = {"fournisseur": "auto", "modele": "claude-haiku-5-5"}
    assert isinstance(service._llm_par_defaut(), ClientClaude)
    service.config["llm"] = {"fournisseur": "factice"}
    assert service._llm_par_defaut() is None


def test_service_auto_sans_cle_mode_mots_cles(monkeypatch):
    from assistant.service import ServiceConversations
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    service = ServiceConversations(base=":memory:")
    service.config["llm"] = {"fournisseur": "auto"}
    assert service._llm_par_defaut() is None
