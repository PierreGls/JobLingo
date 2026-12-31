// Page Statistiques : compteurs, deux courbes (voir courbes.js) et compétences les plus demandées.
PAGES.stats = {
  afficher(racine) {
    const s = etat.stats;
    const tuile = (nombre, libelle) => el("div", {className:"tuile"}, el("b", {textContent:nombre}), el("span", {textContent:libelle}));
    const barre = (parts, max) => el("div", {className:"barre"}, parts.filter(p => p.n).map(p => {
      const i = el("i", {className:p.classe || "", title:p.titre});
      i.style.width = (100 * p.n / max) + "%";
      return i;
    }));
    const pastille = (couleur, nom) => { const i = el("i"); i.style.background = couleur; return el("span", {}, i, nom); };
    const maxC = Math.max(1, ...s.competences.map(c => c.nombre));
    const tableau = (titres, lignes) => el("details", {}, el("summary", {textContent:"Voir le tableau"}), el("table", {},
      el("tr", {}, titres.map(t => el("th", {textContent:t}))),
      lignes.map(l => el("tr", {}, l.map(v => el("td", {textContent:v}))))));
    const jourMois = d => new Date(d).toLocaleDateString("fr-FR", {day:"2-digit", month:"2-digit"});
    const h = s.historique;
    racine.append(el("h1", {textContent:"Statistiques"}),
      el("div", {className:"tuiles"},
        tuile(s.postulees, "candidatures envoyées"),
        tuile(s.relancees, "dont relancées"),
        tuile(s.offres_courantes, "offres en cours"),
        tuile(s.salaire ? euros(s.salaire) : "—", s.salaire
          ? `salaire moyen, indiqué par ${s.salaires_connus} annonce(s) sur ${s.offres_courantes}`
          : "salaire moyen : aucune annonce ne l'indique")),
      el("section", {}, el("h2", {textContent:"Offres retenues par actualisation"}),
        el("div", {className:"legende"}, pastille("var(--serie1)", "Adzuna"), pastille("var(--serie2)", "Jooble")),
        courbe({
          libelles: h.map(x => jourMois(x.date)),
          series: [{nom:"Adzuna", couleur:"var(--serie1)", valeurs:h.map(x => x.sources.Adzuna)},
                   {nom:"Jooble", couleur:"var(--serie2)", valeurs:h.map(x => x.sources.Jooble)}],
          description: "Courbes du nombre d'offres retenues par actualisation, pour Adzuna et Jooble",
          vide: "Pas encore de données : la courbe se remplit à chaque actualisation."}),
        h.length > 0 && tableau(["Date", "Adzuna", "Jooble", "Total", "Nouvelles"],
          [...h].reverse().map(x => [dateHeure(x.date), x.sources.Adzuna, x.sources.Jooble, x.total, x.nouvelles]))),
      el("section", {}, el("h2", {textContent:"Candidatures envoyées par semaine"}),
        courbe({
          libelles: s.semaines.map(x => jourMois(x.debut)),
          series: [{nom:"Candidatures", couleur:"var(--serie1)", valeurs:s.semaines.map(x => x.nombre)}],
          description: "Courbe des candidatures envoyées sur les huit dernières semaines",
          vide: "Aucune candidature sur les 8 dernières semaines."}),
        tableau(["Semaine du", "Candidatures"], s.semaines.map(x => [jourMois(x.debut), x.nombre]).reverse())),
      el("section", {}, el("h2", {textContent:"Compétences les plus demandées dans les offres en cours"}),
        s.competences.length
          ? el("div", {className:"graphe"}, s.competences.map(c => [
              el("span", {textContent:c.nom}),
              barre([{n:c.nombre, titre:`${c.nombre} offre(s)`}], maxC),
              el("span", {}, c.nombre + " ", etiquette(c.acquise ? "✓ acquise" : "manque", c.acquise ? "oui" : "non"))]))
          : el("p", {className:"doux", textContent:"Aucune compétence reconnue dans les offres en cours."})));
  },
};
