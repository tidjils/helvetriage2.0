"""API HTTP (FastAPI) : une fine couche autour de ServiceConversations.

Lancer en local :
    uvicorn assistant.api:app --reload --app-dir src

Documentation interactive ensuite sur http://localhost:8000/docs

Deux sortes de routes :
- PATIENT (publiques) : /api/conversations… -> le chat, sans connexion ;
- PERSONNEL (protégées) : /api/fiches, /api/agenda, /api/statistiques,
  /api/export.csv, /api/utilisateurs -> il faut un jeton (en-tête
  « Authorization: Bearer <jeton> »), obtenu avec /api/auth/connexion.
"""

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from assistant.auth import ErreurConnexion
from assistant.service import LANGUES, ConversationIntrouvable, ServiceConversations

app = FastAPI(title="Helvetriage – assistant de pré-consultation", version="0.2.0")

# L'interface React tourne sur un autre port en développement (Vite : 5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

service = ServiceConversations()

# Premier démarrage : compte administrateur créé automatiquement
_mot_de_passe_admin = service.auth.assurer_admin()
if _mot_de_passe_admin:
    print("\n" + "=" * 64)
    print("  PREMIER DÉMARRAGE : compte administrateur créé")
    print("  Identifiant  : admin")
    print(f"  Mot de passe : {_mot_de_passe_admin}")
    print("  -> Notez-le maintenant, il ne sera plus affiché.")
    print("  (oublié ? python scripts/reinitialiser_admin.py)")
    print("=" * 64 + "\n", flush=True)


# -- Erreurs communes ------------------------------------------------------------------
@app.exception_handler(ConversationIntrouvable)
def _introuvable(_: Request, __: ConversationIntrouvable):
    return JSONResponse(status_code=404, content={"detail": "introuvable"})


@app.exception_handler(ValueError)
def _invalide(_: Request, erreur: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(erreur)})


# -- Contrôle d'accès ----------------------------------------------------------------
def personnel(authorization: str | None = Header(default=None)) -> dict:
    """Vérifie le jeton envoyé par le site ; sinon 401 (« connectez-vous »)."""
    jeton = authorization.removeprefix("Bearer ").strip() if authorization else None
    utilisateur = service.auth.utilisateur_par_jeton(jeton)
    if utilisateur is None:
        raise HTTPException(401, "connexion requise")
    return utilisateur


def admin(utilisateur: dict = Depends(personnel)) -> dict:
    if utilisateur["role"] != "admin":
        raise HTTPException(403, "réservé à l'administrateur")
    return utilisateur


# -- Modèles des données reçues ------------------------------------------------------
class NouvelleConversation(BaseModel):
    langue: str | None = None


class Message(BaseModel):
    texte: str = Field(max_length=2000)


class Connexion(BaseModel):
    identifiant: str = Field(max_length=100)
    mot_de_passe: str = Field(max_length=200)


class Statut(BaseModel):
    statut: str


class Note(BaseModel):
    texte: str = Field(max_length=4000)


class NouvelUtilisateur(BaseModel):
    identifiant: str = Field(max_length=100)
    nom: str = Field(max_length=200)
    role: str
    mot_de_passe: str = Field(max_length=200)


class ModificationUtilisateur(BaseModel):
    role: str | None = None
    actif: bool | None = None
    mot_de_passe: str | None = Field(default=None, max_length=200)


# -- Routes publiques (patient) --------------------------------------------------------
@app.get("/api/sante")
def sante():
    return {"statut": "ok", "langue": service.langue, "langues": list(LANGUES)}


@app.post("/api/conversations")
def creer_conversation(demande: NouvelleConversation | None = None):
    return service.creer(demande.langue if demande else None)


@app.post("/api/conversations/{id_session}/messages")
def envoyer_message(id_session: str, message: Message):
    return service.envoyer(id_session, message.texte)


# -- Connexion du personnel -----------------------------------------------------------
@app.post("/api/auth/connexion")
def connexion(demande: Connexion):
    try:
        return service.auth.connecter(demande.identifiant, demande.mot_de_passe)
    except ErreurConnexion as erreur:
        if str(erreur) == "bloque":
            raise HTTPException(429, "trop d'essais, réessayez dans 5 minutes")
        raise HTTPException(401, "identifiant ou mot de passe incorrect")


@app.post("/api/auth/deconnexion")
def deconnexion(authorization: str | None = Header(default=None)):
    if authorization:
        service.auth.deconnecter(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


@app.get("/api/auth/moi")
def moi(utilisateur: dict = Depends(personnel)):
    return utilisateur


# -- Personnel : cas, fiches, notes, statut ------------------------------------------
@app.get("/api/fiches")
def liste_fiches(langue: str | None = None, _: dict = Depends(personnel)):
    """langue = langue de l'interface du personnel (de, fr, en)."""
    return service.liste_fiches(langue)


@app.get("/api/fiches/{id_session}")
def fiche(id_session: str, langue: str | None = None, _: dict = Depends(personnel)):
    return service.fiche(id_session, langue)


@app.put("/api/fiches/{id_session}/statut")
def changer_statut(id_session: str, demande: Statut, _: dict = Depends(personnel)):
    service.changer_statut(id_session, demande.statut)
    return {"ok": True}


@app.post("/api/fiches/{id_session}/notes")
def ajouter_note(id_session: str, demande: Note, utilisateur: dict = Depends(personnel)):
    return service.ajouter_note(id_session, utilisateur["nom"], demande.texte)


# -- Personnel : agenda, statistiques, export ----------------------------------------
@app.get("/api/agenda")
def agenda(langue: str | None = None, jours: int = 7, _: dict = Depends(personnel)):
    return service.agenda_equipe(langue, max(1, min(jours, 31)))


@app.get("/api/statistiques")
def statistiques(jours: int = 14, _: dict = Depends(personnel)):
    return service.statistiques(max(1, min(jours, 90)))


@app.get("/api/export.csv")
def export_csv(langue: str | None = None, _: dict = Depends(personnel)):
    return Response(service.export_csv(langue), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="helvetriage.csv"'})


# -- Administrateur : comptes ---------------------------------------------------------
@app.get("/api/utilisateurs")
def utilisateurs(_: dict = Depends(admin)):
    return service.auth.lister()


@app.post("/api/utilisateurs")
def creer_utilisateur(demande: NouvelUtilisateur, _: dict = Depends(admin)):
    return service.auth.creer(demande.identifiant, demande.nom, demande.role, demande.mot_de_passe)


@app.put("/api/utilisateurs/{id_utilisateur}")
def modifier_utilisateur(id_utilisateur: int, demande: ModificationUtilisateur,
                         moi_meme: dict = Depends(admin)):
    if id_utilisateur == moi_meme["id"] and (demande.actif is False or
                                             (demande.role and demande.role != "admin")):
        raise HTTPException(400, "vous ne pouvez pas retirer vos propres droits d'administrateur")
    return service.auth.modifier(id_utilisateur, demande.role, demande.actif, demande.mot_de_passe)
