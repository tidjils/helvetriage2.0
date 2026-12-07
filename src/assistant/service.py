"""Service : la logique de l'API, indépendante de FastAPI (testable seule).

- Côté patient : chaque conversation vit en mémoire pendant l'échange ET est
  enregistrée dans la base (data/patients.db) après chaque message.
- Côté personnel : la liste des cas, les fiches, l'agenda, les statistiques et
  l'export sont lus depuis la base -> rien n'est perdu au redémarrage.

Données de santé = données sensibles (LPD) : en production, base chiffrée
hébergée en Suisse, sauvegardes, journal des accès.
"""

import csv
import io
import json
import os
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from assistant.auth import Authentification
from assistant.core.agenda import Agenda, libelle_creneau
from assistant.core.conversation import Conversation
from assistant.core.dossier import dossier_depuis_dict, dossier_vers_dict
from assistant.core.fiche_medecin import fiche_donnees, generer_fiche
from assistant.core.langue import RACINE, charger_contenus, charger_yaml
from assistant.core.localisation import Localisateur
from assistant.core.orientation import SourceAnnuaire, SourceEtablissements, charger_numeros
from assistant.core.symptomes import DetecteurSymptomes
from assistant.core.triage import MoteurTriage
from assistant.llm.base import ClientLLM
from assistant.stockage import STATUTS, Stockage

LANGUES = ("de", "fr", "en")   # un dossier data/<langue>/ par langue


@dataclass
class Session:
    id: str
    conversation: Conversation
    creee_le: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    maj_le: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ConversationIntrouvable(KeyError):
    pass


class ServiceConversations:
    def __init__(self, racine: Path = RACINE, llm: ClientLLM | None = None,
                 source: SourceEtablissements | None = None, base: str | Path | None = None):
        self.racine = racine
        self.config = charger_yaml(racine / "config" / "settings.yaml")
        self.langue = self.config["langue"]
        self._cache_textes: dict[str, dict] = {}
        self.moteur = MoteurTriage(racine / self.config["fichiers"]["regles"])
        self.chemin_numeros = racine / self.config["fichiers"]["numeros"]
        self.detecteur = DetecteurSymptomes(racine / self.config["fichiers"]["symptomes"])
        self.localisateur = Localisateur(racine / self.config["fichiers"]["localites"],
                                         racine / self.config["fichiers"]["localites_repli"])
        self.agenda = Agenda(self.config["agenda"]) if self.config.get("agenda") else None
        self.llm = llm if llm is not None else self._llm_par_defaut()
        self.source = source if source is not None else self._source_par_defaut()
        self.sessions: dict[str, Session] = {}

        # Base de données : ASSISTANT_BASE (ex. ":memory:" pour les tests) ou settings.yaml
        base = base or os.environ.get("ASSISTANT_BASE") or (
            racine / self.config.get("stockage", {}).get("fichier", "data/patients.db"))
        self.base = Stockage(base)
        self.auth = Authentification(self.base)
        if self.agenda:     # les créneaux déjà réservés restent pris après un redémarrage
            for rdv in self.base.rendez_vous_reserves():
                self.agenda.reserves.add(datetime.fromisoformat(rdv))

    def _llm_par_defaut(self) -> ClientLLM | None:
        """config/settings.yaml -> llm.fournisseur : auto | claude | factice.

        auto (par défaut) : Claude si la clé LLM_API_KEY est définie, sinon mots-clés seuls.
        Sans clé, jamais d'erreur : l'assistant fonctionne avec les mots-clés."""
        config = self.config.get("llm", {})
        fournisseur = config.get("fournisseur", "auto")
        if fournisseur not in ("auto", "claude"):
            print("ℹ️  LLM désactivé (llm.fournisseur: factice) : mots-clés seuls.")
            return None
        if not os.environ.get("LLM_API_KEY"):
            print("ℹ️  Pas de clé LLM_API_KEY : mots-clés seuls. "
                  "Pour activer Claude, définir la clé puis relancer le serveur.")
            return None
        from assistant.llm.claude import ClientClaude
        modele = config.get("modele") or "claude-haiku-5-5"
        print(f"🤖 LLM actif : {modele} (mots-clés + compréhension des messages mal écrits)")
        return ClientClaude(modele)

    def _source_par_defaut(self) -> SourceEtablissements | None:
        annuaire = self.racine / self.config["orientation"]["annuaire"]
        if annuaire.exists():
            return SourceAnnuaire(annuaire)
        return None

    # -- Patient ---------------------------------------------------------------
    def creer(self, langue: str | None = None) -> dict:
        langue = langue or self.langue
        if langue not in LANGUES:
            raise ValueError(f"langue non prise en charge : {langue}")
        script, textes = charger_contenus(langue, self.racine)
        conversation = Conversation(
            self.moteur, script, textes, charger_numeros(self.chemin_numeros), langue,
            self.llm, self.source, self.detecteur, self.localisateur,
            numeros_du_canton=lambda canton: charger_numeros(self.chemin_numeros, canton),
            config_orientation=self.config["orientation"],
            agenda=self.agenda, nombre_creneaux=self.config.get("agenda", {}).get("propositions", 3),
            cantons_touristes=self.config.get("eligibilite", {}).get("cantons_touristes", ["VS"]))
        session = Session(uuid.uuid4().hex[:12], conversation)
        self.sessions[session.id] = session
        message = conversation.demarrer()
        self._sauvegarder(session)
        return {"id": session.id, "message": message,
                "urgence": conversation.numeros["urgence_medicale"]["numero"]}

    def envoyer(self, id_session: str, texte: str) -> dict:
        session = self._session(id_session)
        tour = session.conversation.repondre(texte)
        session.maj_le = datetime.now(timezone.utc)
        self._sauvegarder(session)          # après CHAQUE message : rien n'est perdu en cas de panne
        return {"message": tour.message, "terminee": tour.terminee,
                "niveau": tour.niveau, "orientation": tour.orientation, "options": tour.options,
                "choix": tour.choix}

    def _sauvegarder(self, session: Session) -> None:
        c = session.conversation
        self.base.enregistrer_conversation(session.id, c.langue, c.triage.niveau, c.terminee,
                                           dossier_vers_dict(c.dossier),
                                           session.creee_le.isoformat(timespec="seconds"))

    def _session(self, id_session: str) -> Session:
        try:
            return self.sessions[id_session]
        except KeyError:
            raise ConversationIntrouvable(id_session) from None

    # -- Personnel : outils ------------------------------------------------------
    def _textes(self, langue: str | None) -> dict | None:
        """Textes d'une langue (vue du personnel) ; None = langue du patient."""
        if not langue:
            return None
        if langue not in LANGUES:
            raise ValueError(f"langue non prise en charge : {langue}")
        if langue not in self._cache_textes:
            self._cache_textes[langue] = charger_contenus(langue, self.racine)[1]
        return self._cache_textes[langue]

    def _textes_ligne(self, ligne: dict, langue: str | None) -> dict:
        return self._textes(langue) or self._textes(ligne["langue"])

    def _resume(self, ligne: dict, textes: dict) -> dict:
        d = json.loads(ligne["dossier_json"])
        rdv = datetime.fromisoformat(ligne["rendez_vous"]) if ligne["rendez_vous"] else None
        return {
            "id": ligne["id"],
            "patient_id": ligne["patient_id"],
            "langue": ligne["langue"],
            "niveau": ligne["niveau"],
            "niveau_libelle": textes["niveaux"][ligne["niveau"]]["libelle"],
            "terminee": bool(ligne["terminee"]),
            "statut": ligne["statut"],
            "eligibilite": ligne["eligibilite"],
            "motif": d.get("motif_texte"),
            "age": d.get("age"),
            "nom": " ".join(filter(None, [d.get("nom"), d.get("prenom")])) or None,
            "sexe": d.get("sexe"),
            "rendez_vous": libelle_creneau(rdv, textes) if rdv else None,
            "rendez_vous_iso": ligne["rendez_vous"],
            "creee_le": ligne["cree_le"],
            "maj_le": ligne["maj_le"],
        }

    # -- Personnel : cas et fiches ------------------------------------------------
    def liste_fiches(self, langue: str | None = None) -> list[dict]:
        """Les cas : non traités d'abord, puis les plus urgents, puis les plus récents."""
        self._textes(langue)                         # vérifie la langue demandée
        resume = [self._resume(l, self._textes_ligne(l, langue))
                  for l in self.base.conversations_pour_medecin()]
        resume.sort(key=lambda r: (r["statut"] != "traite", self.moteur.ordre(r["niveau"]), r["maj_le"]),
                    reverse=True)
        return resume

    def fiche(self, id_session: str, langue: str | None = None) -> dict:
        ligne = self.base.conversation(id_session)
        if ligne is None:
            raise ConversationIntrouvable(id_session)
        textes = self._textes_ligne(ligne, langue)
        langue_fiche = langue or ligne["langue"]
        dossier = dossier_depuis_dict(json.loads(ligne["dossier_json"]))
        triage = self.moteur.evaluer(dossier)
        libelles = self.detecteur.libelles
        historique = []
        if ligne["patient_id"]:
            historique = [self._resume(l, textes) for l in self.base.historique_patient(ligne["patient_id"])
                          if l["id"] != id_session and l["messages_patient"] > 0]
        return {"id": ligne["id"], "langue": ligne["langue"], "terminee": bool(ligne["terminee"]),
                "creee_le": ligne["cree_le"], "statut": ligne["statut"],
                "patient_id": ligne["patient_id"],
                **fiche_donnees(dossier, triage, textes, langue_fiche, libelles),
                "notes": self.base.notes(id_session),
                "historique": historique,
                "texte": generer_fiche(dossier, triage, textes, langue_fiche, libelles)}

    def changer_statut(self, id_session: str, statut: str) -> None:
        if self.base.conversation(id_session) is None:
            raise ConversationIntrouvable(id_session)
        self.base.changer_statut(id_session, statut)

    def ajouter_note(self, id_session: str, auteur: str, texte: str) -> list[dict]:
        if self.base.conversation(id_session) is None:
            raise ConversationIntrouvable(id_session)
        texte = texte.strip()
        if not texte:
            raise ValueError("note vide")
        self.base.ajouter_note(id_session, auteur, texte[:4000])
        return self.base.notes(id_session)

    # -- Personnel : agenda d'équipe ------------------------------------------------
    def agenda_equipe(self, langue: str | None = None, jours: int = 7) -> list[dict]:
        """Les rappels prévus, du plus proche au plus lointain (et ceux d'aujourd'hui déjà passés)."""
        self._textes(langue)
        fuseau = self.agenda.fuseau if self.agenda else timezone.utc
        debut = datetime.now(fuseau).replace(hour=0, minute=0, second=0, microsecond=0)
        fin = debut + timedelta(days=jours)
        rappels = []
        for l in self.base.conversations_pour_medecin():
            if not l["rendez_vous"]:
                continue
            rdv = datetime.fromisoformat(l["rendez_vous"]).astimezone(fuseau)
            if debut <= rdv < fin:
                rappels.append({**self._resume(l, self._textes_ligne(l, langue)),
                                "jour": rdv.date().isoformat(), "heure": rdv.strftime("%H:%M")})
        rappels.sort(key=lambda r: r["rendez_vous_iso"])
        return rappels

    # -- Personnel : statistiques -------------------------------------------------
    def statistiques(self, jours: int = 14) -> dict:
        toutes = self.base.toutes_les_conversations()
        aujourd_hui = datetime.now(timezone.utc).date()
        par_jour = Counter(l["cree_le"][:10] for l in toutes)
        return {
            "total": len(toutes),
            "terminees": sum(1 for l in toutes if l["terminee"]),
            "par_niveau": dict(Counter(l["niveau"] for l in toutes)),
            "par_langue": dict(Counter(l["langue"] for l in toutes)),
            "par_acces": dict(Counter(l["eligibilite"] or "inconnu" for l in toutes)),
            "par_statut": dict(Counter(l["statut"] for l in toutes
                                       if l["eligibilite"] not in ("non_eligible", "etranger"))),
            "patients": len({l["patient_id"] for l in toutes if l["patient_id"]}),
            "par_jour": [{"jour": (aujourd_hui - timedelta(days=i)).isoformat(),
                          "nombre": par_jour.get((aujourd_hui - timedelta(days=i)).isoformat(), 0)}
                         for i in range(jours - 1, -1, -1)],
        }

    # -- Personnel : export CSV (pour un autre logiciel, ex. import dans un dossier) --
    def export_csv(self, langue: str | None = None) -> str:
        sortie = io.StringIO()
        ecrivain = csv.writer(sortie, delimiter=";")          # « ; » : s'ouvre bien dans Excel suisse
        ecrivain.writerow(["id", "cree_le", "langue", "niveau", "statut", "acces", "nom", "prenom",
                           "date_naissance", "email", "telephone", "adresse", "canton", "carte_assurance",
                           "motif", "rendez_vous"])
        for l in self.base.conversations_pour_medecin():
            d = json.loads(l["dossier_json"])
            textes = self._textes_ligne(l, langue)
            rdv = datetime.fromisoformat(l["rendez_vous"]) if l["rendez_vous"] else None
            ecrivain.writerow([l["id"], l["cree_le"], l["langue"], textes["niveaux"][l["niveau"]]["libelle"],
                               l["statut"], l["eligibilite"] or "", d.get("nom") or "",
                               d.get("prenom") or "", d.get("date_naissance") or "", d.get("email") or "", d.get("telephone") or "",
                               d.get("localisation_texte") or "", d.get("canton") or "",
                               d.get("carte_assurance") or "", d.get("motif_texte") or "",
                               libelle_creneau(rdv, textes) if rdv else ""])
        return "﻿" + sortie.getvalue()      # BOM : Excel reconnaît les accents (UTF-8)


__all__ = ["ServiceConversations", "ConversationIntrouvable", "LANGUES", "STATUTS"]
