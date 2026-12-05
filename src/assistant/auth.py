"""Connexion du personnel : comptes, mots de passe, rôles et « jetons ».

Comment ça marche :
1. l'administrateur crée un compte (identifiant + mot de passe + rôle) ;
2. le mot de passe n'est JAMAIS stocké tel quel : on garde seulement son
   « empreinte » (hachage PBKDF2, salé, 200 000 tours). Même avec le fichier
   de la base, on ne peut pas retrouver le mot de passe ;
3. à la connexion, on recalcule l'empreinte et on compare ;
4. si c'est bon, le serveur donne un JETON (un long code aléatoire), comme un
   badge valable 12 heures. Le site l'envoie avec chaque demande ;
5. après 5 erreurs, le compte est bloqué 5 minutes (contre les essais au hasard).

Rôles :
- operateur : voit les cas, l'agenda, les statistiques ; ajoute des notes, change le statut ;
- medecin   : pareil (on pourra différencier plus tard) ;
- admin     : en plus, gère les comptes.
"""

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

from assistant.stockage import Stockage, maintenant

ROLES = ("operateur", "medecin", "admin")
TOURS = 200_000
DUREE_JETON = timedelta(hours=12)
MAX_ECHECS = 5
BLOCAGE_SECONDES = 300
LONGUEUR_MIN = 8


class ErreurConnexion(Exception):
    pass


def hacher(mot_de_passe: str, sel: bytes | None = None) -> str:
    sel = sel or secrets.token_bytes(16)
    empreinte = hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode(), sel, TOURS)
    return f"pbkdf2_sha256${TOURS}${sel.hex()}${empreinte.hex()}"


def verifier(mot_de_passe: str, stocke: str) -> bool:
    try:
        _, tours, sel, empreinte = stocke.split("$")
        calcul = hashlib.pbkdf2_hmac("sha256", mot_de_passe.encode(), bytes.fromhex(sel), int(tours))
    except ValueError:
        return False
    return hmac.compare_digest(calcul.hex(), empreinte)     # comparaison à temps constant


def _public(u: dict) -> dict:
    """Ce qu'on peut montrer d'un utilisateur (jamais le mot de passe)."""
    return {"id": u["id"], "identifiant": u["identifiant"], "nom": u["nom"], "role": u["role"],
            "actif": bool(u["actif"])}


class Authentification:
    def __init__(self, stockage: Stockage):
        self.base = stockage
        self._echecs: dict[str, tuple[int, float]] = {}     # identifiant -> (nombre, depuis)

    # -- Comptes ------------------------------------------------------------------
    def creer(self, identifiant: str, nom: str, role: str, mot_de_passe: str) -> dict:
        identifiant = identifiant.strip().lower()
        if role not in ROLES:
            raise ValueError(f"rôle inconnu : {role}")
        if not identifiant or len(mot_de_passe) < LONGUEUR_MIN:
            raise ValueError(f"identifiant obligatoire, mot de passe d'au moins {LONGUEUR_MIN} caractères")
        if self.base.lire("SELECT id FROM utilisateurs WHERE identifiant = ?", (identifiant,)):
            raise ValueError("cet identifiant existe déjà")
        nouvel_id = self.base.executer(
            "INSERT INTO utilisateurs (identifiant, nom, role, mot_de_passe, cree_le) VALUES (?, ?, ?, ?, ?)",
            (identifiant, nom.strip() or identifiant, role, hacher(mot_de_passe), maintenant()))
        return self.utilisateur(nouvel_id)

    def utilisateur(self, id_utilisateur: int) -> dict | None:
        lignes = self.base.lire("SELECT * FROM utilisateurs WHERE id = ?", (id_utilisateur,))
        return _public(lignes[0]) if lignes else None

    def lister(self) -> list[dict]:
        return [_public(u) for u in self.base.lire("SELECT * FROM utilisateurs ORDER BY identifiant")]

    def modifier(self, id_utilisateur: int, role: str | None = None, actif: bool | None = None,
                 mot_de_passe: str | None = None) -> dict:
        if role is not None:
            if role not in ROLES:
                raise ValueError(f"rôle inconnu : {role}")
            self.base.executer("UPDATE utilisateurs SET role = ? WHERE id = ?", (role, id_utilisateur))
        if actif is not None:
            self.base.executer("UPDATE utilisateurs SET actif = ? WHERE id = ?", (int(actif), id_utilisateur))
            if not actif:     # compte désactivé : on le déconnecte partout
                self.base.executer("DELETE FROM jetons WHERE utilisateur_id = ?", (id_utilisateur,))
        if mot_de_passe is not None:
            if len(mot_de_passe) < LONGUEUR_MIN:
                raise ValueError(f"mot de passe d'au moins {LONGUEUR_MIN} caractères")
            self.base.executer("UPDATE utilisateurs SET mot_de_passe = ? WHERE id = ?",
                               (hacher(mot_de_passe), id_utilisateur))
            # nouveau mot de passe : toutes les anciennes connexions sont fermées
            self.base.executer("DELETE FROM jetons WHERE utilisateur_id = ?", (id_utilisateur,))
        return self.utilisateur(id_utilisateur)

    def assurer_admin(self) -> str | None:
        """Premier démarrage : crée le compte « admin » et renvoie son mot de passe (à noter !)."""
        if self.base.lire("SELECT id FROM utilisateurs LIMIT 1"):
            return None
        mot_de_passe = secrets.token_urlsafe(9)
        self.creer("admin", "Administrator", "admin", mot_de_passe)
        return mot_de_passe

    def reinitialiser_admin(self) -> str:
        """En cas d'oubli (scripts/reinitialiser_admin.py)."""
        mot_de_passe = secrets.token_urlsafe(9)
        lignes = self.base.lire("SELECT id FROM utilisateurs WHERE identifiant = 'admin'")
        if lignes:
            self.modifier(lignes[0]["id"], role="admin", actif=True, mot_de_passe=mot_de_passe)
        else:
            self.creer("admin", "Administrator", "admin", mot_de_passe)
        return mot_de_passe

    # -- Connexion ------------------------------------------------------------------
    def connecter(self, identifiant: str, mot_de_passe: str) -> dict:
        identifiant = identifiant.strip().lower()
        nombre, depuis = self._echecs.get(identifiant, (0, 0.0))
        if nombre >= MAX_ECHECS and time.monotonic() - depuis < BLOCAGE_SECONDES:
            raise ErreurConnexion("bloque")
        lignes = self.base.lire("SELECT * FROM utilisateurs WHERE identifiant = ?", (identifiant,))
        u = lignes[0] if lignes else None
        if not u or not u["actif"] or not verifier(mot_de_passe, u["mot_de_passe"]):
            self._echecs[identifiant] = (nombre + 1 if nombre < MAX_ECHECS else 1, time.monotonic())
            raise ErreurConnexion("identifiants")       # même message : on ne dit pas ce qui est faux
        self._echecs.pop(identifiant, None)
        jeton = secrets.token_urlsafe(32)
        expire = datetime.now(timezone.utc) + DUREE_JETON
        self.base.executer("INSERT INTO jetons (jeton, utilisateur_id, expire_le) VALUES (?, ?, ?)",
                           (jeton, u["id"], expire.isoformat()))
        return {"jeton": jeton, "utilisateur": _public(u)}

    def utilisateur_par_jeton(self, jeton: str | None) -> dict | None:
        if not jeton:
            return None
        lignes = self.base.lire(
            """SELECT u.*, j.expire_le FROM jetons j JOIN utilisateurs u ON u.id = j.utilisateur_id
               WHERE j.jeton = ?""", (jeton,))
        if not lignes:
            return None
        u = lignes[0]
        if not u["actif"] or datetime.fromisoformat(u["expire_le"]) < datetime.now(timezone.utc):
            self.deconnecter(jeton)
            return None
        return _public(u)

    def deconnecter(self, jeton: str) -> None:
        self.base.executer("DELETE FROM jetons WHERE jeton = ?", (jeton,))
