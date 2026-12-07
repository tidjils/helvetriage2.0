"""Moteur de triage : des règles fixes, pas le LLM, décident du niveau d'urgence.

Principe :
- toutes les règles sont évaluées, le niveau le plus grave l'emporte ;
- une urgence immédiate (respiration / conscience) donne toujours « rouge » ;
- si aucune règle ne s'applique : « non_classe ». La conversation ne passe en
  « bleu » (pas d'urgence, prochain créneau) qu'à la fin d'un recueil complet.
"""

import operator
from dataclasses import dataclass
from pathlib import Path

import yaml

from assistant.core.dossier import DossierPatient

OPERATEURS = {
    "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge,
    "==": operator.eq,
}

REGLE_URGENCE_IMMEDIATE = {
    "id": "urgence_immediate",
    "description": {"fr": "Respiration anormale ou perte de conscience",
                    "de": "Atmung nicht normal oder bewusstlos",
                    "en": "Abnormal breathing or unconscious"},
    "source": {"fr": "question de sécurité initiale", "de": "Sicherheitsfrage zu Beginn",
               "en": "initial safety question"},
}


REGLE_AUCUN_SIGNE = {
    "id": "aucun_signe_alerte",
    "description": {"fr": "Recueil complet, aucun signe d'alerte repéré",
                    "de": "Befragung vollständig, keine Warnzeichen erkannt",
                    "en": "Full intake completed, no warning signs found"},
    "source": {"fr": "fin du questionnaire", "de": "Ende der Befragung", "en": "end of questionnaire"},
}

# Niveaux avec rappel prioritaire par un médecin (délai : rappel_minutes)
PRIORITAIRES = ("orange", "jaune")


@dataclass
class ResultatTriage:
    niveau: str
    regles_declenchees: list[dict]   # pour expliquer la décision au médecin

    @property
    def numeros_supplementaires(self) -> list[str]:
        """Numéros à donner en plus (143, 145…), selon les règles déclenchées."""
        numeros = []
        for regle in self.regles_declenchees:
            for numero in regle.get("numeros", []):
                if numero not in numeros:
                    numeros.append(numero)
        return numeros


class MoteurTriage:
    def __init__(self, chemin_regles: str | Path):
        with open(chemin_regles, encoding="utf-8") as f:
            config = yaml.safe_load(f)
        self.niveaux = config["niveaux"]
        self.regles = config.get("regles", [])

    @staticmethod
    def _valeur(dossier: DossierPatient, nom: str):
        """Une constante (pas, fc…) ou un champ du dossier (age, intensite)."""
        if nom in dossier.constantes:
            return dossier.constantes[nom]
        valeur = getattr(dossier, nom, None)
        return valeur if isinstance(valeur, (int, float)) and not isinstance(valeur, bool) else None

    @classmethod
    def _regle_vraie(cls, regle: dict, dossier: DossierPatient) -> bool:
        cond = regle.get("si", {})

        if "motif" in cond and dossier.motif != cond["motif"]:
            return False

        if not set(cond.get("symptomes", [])) <= dossier.symptomes:
            return False

        un_des = cond.get("un_des_symptomes")
        if un_des and not set(un_des) & dossier.symptomes:
            return False

        for c in cond.get("valeurs", []) + cond.get("constantes", []):
            valeur = cls._valeur(dossier, c["nom"])
            if valeur is None:            # valeur inconnue : la règle ne s'applique pas
                return False
            if not OPERATEURS[c["operateur"]](valeur, c["valeur"]):
                return False

        return bool(cond)                 # une règle sans condition ne s'applique jamais

    def evaluer(self, dossier: DossierPatient) -> ResultatTriage:
        if dossier.urgence_immediate:
            return ResultatTriage("rouge", [REGLE_URGENCE_IMMEDIATE])

        declenchees = [r for r in self.regles if self._regle_vraie(r, dossier)]
        if not declenchees:
            return ResultatTriage("non_classe", [])

        niveau = max((r["niveau"] for r in declenchees),
                     key=lambda n: self.niveaux[n]["ordre"])
        return ResultatTriage(niveau, declenchees)

    def ordre(self, niveau: str) -> int:
        return self.niveaux[niveau]["ordre"]

    def delai_rappel(self, niveau: str) -> int | None:
        """Délai maximal de rappel en minutes (orange : 15, jaune : 30), sinon None."""
        return self.niveaux.get(niveau, {}).get("rappel_minutes")
