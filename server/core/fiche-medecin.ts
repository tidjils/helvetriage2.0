// Fiche transmise au médecin : en données structurées (pour l'interface) et en texte.
import { type Dict, traduire } from "../donnees.js";
import { formatG, formater, texteValeur } from "../py.js";
import { lireIso } from "../temps.js";
import { libelleCreneau } from "./agenda.js";
import type { DossierPatient } from "./dossier.js";
import type { ResultatTriage } from "./triage.js";

const ICONES: Record<string, string> = { rouge: "🔴", orange: "🟠", jaune: "🟡", bleu: "🔵", non_classe: "⚪" };

const dateSuisse = (iso: string) => iso.split("-").reverse().join(".");

export function ficheDonnees(dossier: DossierPatient, triage: ResultatTriage, textes: Dict, langue: string,
  libellesSymptomes: Dict = {}) {
  const niveau = textes.niveaux[triage.niveau];
  return {
    niveau: triage.niveau,
    niveau_libelle: niveau.libelle as string,
    action: niveau.action as string,
    regles: triage.regles_declenchees.map((r) => ({
      description: traduire(r.description ?? r.id, langue),
      source: traduire(r.source ?? "", langue),
      a_valider: r.statut === "a_valider",
    })),
    symptomes: [...dossier.symptomes].map((s) => traduire(libellesSymptomes[s] ?? s, langue) as string).sort(),
    patient: {
      nom: dossier.nom, prenom: dossier.prenom,
      date_naissance: dossier.date_naissance ? dateSuisse(dossier.date_naissance) : null,
      email: dossier.email,
      telephone: dossier.telephone,
      age: dossier.age, sexe: dossier.sexe,
      localisation: dossier.localisation_texte,
      canton: dossier.canton,
      eligibilite: dossier.eligibilite,
      eligibilite_libelle: dossier.eligibilite === "resident" || dossier.eligibilite === "touriste"
        ? formater(textes.fiche[dossier.eligibilite], { canton: dossier.canton || "?" }) : null,
      motif: dossier.motif_texte, debut: dossier.debut,
      intensite: dossier.intensite, evolution: dossier.evolution,
      constantes: { ...dossier.constantes },
      antecedents: dossier.antecedents, traitements: dossier.traitements,
      allergies: dossier.allergies, grossesse: dossier.grossesse,
      remarques: dossier.remarques,
      rendez_vous: dossier.rendez_vous,
      // recalculé dans la langue de la fiche (« Do, 03.12. um 14:40 » / « Thu, 03.12. at 14:40 »)
      rendez_vous_libelle: dossier.rendez_vous && "creneau" in textes
        ? libelleCreneau(lireIso(dossier.rendez_vous), textes) : dossier.rendez_vous_libelle,
      carte_assurance: dossier.carte_assurance,
    },
    transcription: [...dossier.transcription],
  };
}

export function genererFiche(dossier: DossierPatient, triage: ResultatTriage, textes: Dict, langue: string,
  libellesSymptomes: Dict = {}): string {
  const d = ficheDonnees(dossier, triage, textes, langue, libellesSymptomes);
  const t = textes.fiche;
  const p = d.patient;
  const v = (x: unknown) => {
    const vide = x === null || x === undefined || x === ""
      || (typeof x === "object" && !Array.isArray(x) && Object.keys(x as object).length === 0);
    return vide ? t.non_renseigne : texteValeur(x);
  };
  const constantes = Object.entries(p.constantes).map(([k, val]) => `${k} = ${formatG(val)}`).join(", ");
  const regles = d.regles.map((r) => `  - ${r.description} (${r.source})`).join("\n") || `  - ${t.aucune}`;
  const nom = [p.nom, p.prenom].filter(Boolean).join(" ");

  return `${t.titre}
${ICONES[d.niveau] ?? ""} ${t.niveau} : ${d.niveau_libelle} -> ${d.action}
${t.regles} :
${regles}

${t.nom}       : ${v(nom)}
${t.date_naissance} : ${v(p.date_naissance)}
${t.email}      : ${v(p.email)}
${t.telephone}  : ${v(p.telephone)}
${t.patient}   : ${v(p.age)} ${t.ans}, ${v(p.sexe)}
${t.localisation} : ${v(p.localisation)}
${t.motif}     : ${v(p.motif)}
${t.symptomes} : ${v(d.symptomes.join(", "))}
${t.debut}     : ${v(p.debut)} | ${t.intensite} : ${v(p.intensite)}/10 | ${t.evolution} : ${v(p.evolution)}
${t.constantes} : ${v(constantes)}
${t.antecedents} : ${v(p.antecedents)}
${t.traitements} : ${v(p.traitements)}
${t.allergies}   : ${v(p.allergies)}
${t.remarques}   : ${v(p.remarques)}
${t.rendez_vous}  : ${v(p.rendez_vous_libelle)}
${t.carte_assurance} : ${v(p.carte_assurance)}

${t.pied}
`;
}
