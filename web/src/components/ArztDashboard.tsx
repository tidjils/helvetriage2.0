import { useEffect, useMemo, useState } from "react";
import { api, type Fiche, type ResumeFiche } from "../api";
import { FicheDetail } from "./FicheDetail";
import { useLangue, useTextes } from "../i18n";
import { useSession } from "../session";

const INTERVALLE_MS = 3000; // rafraîchissement automatique

// « 14:05 » aujourd'hui, sinon « 03.12. 14:05 »
export function moment(iso: string, locale: string) {
  const d = new Date(iso);
  const heure = d.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === new Date().toDateString()) return heure;
  return `${d.toLocaleDateString(locale, { day: "2-digit", month: "2-digit" })} ${heure}`;
}

export function ArztDashboard({ selectionInitiale }: { selectionInitiale: string | null }) {
  const langue = useLangue();
  const t = useTextes();
  const { jeton, gererErreur } = useSession();
  const [fiches, setFiches] = useState<ResumeFiche[]>([]);
  const [selection, setSelection] = useState<string | null>(selectionInitiale);
  const [detail, setDetail] = useState<Fiche | null>(null);
  const [erreur, setErreur] = useState(false);
  const [recherche, setRecherche] = useState("");
  const [version, setVersion] = useState(0); // +1 = recharger tout de suite (après une action)

  useEffect(() => setSelection(selectionInitiale), [selectionInitiale]);

  function ouvrir(id: string) {
    setSelection(id);
    window.history.replaceState(null, "", `#/arzt/${id}`); // l'adresse garde le cas ouvert
  }

  // Liste des cas, déjà triée par le serveur (non traités, puis les plus urgents)
  useEffect(() => {
    let actif = true;
    const charger = async () => {
      try {
        const liste = await api.listeFiches(jeton, langue);
        if (actif) {
          setFiches(liste);
          setErreur(false);
        }
      } catch (e) {
        gererErreur(e);
        if (actif) setErreur(true);
      }
    };
    void charger();
    const minuteur = setInterval(charger, INTERVALLE_MS);
    return () => {
      actif = false;
      clearInterval(minuteur);
    };
  }, [langue, jeton, gererErreur, version]);

  // Détail du cas sélectionné, rafraîchi pendant que la conversation continue
  useEffect(() => {
    if (!selection) return;
    let actif = true;
    const charger = async () => {
      try {
        const fiche = await api.fiche(jeton, selection, langue);
        if (actif) setDetail(fiche);
      } catch (e) {
        gererErreur(e);
        if (actif) setDetail(null);
      }
    };
    void charger();
    const minuteur = setInterval(charger, INTERVALLE_MS);
    return () => {
      actif = false;
      clearInterval(minuteur);
    };
  }, [selection, langue, jeton, gererErreur, version]);

  const visibles = useMemo(() => {
    const r = recherche.trim().toLowerCase();
    if (!r) return fiches;
    return fiches.filter((f) => `${f.nom ?? ""} ${f.motif ?? ""}`.toLowerCase().includes(r));
  }, [fiches, recherche]);

  return (
    <section className="tableau">
      <aside className="liste">
        <div className="liste-entete">
          <h2>
            {t.cas} ({fiches.length})
          </h2>
          <button
            className="secondaire petit"
            onClick={() => api.exporterCsv(jeton, langue).catch(gererErreur)}
          >
            {t.exporterCsv}
          </button>
        </div>
        <input
          className="recherche"
          type="search"
          value={recherche}
          onChange={(e) => setRecherche(e.target.value)}
          placeholder={t.rechercher}
          aria-label={t.rechercher}
        />
        {erreur && <p className="erreur">{t.serveurIndisponible}</p>}
        {fiches.length === 0 && !erreur && <p className="vide">{t.aucunCas}</p>}
        <ul>
          {visibles.map((f) => (
            <li key={f.id}>
              <button
                className={`carte ${selection === f.id ? "choisie" : ""} ${f.statut === "traite" ? "traitee" : ""}`}
                onClick={() => ouvrir(f.id)}
              >
                <span className="badges">
                  {/* En cours et sans règle déclenchée : pas encore évaluable */}
                  {!f.terminee && f.niveau === "non_classe" ? (
                    <span className="badge en-cours">{t.badgeEnCours}</span>
                  ) : (
                    <span className={`badge niveau-${f.niveau}`}>{f.niveau_libelle}</span>
                  )}
                  <span className={`statut statut-${f.statut}`}>{t.statuts[f.statut]}</span>
                  {f.langue !== langue && (
                    <span className="langue-patient" title={t.languePatient}>
                      {f.langue.toUpperCase()}
                    </span>
                  )}
                </span>
                {f.nom && <span className="nom-patient">{f.nom}</span>}
                <span className="motif">{f.motif ?? t.motifInconnu}</span>
                {f.rendez_vous && (
                  <span className="termin">
                    📅 {t.rappel} {f.rendez_vous}
                  </span>
                )}
                <span className="meta">
                  {[f.age && `${f.age} ${t.ansAbrege}`, f.sexe].filter(Boolean).join(", ") || "—"} ·{" "}
                  {moment(f.maj_le, t.locale)} · {f.terminee ? t.terminee : t.enCours}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <div className="detail">
        {detail && detail.id === selection ? (
          <FicheDetail
            key={detail.id}
            fiche={detail}
            onOuvrir={ouvrir}
            onModifie={() => setVersion((v) => v + 1)}
          />
        ) : (
          <p className="vide">{t.choisirCas}</p>
        )}
      </div>
    </section>
  );
}
