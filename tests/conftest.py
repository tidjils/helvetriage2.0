"""Réglages communs aux tests : base de données temporaire en mémoire."""

import os

# Jamais de vrai fichier data/patients.db pendant les tests
os.environ["ASSISTANT_BASE"] = ":memory:"
