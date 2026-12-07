"""Réglages communs aux tests : base de données temporaire en mémoire."""

import os

# Jamais de vrai fichier data/patients.db pendant les tests
os.environ["ASSISTANT_BASE"] = ":memory:"

# Jamais d'appel à la vraie API pendant les tests, même si la clé est définie sur le PC
os.environ.pop("LLM_API_KEY", None)
