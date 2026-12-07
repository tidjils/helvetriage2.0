"""Joue les cas fictifs d'un fichier YAML dans le VRAI assistant et les enregistre dans la base.

Chaque cas passe par les questions, le triage et l'agenda, comme un patient dans le chat.

Depuis le dossier du projet :
    python scripts/generer_cas_demo.py      # 1. crée data/demo/cas_demo.yaml
    python scripts/remplir_demo.py          # 2. joue ces cas -> data/patients.db
    python scripts/remplir_demo.py autre.yaml
    python scripts/remplir_demo.py --vider  # efface TOUS les cas (garde les comptes)

⚠️ Arrêtez le serveur (fenêtre n°1, Ctrl + C) avant, puis relancez-le après :
il recharge ainsi les créneaux réservés.
"""

import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from assistant.service import ServiceConversations  # noqa: E402

FICHIER = Path(__file__).parents[1] / "data" / "demo" / "cas_demo.yaml"


def jouer(service: ServiceConversations, cas: dict) -> str:
    ident = service.creer(cas["langue"])["id"]
    conversation = service.sessions[ident].conversation
    for _ in range(60):
        if conversation.terminee:
            break
        if conversation.phase == "creneau":
            service.envoyer(ident, "1")
        elif conversation.phase == "actuel":                 # boutons « encore maintenant ? »
            passe = str(cas["reponses"].get("actuel", "")).lower() in ("nein", "non", "no")
            if conversation._etape_actuel == "relecture":
                service.envoyer(ident, "@confirme" if passe else "@encore")
            else:
                service.envoyer(ident, "@passe" if passe else "@present")
        elif conversation.phase == "carte":
            service.envoyer(ident, str(cas.get("carte", "nicht dabei")))
        else:
            champ = conversation.questions[conversation.index]["champ"]
            service.envoyer(ident, str(cas["reponses"].get(champ, "")))
    return ident


def dater(service: ServiceConversations, ident: str, jours: int) -> None:
    """Place le cas dans le passé (statistiques sur 14 jours)."""
    quand = datetime.now(timezone.utc) - timedelta(days=jours, minutes=random.randint(0, 600))
    texte = quand.isoformat(timespec="seconds")
    service.base.executer("UPDATE conversations SET cree_le = ?, maj_le = ? WHERE id = ?", (texte, texte, ident))


def main() -> None:
    service = ServiceConversations()
    if "--vider" in sys.argv:
        if input("Effacer TOUS les cas, patients et notes (les comptes restent) ? Tapez OUI : ").strip() == "OUI":
            for table in ("notes", "conversations", "patients"):
                service.base.executer(f"DELETE FROM {table}")
            print("Base vidée.")
        return

    fichier = Path(next((a for a in sys.argv[1:] if a.endswith((".yaml", ".yml"))), FICHIER))
    if not fichier.exists():
        print(f"Fichier introuvable : {fichier}\nCréez-le d'abord : python scripts/generer_cas_demo.py")
        return
    tous = yaml.safe_load(fichier.read_text(encoding="utf-8"))["cas"]
    auteurs = [u["nom"] for u in service.auth.lister()] or ["Demo"]
    for i, cas in enumerate(tous, 1):
        ident = jouer(service, cas)
        dater(service, ident, int(cas.get("jours_passes", 0)))
        if cas.get("statut"):
            service.base.changer_statut(ident, cas["statut"])
        if cas.get("note"):
            service.base.ajouter_note(ident, random.choice(auteurs), cas["note"])
        print(f"\r{i}/{len(tous)} cas joués", end="", flush=True)

    stats = service.statistiques()
    print(f"\n\nTerminé. Total dans la base : {stats['total']} demandes, {stats['patients']} patients.")
    print("Par urgence :", stats["par_niveau"])
    print("Par accès   :", stats["par_acces"])
    print("\nRelancez maintenant le serveur (fenêtre n°1) puis ouvrez http://localhost:5173/#/arzt")


if __name__ == "__main__":
    main()
