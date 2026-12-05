import type { Niveau, Option } from "../api";
import { useTextes } from "../i18n";

const ICONES: Record<Option["type"], string> = {
  appel: "📞",
  etablissement: "🏥",
  info: "ℹ️",
  rappel: "🩺",
};

// « 058 6 116 116 » -> « 0586116116 » pour le lien tel:
const lienTel = (numero: string) => `tel:${numero.replace(/[^\d+]/g, "")}`;

export function Options({ options, niveau }: { options: Option[]; niveau: Niveau | null }) {
  const t = useTextes();
  return (
    <div className="options" aria-label={t.possibilites}>
      <h3 className="options-titre">{t.possibilites}</h3>
      {options.map((o, i) => (
        <div
          key={i}
          className={`option ${o.type} ${o.importance} ${
            o.importance === "primaire" ? `niveau-${niveau ?? "non_classe"}` : ""
          }`}
        >
          <div className="option-entete">
            <span className="option-icone" aria-hidden>{ICONES[o.type]}</span>
            <strong>{o.titre}</strong>
          </div>
          {o.description && <p className="option-description">{o.description}</p>}
          {o.adresse && <p className="option-adresse">{o.adresse}</p>}
          {o.etapes.length > 0 && (
            <ul className="option-etapes">
              {o.etapes.map((e) => <li key={e}>{e}</li>)}
            </ul>
          )}
          {(o.telephone || o.itineraire) && (
            <div className="option-actions">
              {o.telephone && (
                <a className="bouton-appel" href={lienTel(o.telephone)}>
                  {t.appeler} {o.telephone}
                </a>
              )}
              {o.itineraire && (
                <a className="bouton-route" href={o.itineraire} target="_blank" rel="noreferrer">
                  {t.itineraire}
                </a>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
