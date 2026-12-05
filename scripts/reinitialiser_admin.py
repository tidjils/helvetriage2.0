"""Mot de passe administrateur oublié ? Lancer depuis le dossier du projet :

    python scripts/reinitialiser_admin.py

Un nouveau mot de passe est créé pour le compte « admin » et affiché une fois.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from assistant.service import ServiceConversations  # noqa: E402

mot_de_passe = ServiceConversations().auth.reinitialiser_admin()
print("\nCompte « admin » réinitialisé.")
print(f"Nouveau mot de passe : {mot_de_passe}")
print("Notez-le maintenant. Toutes les anciennes connexions de « admin » sont fermées.\n")
