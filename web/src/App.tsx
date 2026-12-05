import { useCallback, useEffect, useState } from "react";
import { api, type Utilisateur } from "./api";
import { PatientChat } from "./components/PatientChat";
import { ArztDashboard } from "./components/ArztDashboard";
import { AgendaEquipe } from "./components/AgendaEquipe";
import { Statistiques } from "./components/Statistiques";
import { Administration } from "./components/Administration";
import { Connexion } from "./components/Connexion";
import {
  LANGUES,
  type Langue,
  LangueContexte,
  TEXTES,
  langueMemorisee,
  memoriserLangue,
} from "./i18n";
import { SessionContexte, estConnexionRequise, jetonMemorise, memoriserJeton } from "./session";

// Navigation par l'adresse :
//   #/            chat patient (public)
//   #/arzt        cas            #/arzt/<id>  un cas ouvert
//   #/agenda      rappels        #/statistik  chiffres      #/admin  comptes
type Page = "patient" | "arzt" | "agenda" | "statistik" | "admin";

function lireAdresse(): { page: Page; id: string | null } {
  const [, page = "", id = null] = window.location.hash.replace(/^#/, "").split("/");
  const pages: Page[] = ["arzt", "agenda", "statistik", "admin"];
  return { page: (pages as string[]).includes(page) ? (page as Page) : "patient", id };
}

export function App() {
  const [adresse, setAdresse] = useState(lireAdresse());
  const [langue, setLangue] = useState<Langue>(langueMemorisee());
  const [jeton, setJeton] = useState<string | null>(jetonMemorise());
  const [utilisateur, setUtilisateur] = useState<Utilisateur | null>(null);
  const [verification, setVerification] = useState(jeton !== null);
  const [messageConnexion, setMessageConnexion] = useState<string | null>(null);
  const t = TEXTES[langue];

  useEffect(() => {
    const surChangement = () => setAdresse(lireAdresse());
    window.addEventListener("hashchange", surChangement);
    return () => window.removeEventListener("hashchange", surChangement);
  }, []);

  useEffect(() => {
    document.documentElement.lang = langue;
    memoriserLangue(langue);
  }, [langue]);

  const deconnecter = useCallback((message: string | null = null) => {
    setJeton(null);
    setUtilisateur(null);
    memoriserJeton(null);
    setMessageConnexion(message);
  }, []);

  // Au chargement : le jeton gardé est-il encore valable ?
  useEffect(() => {
    if (!jeton || utilisateur) return;
    api
      .moi(jeton)
      .then(setUtilisateur)
      .catch(() => deconnecter())
      .finally(() => setVerification(false));
  }, [jeton, utilisateur, deconnecter]);

  const gererErreur = useCallback(
    (erreur: unknown) => {
      if (estConnexionRequise(erreur)) deconnecter(TEXTES[langue].sessionExpiree);
    },
    [deconnecter, langue],
  );

  function connecte(nouveauJeton: string, u: Utilisateur) {
    memoriserJeton(nouveauJeton);
    setJeton(nouveauJeton);
    setUtilisateur(u);
    setMessageConnexion(null);
  }

  async function seDeconnecter() {
    if (jeton) await api.deconnexion(jeton).catch(() => undefined);
    deconnecter();
    window.location.hash = "#/";
  }

  const { page, id } = adresse;
  const session = jeton && utilisateur ? { jeton, utilisateur, gererErreur } : null;
  const lien = (cible: Page, texte: string) => (
    <a href={cible === "patient" ? "#/" : `#/${cible}`} className={page === cible ? "actif" : ""}>
      {texte}
    </a>
  );

  let contenu;
  if (page === "patient") {
    // key={langue} : changer de langue relance une conversation dans la nouvelle langue
    contenu = <PatientChat key={langue} />;
  } else if (!session) {
    contenu = verification ? null : <Connexion onConnecte={connecte} message={messageConnexion} />;
  } else if (page === "arzt") {
    contenu = <ArztDashboard selectionInitiale={id} />;
  } else if (page === "agenda") {
    contenu = <AgendaEquipe />;
  } else if (page === "statistik") {
    contenu = <Statistiques />;
  } else {
    contenu = <Administration />;
  }

  return (
    <LangueContexte.Provider value={langue}>
      <SessionContexte.Provider value={session}>
        <div className="app">
          <header className="entete">
            <span className="marque">{t.marque}</span>
            <nav>
              {lien("patient", t.navPatient)}
              {lien("arzt", session ? t.navCas : t.navArzt)}
              {session && lien("agenda", t.navAgenda)}
              {session && lien("statistik", t.navStats)}
              {session?.utilisateur.role === "admin" && lien("admin", t.navAdmin)}
            </nav>
            {session && (
              <span className="utilisateur">
                {session.utilisateur.nom}
                <button className="lien" onClick={() => void seDeconnecter()}>
                  {t.deconnexion}
                </button>
              </span>
            )}
            <div className="langues" role="group" aria-label={t.choixLangue}>
              {LANGUES.map((l) => (
                <button
                  key={l}
                  className={l === langue ? "actif" : ""}
                  aria-pressed={l === langue}
                  onClick={() => setLangue(l)}
                >
                  {l.toUpperCase()}
                </button>
              ))}
            </div>
            {/* Toujours visible : le patient ne doit jamais chercher le numéro d'urgence */}
            <a className="bouton-144" href="tel:144">
              {t.boutonUrgence}
            </a>
          </header>
          <main>{contenu}</main>
        </div>
      </SessionContexte.Provider>
    </LangueContexte.Provider>
  );
}
