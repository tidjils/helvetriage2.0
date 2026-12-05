"""Interface commune à tous les LLM : on peut changer de fournisseur sans toucher au reste.

Le recueil fonctionne déjà sans LLM (mode guidé). Le LLM apporte :
- l'extraction d'informations dans les réponses libres (motif normalisé,
  symptômes, constantes données spontanément…) ;
- des questions reformulées naturellement, avec empathie.
Il ne décide JAMAIS du niveau d'urgence : c'est le rôle du moteur de règles.
"""

from abc import ABC, abstractmethod

from assistant.core.dossier import DossierPatient


class ClientLLM(ABC):
    @abstractmethod
    def extraire_informations(self, message: str, dossier: DossierPatient) -> None:
        """Complète le dossier à partir du message du patient (motif, symptômes…)."""

    @abstractmethod
    def formuler_question(self, question: str, dossier: DossierPatient) -> str:
        """Reformule la question du script de façon naturelle (sans en changer le sens)."""


class LLMFactice(ClientLLM):
    """Aucun LLM : les questions du script sont posées telles quelles."""

    def extraire_informations(self, message, dossier):
        pass

    def formuler_question(self, question, dossier):
        return question
