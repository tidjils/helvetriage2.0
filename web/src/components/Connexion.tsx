import { type FormEvent, useState } from "react";
import { api, ErreurApi, type Utilisateur } from "../api";
import { useTextes } from "../i18n";

export function Connexion({
  onConnecte,
  message,
}: {
  onConnecte: (jeton: string, utilisateur: Utilisateur) => void;
  message: string | null;
}) {
  const t = useTextes();
  const [identifiant, setIdentifiant] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [enCours, setEnCours] = useState(false);

  async function envoyer(e: FormEvent) {
    e.preventDefault();
    setEnCours(true);
    setErreur(null);
    try {
      const reponse = await api.connexion(identifiant, motDePasse);
      setMotDePasse("");
      onConnecte(reponse.jeton, reponse.utilisateur);
    } catch (err) {
      if (err instanceof ErreurApi && err.statut === 429) setErreur(t.erreurBloque);
      else if (err instanceof ErreurApi && err.statut === 401) setErreur(t.erreurIdentifiants);
      else setErreur(t.erreur);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <section className="connexion">
      <form onSubmit={envoyer}>
        <h2>{t.connexionTitre}</h2>
        <p className="vide">{t.connexionInfo}</p>
        {message && <p className="info-bandeau">{message}</p>}
        <label>
          {t.identifiant}
          <input
            value={identifiant}
            onChange={(e) => setIdentifiant(e.target.value)}
            autoComplete="username"
            autoFocus
            required
          />
        </label>
        <label>
          {t.motDePasse}
          <input
            type="password"
            value={motDePasse}
            onChange={(e) => setMotDePasse(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {erreur && <p className="erreur">{erreur}</p>}
        <button type="submit" disabled={enCours || !identifiant || !motDePasse}>
          {t.seConnecter}
        </button>
      </form>
    </section>
  );
}
