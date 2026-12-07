"""Interface commune à tous les LLM : on peut changer de fournisseur sans toucher au reste.

Le recueil fonctionne déjà sans LLM (mode guidé, mots-clés). Le LLM apporte :
- la compréhension des réponses libres (fautes, dialecte, tournures) : il repère
  les signes d'alerte dans la LISTE FERMÉE de data/symptomes.yaml ;
- le temps des symptômes : présent (« j'ai »), passé (« j'avais »), nié (« pas de ») ;
- la compréhension de la réponse à « est-ce en ce moment ? ».

Garde-fous (voir core/conversation.py) :
- il ne décide JAMAIS du niveau d'urgence : c'est le rôle du moteur de règles ;
- il AJOUTE des signes, il n'en retire jamais (les mots-clés restent actifs) ;
- « passé » ne fait pas baisser le niveau à lui seul : la question
  « est-ce en ce moment ? » reste posée, le LLM aide seulement à comprendre la réponse ;
- en cas de panne (réseau, crédits épuisés…), on continue sans lui.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from assistant.core.dossier import DossierPatient

STATUTS = ("present", "passe", "nie")


@dataclass
class Analyse:
    """Ce que le LLM a compris d'un message du patient."""
    symptomes: dict[str, str] = field(default_factory=dict)   # identifiant -> present | passe | nie

    def trouves(self) -> set[str]:
        """Signes mentionnés comme présents ou passés (les signes niés sont ignorés)."""
        return {s for s, statut in self.symptomes.items() if statut in ("present", "passe")}


class ClientLLM(ABC):
    @abstractmethod
    def extraire_informations(self, message: str, dossier: DossierPatient) -> None:
        """Complète le dossier à partir du message du patient (hors symptômes)."""

    @abstractmethod
    def formuler_question(self, question: str, dossier: DossierPatient) -> str:
        """Reformule la question du script de façon naturelle (sans en changer le sens)."""

    def analyser(self, message: str, symptomes_connus: dict[str, str], langue: str) -> Analyse:
        """Signes d'alerte de la liste fermée, avec leur temps. Par défaut : rien."""
        return Analyse()

    def symptome_actuel(self, reponse: str, symptomes: list[str], langue: str) -> str | None:
        """Réponse à « est-ce en ce moment ? » : "present", "passe" ou None (pas clair)."""
        return None


class LLMFactice(ClientLLM):
    """Aucun LLM : les questions du script sont posées telles quelles."""

    def extraire_informations(self, message, dossier):
        pass

    def formuler_question(self, question, dossier):
        return question
