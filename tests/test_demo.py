"""Les scripts de démonstration : cas générés en YAML, puis joués dans l'assistant."""

import importlib.util
import random
import sys
from pathlib import Path

import yaml

from assistant.service import ServiceConversations

SCRIPTS = Path(__file__).parents[1] / "scripts"


def charger(nom):
    spec = importlib.util.spec_from_file_location(nom, SCRIPTS / f"{nom}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cas_generes_puis_joues_jusqu_au_bout(tmp_path):
    generateur, joueur = charger("generer_cas_demo"), charger("remplir_demo")
    random.seed(3)
    cas = generateur.generer(30)
    fichier = tmp_path / "cas.yaml"
    fichier.write_text(yaml.safe_dump({"cas": cas}, allow_unicode=True), encoding="utf-8")

    service = ServiceConversations()
    for un_cas in yaml.safe_load(fichier.read_text(encoding="utf-8"))["cas"]:
        ident = joueur.jouer(service, un_cas)
        assert service.sessions[ident].conversation.terminee, un_cas["scenario"]
    stats = service.statistiques()
    assert stats["total"] == 30 and stats["patients"] > 0


def test_touristes_valais_acceptes_et_etrangers_au_112():
    generateur, joueur = charger("generer_cas_demo"), charger("remplir_demo")
    service = ServiceConversations()
    par_nom = {s["nom"]: s for s in generateur.SCENARIOS}
    for nom, attendu in [("touriste_valais", "touriste"), ("etranger", "etranger"),
                         ("touriste_zurich", "non_eligible")]:
        un_cas = {"langue": "de", "reponses": generateur.reponses_du_cas(par_nom[nom], "de"),
                  "carte": "nicht dabei"}
        ident = joueur.jouer(service, un_cas)
        assert service.sessions[ident].conversation.dossier.eligibilite == attendu, nom
