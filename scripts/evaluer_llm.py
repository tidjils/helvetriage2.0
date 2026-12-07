"""Évaluation : mots-clés seuls contre mots-clés + LLM, sur des phrases FICTIVES.

    python scripts/evaluer_llm.py                       # mots-clés seuls
    LLM_API_KEY=... python scripts/evaluer_llm.py       # + Claude (llm.modele de settings.yaml)
    LLM_API_KEY=... python scripts/evaluer_llm.py --modele claude-sonnet-5-5

Mesures (data/evaluation/phrases.yaml) :
- signes manqués : le plus important (une urgence ratée) ;
- faux signes : repérés à tort (négations, faux amis) -> faux rouges ;
- temps compris : le LLM distingue-t-il « j'ai » de « j'avais » ?
Coût : environ 35 appels, une fraction de centime avec un petit modèle.
"""

import argparse
import os
import sys
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from assistant.core.langue import traduire                      # noqa: E402
from assistant.core.symptomes import DetecteurSymptomes          # noqa: E402


def evaluer(phrases, detecteur, llm=None):
    connus = {ident: libelle for ident, libelle in detecteur.libelles.items() if not ident.endswith("_passe")}
    resultats = {"manques": [], "faux": [], "temps_ok": 0, "temps_total": 0}
    for p in phrases:
        trouves = detecteur.detecter(p["texte"])
        temps = {}
        if llm:
            libelles = {i: traduire(l, p["langue"]) for i, l in connus.items()}
            analyse = llm.analyser(p["texte"], libelles, p["langue"])
            trouves |= analyse.trouves()
            temps = analyse.symptomes
        for s in p.get("attendus", []):
            if s not in trouves:
                resultats["manques"].append((p["texte"], s))
            elif llm and p.get("temps"):
                resultats["temps_total"] += 1
                resultats["temps_ok"] += temps.get(s) == p["temps"]
        for s in p.get("absents", []):
            if s in trouves:
                resultats["faux"].append((p["texte"], s))
    return resultats


def afficher(titre, r, nb_attendus):
    print(f"\n=== {titre} ===")
    print(f"Signes manqués : {len(r['manques'])} / {nb_attendus}")
    for texte, s in r["manques"]:
        print(f"   - {s:24} « {texte} »")
    print(f"Faux signes    : {len(r['faux'])}")
    for texte, s in r["faux"]:
        print(f"   - {s:24} « {texte} »")
    if r["temps_total"]:
        print(f"Temps compris (présent / passé) : {r['temps_ok']} / {r['temps_total']}")


def main():
    parametres = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parametres.add_argument("--modele", help="modèle Claude (par défaut : llm.modele de settings.yaml)")
    arguments = parametres.parse_args()

    phrases = yaml.safe_load((RACINE / "data" / "evaluation" / "phrases.yaml").read_text(encoding="utf-8"))["phrases"]
    detecteur = DetecteurSymptomes(RACINE / "data" / "symptomes.yaml")
    nb = sum(len(p.get("attendus", [])) for p in phrases)
    print(f"{len(phrases)} phrases, {nb} signes attendus")

    afficher("Mots-clés seuls", evaluer(phrases, detecteur), nb)

    if not os.environ.get("LLM_API_KEY"):
        print("\n(LLM_API_KEY absente : comparaison avec Claude non faite)")
        return
    from assistant.llm.claude import ClientClaude
    config = yaml.safe_load((RACINE / "config" / "settings.yaml").read_text(encoding="utf-8"))
    modele = arguments.modele or config["llm"].get("modele") or "claude-haiku-5-5"
    llm = ClientClaude(modele)
    afficher(f"Mots-clés + {modele}", evaluer(phrases, detecteur, llm), nb)
    if llm.derniere_erreur:
        print(f"\n⚠️  Dernière erreur de l'API : {llm.derniere_erreur}")


if __name__ == "__main__":
    main()
