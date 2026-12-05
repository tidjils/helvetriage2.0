import { useEffect, useState } from "react";
import { api, type Statistiques as Stats } from "../api";
import { useTextes } from "../i18n";
import { useSession } from "../session";

// Une liste de barres horizontales : libellé, barre proportionnelle, nombre
function Barres({
  titre,
  valeurs,
  noms,
  classe,
}: {
  titre: string;
  valeurs: Record<string, number>;
  noms: Record<string, string>;
  classe?: (cle: string) => string;
}) {
  const entrees = Object.entries(valeurs).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entrees.map(([, n]) => n));
  return (
    <div className="bloc-stat">
      <h3>{titre}</h3>
      {entrees.length === 0 && <p className="vide">—</p>}
      {entrees.map(([cle, n]) => (
        <div key={cle} className="barre-ligne">
          <span className="barre-nom">{noms[cle] ?? cle}</span>
          <span className="barre-fond">
            <span className={`barre ${classe ? classe(cle) : ""}`} style={{ width: `${(n / max) * 100}%` }} />
          </span>
          <span className="barre-nombre">{n}</span>
        </div>
      ))}
    </div>
  );
}

export function Statistiques() {
  const t = useTextes();
  const { jeton, gererErreur } = useSession();
  const [stats, setStats] = useState<Stats | null>(null);

  useEffect(() => {
    api.statistiques(jeton).then(setStats).catch(gererErreur);
  }, [jeton, gererErreur]);

  if (!stats) return null;
  const maxJour = Math.max(1, ...stats.par_jour.map((j) => j.nombre));

  return (
    <section className="page">
      <h2>{t.statsTitre}</h2>
      <div className="chiffres">
        <div>
          <strong>{stats.total}</strong>
          <span>{t.statsTotal}</span>
        </div>
        <div>
          <strong>{stats.patients}</strong>
          <span>{t.statsPatients}</span>
        </div>
        <div>
          <strong>{stats.terminees}</strong>
          <span>{t.statsTerminees}</span>
        </div>
      </div>

      <div className="bloc-stat">
        <h3>{t.parJour}</h3>
        <div className="colonnes" role="img" aria-label={t.parJour}>
          {stats.par_jour.map((j) => (
            <div key={j.jour} className="colonne" title={`${j.jour}: ${j.nombre}`}>
              <span className="colonne-nombre">{j.nombre || ""}</span>
              <span className="colonne-barre" style={{ height: `${(j.nombre / maxJour) * 100}%` }} />
              <span className="colonne-jour">{j.jour.slice(8, 10)}.</span>
            </div>
          ))}
        </div>
      </div>

      <div className="grille-stats">
        <Barres
          titre={t.parNiveau}
          valeurs={stats.par_niveau}
          noms={t.niveauxNoms}
          classe={(c) => `niveau-${c}`}
        />
        <Barres titre={t.parStatut} valeurs={stats.par_statut} noms={t.statuts} />
        <Barres titre={t.parAcces} valeurs={stats.par_acces} noms={t.accesNoms} />
        <Barres titre={t.parLangue} valeurs={stats.par_langue} noms={t.languesNoms} />
      </div>
    </section>
  );
}
