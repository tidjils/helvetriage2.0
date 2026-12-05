"""Connecteur vers un LLM via API (Claude ici ; même principe pour GPT ou un modèle local).

TODO (étape 3 du plan) :
- prompt système : assistant d'accueil, interdiction de diagnostiquer, ton
  rassurant, une seule question à la fois, langue du patient ;
- extraction via function calling : renvoyer un JSON {motif, symptomes, constantes…}
  et ne garder que des valeurs présentes dans la liste des motifs/symptômes connus ;
- faire confirmer les chiffres au patient avant de les utiliser ;
- lire la clé API dans une variable d'environnement (jamais dans le code).
"""

from assistant.llm.base import ClientLLM


class ClientClaude(ClientLLM):
    def __init__(self, modele: str):
        self.modele = modele
        raise NotImplementedError("Étape 3 du plan : connexion au LLM")

    def extraire_informations(self, message, dossier):
        ...

    def formuler_question(self, question, dossier):
        ...
