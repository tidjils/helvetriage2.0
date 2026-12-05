import { type FormEvent, useCallback, useEffect, useState } from "react";
import { api, ErreurApi, ROLES, type Role, type Utilisateur } from "../api";
import { useTextes } from "../i18n";
import { useSession } from "../session";

// Gestion des comptes du personnel (réservé à l'administrateur)
export function Administration() {
  const t = useTextes();
  const { jeton, utilisateur: moi, gererErreur } = useSession();
  const [liste, setListe] = useState<Utilisateur[]>([]);
  const [message, setMessage] = useState<{ texte: string; erreur: boolean } | null>(null);
  const [nouveau, setNouveau] = useState({ identifiant: "", nom: "", role: "medecin" as Role, mot_de_passe: "" });
  const [motsDePasse, setMotsDePasse] = useState<Record<number, string>>({});

  const charger = useCallback(() => {
    api.utilisateurs(jeton).then(setListe).catch(gererErreur);
  }, [jeton, gererErreur]);
  useEffect(charger, [charger]);

  async function action(fn: () => Promise<unknown>, succes: string) {
    try {
      await fn();
      setMessage({ texte: succes, erreur: false });
      charger();
    } catch (e) {
      gererErreur(e);
      setMessage({ texte: e instanceof ErreurApi ? e.message : t.erreur, erreur: true });
    }
  }

  function creer(e: FormEvent) {
    e.preventDefault();
    void action(async () => {
      await api.creerUtilisateur(jeton, nouveau);
      setNouveau({ identifiant: "", nom: "", role: "medecin", mot_de_passe: "" });
    }, t.utilisateurCree);
  }

  return (
    <section className="page">
      <h2>{t.adminTitre}</h2>
      {message && <p className={message.erreur ? "erreur" : "info-bandeau"}>{message.texte}</p>}

      <table className="utilisateurs">
        <thead>
          <tr>
            <th>{t.identifiant}</th>
            <th>{t.nom}</th>
            <th>{t.role}</th>
            <th>{t.statut}</th>
            <th>{t.nouveauMdp}</th>
          </tr>
        </thead>
        <tbody>
          {liste.map((u) => {
            const soi = u.id === moi.id;
            return (
              <tr key={u.id} className={u.actif ? "" : "inactif"}>
                <td>
                  {u.identifiant}
                  {soi && <em> ({t.vous})</em>}
                </td>
                <td>{u.nom}</td>
                <td>
                  <select
                    value={u.role}
                    disabled={soi}
                    aria-label={t.role}
                    onChange={(e) =>
                      void action(
                        () => api.modifierUtilisateur(jeton, u.id, { role: e.target.value as Role }),
                        `${u.identifiant}: ${t.roles[e.target.value]}`,
                      )
                    }
                  >
                    {ROLES.map((r) => (
                      <option key={r} value={r}>
                        {t.roles[r]}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  {u.actif ? t.actif : t.inactif}{" "}
                  {!soi && (
                    <button
                      className="lien"
                      onClick={() =>
                        void action(
                          () => api.modifierUtilisateur(jeton, u.id, { actif: !u.actif }),
                          `${u.identifiant}: ${u.actif ? t.inactif : t.actif}`,
                        )
                      }
                    >
                      {u.actif ? t.desactiver : t.activer}
                    </button>
                  )}
                </td>
                <td>
                  <form
                    className="en-ligne"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void action(async () => {
                        await api.modifierUtilisateur(jeton, u.id, { mot_de_passe: motsDePasse[u.id] });
                        setMotsDePasse((m) => ({ ...m, [u.id]: "" }));
                      }, t.mdpChange);
                    }}
                  >
                    <input
                      type="password"
                      autoComplete="new-password"
                      value={motsDePasse[u.id] ?? ""}
                      onChange={(e) => setMotsDePasse((m) => ({ ...m, [u.id]: e.target.value }))}
                      aria-label={`${t.nouveauMdp} ${u.identifiant}`}
                      minLength={8}
                    />
                    <button type="submit" className="secondaire petit" disabled={(motsDePasse[u.id] ?? "").length < 8}>
                      {t.definir}
                    </button>
                  </form>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <form className="nouvel-utilisateur" onSubmit={creer}>
        <h3>{t.nouvelUtilisateur}</h3>
        <label>
          {t.identifiant}
          <input
            value={nouveau.identifiant}
            onChange={(e) => setNouveau({ ...nouveau, identifiant: e.target.value })}
            required
          />
        </label>
        <label>
          {t.nom}
          <input value={nouveau.nom} onChange={(e) => setNouveau({ ...nouveau, nom: e.target.value })} required />
        </label>
        <label>
          {t.role}
          <select value={nouveau.role} onChange={(e) => setNouveau({ ...nouveau, role: e.target.value as Role })}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t.roles[r]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t.motDePasse}
          <input
            type="password"
            autoComplete="new-password"
            value={nouveau.mot_de_passe}
            onChange={(e) => setNouveau({ ...nouveau, mot_de_passe: e.target.value })}
            minLength={8}
            required
          />
          <small>{t.mdpRegle}</small>
        </label>
        <button type="submit">{t.creer}</button>
      </form>
    </section>
  );
}
