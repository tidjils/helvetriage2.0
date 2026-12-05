import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, type Niveau, type Option } from "../api";
import { Options } from "./Options";
import { useLangue, useTextes } from "../i18n";

interface Bulle {
  role: "assistant" | "patient";
  texte: string;
}

export function PatientChat() {
  const langue = useLangue();
  const t = useTextes();
  const [idSession, setIdSession] = useState<string | null>(null);
  const [bulles, setBulles] = useState<Bulle[]>([]);
  const [saisie, setSaisie] = useState("");
  const [enAttente, setEnAttente] = useState(false);
  const [terminee, setTerminee] = useState(false);
  const [niveau, setNiveau] = useState<Niveau | null>(null);
  const [orientation, setOrientation] = useState<string | null>(null);
  const [options, setOptions] = useState<Option[]>([]);
  const [choix, setChoix] = useState<{ valeur: string; libelle: string }[]>([]);
  const [erreur, setErreur] = useState<string | null>(null);
  const demarre = useRef(false);
  const basDeListe = useRef<HTMLDivElement>(null);

  async function demarrer() {
    setBulles([]);
    setTerminee(false);
    setNiveau(null);
    setOrientation(null);
    setOptions([]);
    setChoix([]);
    setErreur(null);
    try {
      const nouvelle = await api.creerConversation(langue);
      setIdSession(nouvelle.id);
      setBulles([{ role: "assistant", texte: nouvelle.message }]);
    } catch {
      setErreur(t.indisponible);
    }
  }

  // Une seule conversation au chargement (StrictMode exécute les effets deux fois)
  useEffect(() => {
    if (!demarre.current) {
      demarre.current = true;
      void demarrer();
    }
  }, []);

  useEffect(() => {
    basDeListe.current?.scrollIntoView({ behavior: "smooth" });
  }, [bulles, orientation, options, choix]);

  // texte = ce qui est envoyé au serveur ; affichage = ce que voit le patient (ex. le créneau)
  async function transmettre(texte: string, affichage: string = texte) {
    if (!texte || !idSession || enAttente || terminee) return;
    setBulles((b) => [...b, { role: "patient", texte: affichage }]);
    setChoix([]);
    setEnAttente(true);
    try {
      const tour = await api.envoyer(idSession, texte);
      setBulles((b) => [...b, { role: "assistant", texte: tour.message }]);
      setChoix(tour.choix ?? []);
      if (tour.terminee) {
        setTerminee(true);
        setNiveau(tour.niveau);
        setOrientation(tour.orientation);
        setOptions(tour.options ?? []);
      }
    } catch {
      setErreur(t.envoiImpossible);
    } finally {
      setEnAttente(false);
    }
  }

  function envoyer(evenement: FormEvent) {
    evenement.preventDefault();
    const texte = saisie.trim();
    if (!texte) return;
    setSaisie("");
    void transmettre(texte);
  }

  return (
    <section className="chat">
      {niveau === "rouge" && (
        <a className="alerte-rouge" href="tel:144">
          <strong>{t.alerteTitre}</strong>
          <span>{t.alerteSous}</span>
        </a>
      )}

      <div className="fil" aria-live="polite">
        {bulles.map((bulle, i) => (
          <div key={i} className={`bulle ${bulle.role}`}>
            {bulle.texte}
          </div>
        ))}
        {enAttente && <div className="bulle assistant attente">…</div>}
        {choix.length > 0 && !enAttente && (
          <div className="choix">
            {choix.map((c) => (
              <button
                key={c.valeur}
                className={c.valeur === "autres" ? "choix-bouton secondaire" : "choix-bouton"}
                onClick={() => void transmettre(c.valeur, c.libelle)}
              >
                {c.libelle}
              </button>
            ))}
          </div>
        )}
        {options.length > 0 ? (
          <Options options={options} niveau={niveau} />
        ) : (
          orientation && (
            <div className={`orientation niveau-${niveau ?? "non_classe"}`}>
              {orientation.split("\n").map((ligne, i) => (
                <p key={i}>{ligne}</p>
              ))}
            </div>
          )
        )}
        {erreur && <div className="erreur">{erreur}</div>}
        <div ref={basDeListe} />
      </div>

      {terminee ? (
        <button className="nouveau" onClick={() => void demarrer()}>
          {t.nouveau}
        </button>
      ) : (
        <form className="saisie" onSubmit={envoyer}>
          <input
            value={saisie}
            onChange={(e) => setSaisie(e.target.value)}
            placeholder={t.placeholder}
            aria-label={t.placeholder}
            disabled={!idSession || enAttente}
            autoFocus
          />
          <button type="submit" disabled={!saisie.trim() || enAttente}>
            {t.envoyer}
          </button>
        </form>
      )}
    </section>
  );
}
