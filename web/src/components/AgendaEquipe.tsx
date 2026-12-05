import { useEffect, useState } from "react";
import { api, type RappelAgenda } from "../api";
import { useLangue, useTextes } from "../i18n";
import { useSession } from "../session";

// Les rappels des 7 prochains jours, regroupés par jour
export function AgendaEquipe() {
  const langue = useLangue();
  const t = useTextes();
  const { jeton, gererErreur } = useSession();
  const [rappels, setRappels] = useState<RappelAgenda[] | null>(null);

  useEffect(() => {
    let actif = true;
    const charger = () =>
      api
        .agenda(jeton, langue)
        .then((r) => actif && setRappels(r))
        .catch(gererErreur);
    void charger();
    const minuteur = setInterval(charger, 10000);
    return () => {
      actif = false;
      clearInterval(minuteur);
    };
  }, [jeton, langue, gererErreur]);

  if (rappels === null) return null;

  const parJour = new Map<string, RappelAgenda[]>();
  for (const r of rappels) parJour.set(r.jour, [...(parJour.get(r.jour) ?? []), r]);

  const aujourdHui = new Date();
  const demain = new Date(aujourdHui.getTime() + 86400000);
  const isoLocal = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  function titreJour(jour: string) {
    const date = new Date(`${jour}T12:00:00`).toLocaleDateString(t.locale, {
      weekday: "long",
      day: "numeric",
      month: "long",
    });
    if (jour === isoLocal(aujourdHui)) return `${t.aujourdhui} – ${date}`;
    if (jour === isoLocal(demain)) return `${t.demain} – ${date}`;
    return date;
  }

  return (
    <section className="page">
      <h2>{t.agendaTitre}</h2>
      {rappels.length === 0 && <p className="vide">{t.aucunRappel}</p>}
      {[...parJour.entries()].map(([jour, liste]) => (
        <div key={jour} className="jour">
          <h3>{titreJour(jour)}</h3>
          <ul className="rappels">
            {liste.map((r) => (
              <li key={r.id}>
                <a href={`#/arzt/${r.id}`} className={`rappel ${r.statut === "traite" ? "traitee" : ""}`}>
                  <span className="heure">{r.heure}</span>
                  <span className={`badge niveau-${r.niveau}`}>{r.niveau_libelle}</span>
                  <span className="qui">
                    <strong>{r.nom ?? "—"}</strong>
                    <span className="motif-court">{r.motif ?? t.motifInconnu}</span>
                  </span>
                  <span className={`statut statut-${r.statut}`}>{t.statuts[r.statut]}</span>
                </a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
