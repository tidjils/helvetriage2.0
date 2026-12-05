"""Carte d'assurance maladie : 20 chiffres, commence toujours par 807560.

Pas de vérification en ligne : on enregistre le numéro tel quel (chiffres seuls).
"""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

PREFIXE_CARTE = "807560"
LONGUEUR_CARTE = 20


@dataclass
class ResultatCarte:
    numero: str                    # chiffres seuls
    format_valide: bool
    erreur: str | None = None      # "longueur" | "prefixe" | None


def verifier_format(texte: str) -> ResultatCarte:
    chiffres = re.sub(r"\D", "", texte)
    if len(chiffres) != LONGUEUR_CARTE:
        return ResultatCarte(chiffres, False, "longueur")
    if not chiffres.startswith(PREFIXE_CARTE):
        return ResultatCarte(chiffres, False, "prefixe")
    return ResultatCarte(chiffres, True)


class VerificateurCarte(ABC):
    @abstractmethod
    def verifier(self, texte: str) -> ResultatCarte:
        ...


class VerificateurFormat(VerificateurCarte):
    def verifier(self, texte):
        return verifier_format(texte)
