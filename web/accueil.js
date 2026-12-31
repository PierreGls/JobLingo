// Suivi de la dernière actualisation : conservé quand la page est redessinée.
const journalActu = new Map();
let erreurActu = "";
let actualisationEnCours = false;
let annulationDemandee = false;
const ICONES_ACTU = {ok:"✓", manque:"–", erreur:"✕"};
const REGLE_WEEKEND = "Le week-end ne casse pas la série";
const NOMS_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];

function afficherJournalActu() {
  const liste = document.getElementById("journal-actu"), erreur = document.getElementById("erreur-actu");
  if (erreur) erreur.textContent = erreurActu;
  if (!liste) return;
  // Seul ce qui change est réécrit : la zone aria-live n'annonce pas tout le journal à chaque étape.
  const anciennes = new Map([...liste.children].map(li => [li.dataset.etape, li]));
  for (const [cle, e] of journalActu) {
    let li = anciennes.get(String(cle));
    anciennes.delete(String(cle));
    if (!li) {
      li = el("li", {"data-etape":cle}, el("span", {className:"icone-etape"}),
        el("span", {className:"libelle-etape"}), el("span", {className:"detail-etape doux"}));
      liste.append(li);
    }
    li.className = "etape " + e.etat;
    [ICONES_ACTU[e.etat] || "", e.libelle, e.detail || ""].forEach((texte, i) => {
      if (li.children[i].textContent !== String(texte)) li.children[i].textContent = texte;
    });
  }
  anciennes.forEach(li => li.remove());
  liste.scrollTop = liste.scrollHeight;
}

// Page d'accueil : série, bouton d'actualisation, sources, compteurs et relances.
PAGES.accueil = {
  afficher(racine) {
    const offres = etat.offres;
    // La page est reconstruite : le focus clavier revient au même rang (ou au dernier s'il n'y en a plus autant).
    const redessiner = () => {
      if (page !== "accueil") return;
      const cibles = () => [...racine.querySelectorAll("a,button,[tabindex]")];
      const rang = cibles().indexOf(document.activeElement);
      racine.replaceChildren(); PAGES.accueil.afficher(racine);
      if (rang >= 0) cibles()[Math.min(rang, cibles().length - 1)]?.focus();
    };
    const tuile = (nombre, libelle, lien) => el("a", {className:"tuile", href:lien},
      el("b", {textContent:nombre}), el("span", {textContent:libelle}));
    const rond = el("span", {className:"rond", "aria-hidden":"true"});
    const libelleEnCours = () => annulationDemandee ? "Annulation…" : "Annuler";
    const libelleBouton = el("span", {textContent: actualisationEnCours ? libelleEnCours() : "Actualiser"});
    const bouton = el("button", {className:"principal grand lire" + (actualisationEnCours ? " occupe" : ""), "aria-disabled":annulationDemandee, onclick: async () => {
      if (annulationDemandee) return;
      if (actualisationEnCours) {
        annulationDemandee = true;
        bouton.setAttribute("aria-disabled", "true"); libelleBouton.textContent = libelleEnCours();
        // En cas d'échec, appel() affiche le message et le bouton redevient « Annuler ».
        try { await appel("/api/actualiser/annuler", {}); }
        catch { annulationDemandee = false; redessiner(); }
        return;
      }
      actualisationEnCours = true; journalActu.clear(); erreurActu = "";
      bouton.classList.add("occupe"); libelleBouton.textContent = libelleEnCours();
      afficherJournalActu();
      let annulee = false;
      try {
        await fluxEvenements("/api/actualiser", {}, e => {
          if (e.erreur) erreurActu = e.erreur;
          else if (e.fin) { etat = e.fin; annulee = !!e.annule; }
          else journalActu.set(e.etape, e);
          afficherJournalActu();
        });
      } catch (err) { erreurActu = err.message; }
      actualisationEnCours = annulationDemandee = false;
      bouton.setAttribute("aria-disabled", "false");
      if (annulee) journalActu.clear();
      if (page === "accueil") { redessiner(); afficherJournalActu(); }
      if (!erreurActu) informer(annulee ? "Recherche annulée : offres inchangées" : "Offres actualisées");
    }}, rond, libelleBouton);
    const serie = etat.serie;
    // Chaque jour porte un texte pour les lecteurs d'écran ; les jours du week-end ont en plus une bulle (focus ou toucher).
    const semaine = el("div", {className:"semaine", role:"list", "aria-label":"Semaine en cours"}, serie.semaine.map((j, i) =>
      el("div", {role:"listitem", className:"jour" + (j.fait ? " fait" : "") + (j.aujourdhui ? " auj" : "") + (j.weekend ? " weekend" : ""),
          ...(j.weekend && {title:REGLE_WEEKEND, tabIndex:0, onkeydown: e => { if (e.key === "Escape") e.currentTarget.blur(); }})},
        el("span", {className:"pastille", textContent: j.fait ? "✓" : "", "aria-hidden":"true"}),
        el("span", {textContent:j.lettre, "aria-hidden":"true"}),
        el("span", {className:"sr-only", textContent:NOMS_JOURS[i] + (j.aujourdhui ? " (aujourd'hui)" : "") + " : "
          + (j.fait ? "fait" : "non fait") + (j.weekend ? ", le week-end ne casse pas la série" : "")}),
        j.weekend && el("span", {className:"info", textContent:REGLE_WEEKEND, "aria-hidden":"true"}))));
    queueMicrotask(afficherJournalActu);
    racine.append(el("div", {className:"accueil"},
      el("section", {className:"serie-bloc", title: serie.aujourdhui ? "Série validée aujourd'hui" : "Actualisez aujourd'hui pour continuer votre série"},
        el("h1", {className:"serie-titre"},
          el("span", {className:"flamme" + (serie.aujourdhui ? " faite" : ""), textContent:"🔥", "aria-hidden":"true"}),
          serie.jours + (serie.jours > 1 ? " jours d'affilée" : " jour d'affilée")),
        semaine),
      el("section", {className:"action"},
        bouton,
        el("p", {className:"doux", textContent: etat.date ? "Dernière actualisation le " + dateHeure(etat.date) : "Aucune actualisation pour l'instant."}),
        el("p", {className:"erreur-ajout", id:"erreur-actu", role:"alert"}),
        el("ul", {className:"suivi-lecture journal-actu", id:"journal-actu", "aria-live":"polite"})),
      el("div", {className:"rangee sources"},
        etat.sources.map(s => el("span", {className:s.ok ? "" : "ko", textContent:s.nom + " : " + s.message}))),
      el("div", {className:"tuiles"},
        tuile(offres.filter(o => !o.statut).length, "offres à trier", "#/offres"),
        tuile(offres.filter(o => o.nouveau).length, "nouvelles à la dernière actualisation", "#/offres"),
        tuile(etat.stats.postulees, "candidatures envoyées", "#/offres/postule")),
      el("section", {className:"relances"},
        el("h2", {textContent:"À relancer"}),
        etat.relances.length
          ? el("ul", {className:"liste"}, etat.relances.map(r => el("li", {},
              el("span", {textContent:[r.intitule, r.entreprise].filter(x => x).join(" · ") + ` (postulé il y a ${r.jours} jours)`}),
              el("button", {textContent:"Marquer relancée", onclick: async () => {
                if (await agir("/api/suivi", {id:r.id, statut:"relance"})) { redessiner(); informer("Marquée relancée"); }
              }}))))
          : el("p", {className:"doux", textContent:`Rien à relancer. Une candidature apparaît ici ${etat.profil.relance_jours} jours après l'envoi.`}))));
  },
};
