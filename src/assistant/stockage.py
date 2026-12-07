"""Base de données SQLite : patients, conversations, notes, utilisateurs.

SQLite = une base de données dans un seul fichier (data/patients.db), incluse
dans Python : rien à installer. Pour la production, le même SQL fonctionne
presque tel quel avec PostgreSQL (hébergé en Suisse, chiffré, sauvegardé).

Règles de sécurité suivies partout dans ce fichier :
- les valeurs sont TOUJOURS passées avec des « ? » (jamais collées dans le SQL)
  -> protège contre l'injection SQL ;
- chaque modification est validée par commit() (bloc « with self._ecriture() ») ;
- un verrou évite que deux requêtes écrivent en même temps.

⚠️ Ce fichier contient des données de santé : ne jamais le mettre sur GitHub
(il est dans .gitignore) ni l'envoyer par e-mail.
"""

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cle             TEXT UNIQUE NOT NULL,      -- nom|prénom|date de naissance (pour retrouver un patient)
    nom             TEXT,
    prenom          TEXT,
    date_naissance  TEXT,
    email           TEXT,
    adresse         TEXT,
    carte_assurance TEXT,
    cree_le         TEXT NOT NULL,
    maj_le          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id              TEXT PRIMARY KEY,
    patient_id      INTEGER REFERENCES patients(id),
    langue          TEXT NOT NULL,
    niveau          TEXT NOT NULL,
    terminee        INTEGER NOT NULL DEFAULT 0,
    eligibilite     TEXT,                      -- resident | touriste | non_eligible | etranger
    statut          TEXT NOT NULL DEFAULT 'nouveau',   -- nouveau | a_rappeler | en_cours | traite
    rendez_vous     TEXT,                      -- date ISO du rappel choisi
    messages_patient INTEGER NOT NULL DEFAULT 0,
    dossier_json    TEXT NOT NULL,             -- tout le dossier (réponses, transcription)
    cree_le         TEXT NOT NULL,
    maj_le          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conv_patient ON conversations(patient_id);
CREATE INDEX IF NOT EXISTS idx_conv_rdv ON conversations(rendez_vous);

CREATE TABLE IF NOT EXISTS notes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id),
    auteur          TEXT NOT NULL,
    texte           TEXT NOT NULL,
    cree_le         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS utilisateurs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    identifiant     TEXT UNIQUE NOT NULL,
    nom             TEXT NOT NULL,
    role            TEXT NOT NULL,             -- operateur | medecin | admin
    mot_de_passe    TEXT NOT NULL,             -- haché (jamais en clair)
    actif           INTEGER NOT NULL DEFAULT 1,
    cree_le         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jetons (
    jeton           TEXT PRIMARY KEY,          -- « badge » donné après connexion
    utilisateur_id  INTEGER NOT NULL REFERENCES utilisateurs(id),
    expire_le       TEXT NOT NULL
);
"""

STATUTS = ("nouveau", "a_rappeler", "en_cours", "traite")


def maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cle_patient(nom: str, prenom: str, date_naissance: str) -> str:
    """Même nom + prénom + date de naissance = même patient (majuscules et espaces ignorés)."""
    return "|".join(" ".join(x.lower().split()) for x in (nom, prenom, date_naissance))


class Stockage:
    def __init__(self, chemin: str | Path):
        """chemin = fichier .db, ou ":memory:" (base temporaire, pour les tests)."""
        if str(chemin) != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False : le serveur web répond depuis plusieurs fils ;
        # le verrou ci-dessous garantit qu'un seul accède à la base à la fois.
        self._connexion = sqlite3.connect(str(chemin), check_same_thread=False)
        self._connexion.row_factory = sqlite3.Row          # lignes lisibles par nom de colonne
        self._verrou = threading.RLock()
        with self._ecriture() as c:
            c.execute("PRAGMA foreign_keys = ON")
            c.executescript(SCHEMA)
            # Ancien niveau « vert » (avant les niveaux jaune / bleu) -> « bleu »
            c.execute("UPDATE conversations SET niveau = 'bleu' WHERE niveau = 'vert'")

    @contextmanager
    def _ecriture(self):
        with self._verrou:
            try:
                yield self._connexion
                self._connexion.commit()          # « Enregistrer »
            except Exception:
                self._connexion.rollback()        # en cas d'erreur, rien n'est à moitié écrit
                raise

    def _lire(self, sql: str, parametres: tuple = ()) -> list[dict]:
        with self._verrou:
            return [dict(ligne) for ligne in self._connexion.execute(sql, parametres)]

    # -- Patients -------------------------------------------------------------------
    def enregistrer_patient(self, dossier: dict) -> int | None:
        """Retrouve le patient (nom + prénom + date de naissance) ou le crée. None si identité incomplète."""
        if not (dossier.get("nom") and dossier.get("prenom") and dossier.get("date_naissance")):
            return None
        cle = cle_patient(dossier["nom"], dossier["prenom"], dossier["date_naissance"])
        valeurs = (dossier.get("email"), dossier.get("localisation_texte"), dossier.get("carte_assurance"))
        with self._ecriture() as c:
            ligne = c.execute("SELECT id FROM patients WHERE cle = ?", (cle,)).fetchone()
            if ligne:
                # on complète sans effacer : une info absente aujourd'hui garde l'ancienne valeur
                c.execute("""UPDATE patients SET email = COALESCE(?, email),
                             adresse = COALESCE(?, adresse), carte_assurance = COALESCE(?, carte_assurance),
                             maj_le = ? WHERE id = ?""", (*valeurs, maintenant(), ligne["id"]))
                return ligne["id"]
            curseur = c.execute(
                """INSERT INTO patients (cle, nom, prenom, date_naissance, email, adresse,
                   carte_assurance, cree_le, maj_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (cle, dossier["nom"], dossier["prenom"], dossier["date_naissance"], *valeurs,
                 maintenant(), maintenant()))
            return curseur.lastrowid

    def patient(self, patient_id: int) -> dict | None:
        lignes = self._lire("SELECT * FROM patients WHERE id = ?", (patient_id,))
        return lignes[0] if lignes else None

    # -- Conversations ----------------------------------------------------------------
    def enregistrer_conversation(self, id_conv: str, langue: str, niveau: str, terminee: bool,
                                 dossier: dict, cree_le: str) -> None:
        """Ajoute la conversation ou la met à jour (appelé après chaque message)."""
        patient_id = self.enregistrer_patient(dossier)
        messages = sum(1 for ligne in dossier.get("transcription", []) if ligne["role"] == "patient")
        with self._ecriture() as c:
            c.execute(
                """INSERT INTO conversations (id, patient_id, langue, niveau, terminee, eligibilite,
                       rendez_vous, messages_patient, dossier_json, cree_le, maj_le)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       patient_id = excluded.patient_id, niveau = excluded.niveau,
                       terminee = excluded.terminee, eligibilite = excluded.eligibilite,
                       rendez_vous = excluded.rendez_vous, messages_patient = excluded.messages_patient,
                       dossier_json = excluded.dossier_json, maj_le = excluded.maj_le""",
                (id_conv, patient_id, langue, niveau, int(terminee), dossier.get("eligibilite"),
                 dossier.get("rendez_vous"), messages, json.dumps(dossier, ensure_ascii=False),
                 cree_le, maintenant()))
            # un rappel réservé passe automatiquement en « à rappeler »
            if dossier.get("rendez_vous"):
                c.execute("UPDATE conversations SET statut = 'a_rappeler' WHERE id = ? AND statut = 'nouveau'",
                          (id_conv,))

    def conversation(self, id_conv: str) -> dict | None:
        lignes = self._lire("SELECT * FROM conversations WHERE id = ?", (id_conv,))
        return lignes[0] if lignes else None

    def conversations_pour_medecin(self) -> list[dict]:
        """Les cas à montrer : au moins une réponse du patient, et personne refusée exclue."""
        return self._lire(
            """SELECT * FROM conversations WHERE messages_patient > 0
               AND COALESCE(eligibilite, '') NOT IN ('non_eligible', 'etranger')
               ORDER BY maj_le DESC""")

    def toutes_les_conversations(self) -> list[dict]:
        return self._lire("SELECT * FROM conversations WHERE messages_patient > 0 ORDER BY cree_le")

    def historique_patient(self, patient_id: int) -> list[dict]:
        return self._lire("SELECT * FROM conversations WHERE patient_id = ? ORDER BY cree_le DESC",
                          (patient_id,))

    def rendez_vous_reserves(self) -> list[str]:
        return [l["rendez_vous"] for l in
                self._lire("SELECT rendez_vous FROM conversations WHERE rendez_vous IS NOT NULL")]

    def changer_statut(self, id_conv: str, statut: str) -> None:
        if statut not in STATUTS:
            raise ValueError(f"statut inconnu : {statut}")
        with self._ecriture() as c:
            c.execute("UPDATE conversations SET statut = ? WHERE id = ?", (statut, id_conv))

    # -- Notes du personnel ----------------------------------------------------------
    def ajouter_note(self, id_conv: str, auteur: str, texte: str) -> None:
        with self._ecriture() as c:
            c.execute("INSERT INTO notes (conversation_id, auteur, texte, cree_le) VALUES (?, ?, ?, ?)",
                      (id_conv, auteur, texte, maintenant()))

    def notes(self, id_conv: str) -> list[dict]:
        return self._lire("SELECT auteur, texte, cree_le FROM notes WHERE conversation_id = ? ORDER BY id",
                          (id_conv,))

    # -- Utilisateurs et jetons (utilisés par auth.py) --------------------------------
    def executer(self, sql: str, parametres: tuple = ()) -> int:
        with self._ecriture() as c:
            return c.execute(sql, parametres).lastrowid

    def lire(self, sql: str, parametres: tuple = ()) -> list[dict]:
        return self._lire(sql, parametres)
