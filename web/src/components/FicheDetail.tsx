import { type FormEvent, useState } from "react";
import { api, type Fiche, STATUTS, type Statut } from "../api";
import { type Textes, useTextes } from "../i18n";
import { useSession } from "../session";
import { moment } from "./ArztDashboard";

function valeur(v: string | number | boolean | null | undefined, t: Textes) {
  if (v === null || v === undefined || v === "") return t.nonRenseigne;
  if (typeof v === "boolean") return v ? t.oui : t.non;
  return String(v);
}

export function FicheDetail({
  fiche,
  onOuvrir,
  onModifie,
}: {
  fiche: Fiche;
  onOuvrir: (id: string) => void; // ouvrir un autre cas (historique)
  onModifie: () => void; // statut ou note changés : recharger
}) {
  const t = useTextes();
  const { jeton, gererErreur } = useSession();
  const [note, setNote] = useState("");
  const [enregistrement, setEnregistrement] = useState(false);
  const v = (x: string | number | boolean | null | undefined) => valeur(x, t);
  const p = fiche.patient;
  const constantes = Object.entries(p.constantes);

  async function changerStatut(statut: Statut) {
    try {
      await api.changerStatut(jeton, fiche.id, statut);
      onModifie();
    } catch (e) {
      gererErreur(e);
    }
  }

  async function ajouterNote(e: FormEvent) {
    e.preventDefault();
    if (!note.trim()) return;
    setEnregistrement(true);
    try {
      await api.ajouterNote(jeton, fiche.id, note);
      setNote("");
      onModifie();
    } catch (err) {
      gererErreur(err);
    } finally {
      setEnregistrement(false);
    }
  }

  return (
    <article className="fiche">
      <div className={`bandeau niveau-${fiche.niveau}`}>
        <strong>{fiche.niveau_libelle}</strong>
        <span>{fiche.action}</span>
        {!fiche.terminee && <em>{t.conversationEnCours}</em>}
      </div>

      {/* Actions de l'équipe (cachées à l'impression) */}
      <div className="actions-fiche">
        <div className="statuts" role="group" aria-label={t.statut}>
          {STATUTS.map((s) => (
            <button
              key={s}
              className={`statut statut-${s} ${fiche.statut === s ? "actif" : ""}`}
              aria-pressed={fiche.statut === s}
              onClick={() => void changerStatut(s)}
            >
              {t.statuts[s]}
            </button>
          ))}
        </div>
        <button className="secondaire petit" onClick={() => window.print()}>
          🖨 {t.imprimer}
        </button>
      </div>

      <h3>{t.regles}</h3>
      {fiche.regles.length === 0 ? (
        <p className="vide">{t.aucuneRegle}</p>
      ) : (
        <ul>
          {fiche.regles.map((r, i) => (
            <li key={i}>
              {r.description} <small>({r.source})</small>
              {r.a_valider && <span className="a-valider">{t.aValider}</span>}
            </li>
          ))}
        </ul>
      )}

      {(p.rendez_vous_libelle || p.carte_assurance || p.eligibilite_libelle) && (
        <div className="rendez-vous">
          <div>
            <span>{t.rendezVous}</span>
            <strong>{p.rendez_vous_libelle ?? "—"}</strong>
          </div>
          <div>
            <span>{t.carte}</span>
            <strong>{p.carte_assurance ?? t.nonSaisie}</strong>
          </div>
          {p.eligibilite_libelle && (
            <div>
              <span>{t.acces}</span>
              <strong>{p.eligibilite_libelle}</strong>
            </div>
          )}
        </div>
      )}

      <h3>{t.symptomes}</h3>
      {fiche.symptomes.length === 0 ? (
        <p className="vide">{t.aucunSymptome}</p>
      ) : (
        <div className="symptomes">
          {fiche.symptomes.map((s) => (
            <span key={s} className="symptome">
              {s}
            </span>
          ))}
        </div>
      )}

      <h3>{t.patient}</h3>
      <dl>
        <dt>{t.nom}</dt>
        <dd>{v([p.nom, p.prenom].filter(Boolean).join(" "))}</dd>
        <dt>{t.dateNaissance}</dt>
        <dd>{v(p.date_naissance)}</dd>
        <dt>{t.email}</dt>
        <dd>{p.email ? <a href={`mailto:${p.email}`}>{p.email}</a> : t.nonRenseigne}</dd>
        <dt>{t.telephone}</dt>
        <dd>{p.telephone ? <a href={`tel:${p.telephone}`}>{p.telephone}</a> : t.nonRenseigne}</dd>
        <dt>{t.age}</dt>
        <dd>{v(p.age)}</dd>
        <dt>{t.sexe}</dt>
        <dd>{v(p.sexe)}</dd>
        <dt>{t.localisation}</dt>
        <dd>
          {v(p.localisation)}
          {p.canton && ` (${t.canton} ${p.canton})`}
        </dd>
        <dt>{t.motif}</dt>
        <dd>{v(p.motif)}</dd>
        <dt>{t.debut}</dt>
        <dd>{v(p.debut)}</dd>
        <dt>{t.intensite}</dt>
        <dd>{p.intensite !== null ? `${p.intensite}/10` : t.nonRenseigne}</dd>
        <dt>{t.evolution}</dt>
        <dd>{v(p.evolution)}</dd>
        <dt>{t.antecedents}</dt>
        <dd>{v(p.antecedents)}</dd>
        <dt>{t.traitements}</dt>
        <dd>{v(p.traitements)}</dd>
        <dt>{t.allergies}</dt>
        <dd>{v(p.allergies)}</dd>
        <dt>{t.grossesse}</dt>
        <dd>{v(p.grossesse)}</dd>
        <dt>{t.remarques}</dt>
        <dd>{v(p.remarques)}</dd>
      </dl>

      <h3>{t.constantes}</h3>
      {constantes.length === 0 ? (
        <p className="vide">{t.aucuneConstante}</p>
      ) : (
        <dl>
          {constantes.map(([cle, mesure]) => (
            <div key={cle} className="ligne">
              <dt>{t.nomsConstantes[cle] ?? cle}</dt>
              <dd>{mesure}</dd>
            </div>
          ))}
        </dl>
      )}

      <h3>{t.notes}</h3>
      {fiche.notes.length === 0 ? (
        <p className="vide">{t.aucuneNote}</p>
      ) : (
        <ul className="notes">
          {fiche.notes.map((n, i) => (
            <li key={i}>
              <span className="meta">
                {n.auteur} · {moment(n.cree_le, t.locale)}
              </span>
              <p>{n.texte}</p>
            </li>
          ))}
        </ul>
      )}
      <form className="ajout-note" onSubmit={ajouterNote}>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={t.placeholderNote}
          aria-label={t.placeholderNote}
          rows={2}
        />
        <button type="submit" disabled={!note.trim() || enregistrement}>
          {t.ajouterNote}
        </button>
      </form>

      {fiche.historique.length > 0 && (
        <>
          <h3>{t.historique}</h3>
          <ul className="historique">
            {fiche.historique.map((h) => (
              <li key={h.id}>
                <button className="lien" onClick={() => onOuvrir(h.id)}>
                  <span className={`badge niveau-${h.niveau}`}>{h.niveau_libelle}</span>{" "}
                  {moment(h.creee_le, t.locale)} – {h.motif ?? t.motifInconnu}
                </button>
              </li>
            ))}
          </ul>
        </>
      )}

      <h3>{t.transcription}</h3>
      <div className="transcription">
        {fiche.transcription.map((ligne, i) => (
          <p key={i} className={ligne.role}>
            <b>{ligne.role === "patient" ? t.patient : t.assistant}:</b> {ligne.texte}
          </p>
        ))}
      </div>

      <p className="pied">{t.pied}</p>
    </article>
  );
}
