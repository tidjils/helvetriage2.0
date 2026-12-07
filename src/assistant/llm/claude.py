"""Connecteur Claude (API Anthropic), sans dépendance : bibliothèque standard uniquement.

Données envoyées : UNIQUEMENT le texte du message en cours et la liste des signes
d'alerte connus. Jamais le nom, la date de naissance, l'adresse ni le reste du dossier.
⚠️ Démonstrateur : avec de vrais patients, il faut un contrat de traitement des
données (LPD) avant d'envoyer quoi que ce soit à une API externe.

Configuration (config/settings.yaml) :
    llm:
      fournisseur: claude
      modele: claude-haiku-5-5
Clé : variable d'environnement LLM_API_KEY (jamais dans le code ni sur GitHub).
"""

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable

from assistant.llm.base import STATUTS, Analyse, ClientLLM

URL = "https://api.anthropic.com/v1/messages"
VERSION_API = "2023-06-01"
DELAI_SECONDES = 8          # au-delà, on continue sans le LLM : le patient n'attend pas

CONSIGNES = """Tu es un module d'analyse pour un assistant d'accueil en télémédecine suisse.
Tu ne poses AUCUN diagnostic et tu ne donnes AUCUN conseil : tu analyses seulement le texte.

Le patient écrit en allemand (souvent suisse-allemand), français ou anglais, parfois avec
des fautes. Repère les signes d'alerte de la liste ci-dessous, et seulement ceux-là.
Pour chacun, indique son temps :
- "present" : le patient l'a maintenant (« j'ai », « ich habe », « mir isch schwindlig ») ;
- "passe"   : SEULEMENT si le patient dit clairement que c'est terminé maintenant
              (« j'avais mal mais c'est passé », « jetzt nicht mehr ») ;
- "nie"     : le patient dit qu'il ne l'a pas (« pas de fièvre », « keine Atemnot »).
Attention : les patients racontent souvent le DÉBUT au passé (« j'ai eu mal hier »,
« gestern hatte ich Schmerzen ») alors que ça continue. Un verbe au passé ou un mot comme
« hier » ne suffit pas : sans phrase claire disant que c'est fini, choisis "present".
En cas de doute entre present et passe, choisis "present".
Le texte peut parler d'un proche (enfant, parent) : analyse les signes de cette personne.

Liste des signes (identifiant : description) :
{liste}

Réponds UNIQUEMENT par un objet JSON, sans texte autour, par exemple :
{{"symptomes": {{"douleur_thoracique": "present", "fievre": "nie"}}}}
Si aucun signe de la liste n'est mentionné : {{"symptomes": {{}}}}"""

CONSIGNES_ACTUEL = """Tu es un module d'analyse pour un assistant d'accueil en télémédecine.
On a demandé au patient si ces signes sont présents EN CE MOMENT : {signes}.
Classe sa réponse :
- "present" : oui, c'est maintenant, ou ça continue, ou ça revient ;
- "passe"   : non, c'est terminé, il n'a plus ces signes maintenant (il le dit clairement) ;
- "inconnu" : la réponse n'est pas claire.
Attention : raconter le début au passé (« ça a commencé hier », « gestern hatte ich ») ne veut
pas dire que c'est fini. « J'ai plus mal » est ambigu (davantage ? ou plus du tout ?) : "inconnu".
En cas de doute, réponds "inconnu".
Réponds UNIQUEMENT par un objet JSON : {{"reponse": "present"}}"""


class ClientClaude(ClientLLM):
    def __init__(self, modele: str, cle: str | None = None,
                 envoyer: Callable[[dict], dict] | None = None):
        """envoyer : fonction d'envoi remplaçable (tests sans réseau)."""
        self.modele = modele
        self.cle = cle or os.environ.get("LLM_API_KEY")
        if not self.cle and envoyer is None:
            raise ValueError("Clé API manquante : définir la variable d'environnement LLM_API_KEY")
        self._envoyer = envoyer or self._envoyer_http
        self.derniere_erreur: str | None = None     # pour le diagnostic (journal du serveur)

    # -- Interface ClientLLM ------------------------------------------------------------
    def extraire_informations(self, message, dossier):
        pass                                        # les symptômes passent par analyser()

    def formuler_question(self, question, dossier):
        return question                             # questions validées : posées telles quelles

    def analyser(self, message: str, symptomes_connus: dict[str, str], langue: str) -> Analyse:
        liste = "\n".join(f"- {ident} : {libelle}" for ident, libelle in sorted(symptomes_connus.items()))
        donnees = self._demander(CONSIGNES.format(liste=liste), message, max_tokens=2000)
        if not isinstance(donnees, dict) or not isinstance(donnees.get("symptomes"), dict):
            return Analyse()
        # Seuls les identifiants connus et les statuts prévus sont gardés : le LLM ne peut rien inventer
        return Analyse({s: t for s, t in donnees["symptomes"].items()
                        if s in symptomes_connus and t in STATUTS})

    def symptome_actuel(self, reponse: str, symptomes: list[str], langue: str) -> str | None:
        donnees = self._demander(CONSIGNES_ACTUEL.format(signes=", ".join(symptomes)), reponse,
                                 max_tokens=1000)
        valeur = donnees.get("reponse") if isinstance(donnees, dict) else None
        return valeur if valeur in ("present", "passe") else None

    # -- Appel à l'API ------------------------------------------------------------------
    def _demander(self, consignes: str, message: str, max_tokens: int) -> dict | None:
        """Renvoie le JSON de la réponse, ou None en cas de problème (on continue sans LLM)."""
        corps = {
            "model": self.modele,
            "max_tokens": max_tokens,
            # pas de « temperature » : Haiku 5.5 réfléchit (mode adaptatif), ce qui l'interdit (erreur 400)
            # consignes identiques d'un appel à l'autre : mises en cache (moins cher, plus rapide)
            "system": [{"type": "text", "text": consignes, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": message}],
        }
        try:
            reponse = self._envoyer(corps)
            texte = "".join(b.get("text", "") for b in reponse.get("content", []) if b.get("type") == "text")
            trouve = re.search(r"\{.*\}", texte, re.S)          # tolère un texte autour du JSON
            self.derniere_erreur = None
            return json.loads(trouve.group(0)) if trouve else None
        except urllib.error.HTTPError as erreur:              # l'API explique la raison dans le corps
            try:
                detail = json.loads(erreur.read().decode("utf-8")).get("error", {}).get("message", "")
            except Exception:
                detail = ""
            self.derniere_erreur = f"HTTP {erreur.code} : {detail or erreur.reason}"
            return None
        except Exception as erreur:                           # réseau, JSON invalide…
            self.derniere_erreur = f"{type(erreur).__name__}: {erreur}"
            return None

    def _envoyer_http(self, corps: dict) -> dict:
        requete = urllib.request.Request(
            URL, data=json.dumps(corps).encode("utf-8"), method="POST",
            headers={"x-api-key": self.cle, "anthropic-version": VERSION_API,
                     "content-type": "application/json"})
        with urllib.request.urlopen(requete, timeout=DELAI_SECONDES) as reponse:
            return json.loads(reponse.read().decode("utf-8"))
