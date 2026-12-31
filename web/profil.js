// Une ligne modifiable : nom, poids de 1 à 10, compétence principale.
function ligneCompetence(nom = "", poids = 5, coeur = false) {
  const ligne = el("div", {className:"comp"},
    el("input", {value:nom.trim(), "aria-label":"Compétence", placeholder:"Compétence"}),
    el("input", {type:"number", min:1, max:10, value:poids, "aria-label":"Poids"}),
    el("label", {title:"Compétence principale"}, el("input", {type:"checkbox", checked:coeur, "aria-label":"Compétence principale"}), " ❤️"),
    el("button", {type:"button", textContent:"Retirer", onclick:() => { ligne.remove(); informer("Retirée : pensez à enregistrer"); }}));
  ligne.dataset.nom = nom;  // conserve les espaces voulus (« ar  »)
  return ligne;
}

function sectionCompetences() {
  const lignes = el("div", {}, Object.entries(etat.profil.competences).map(([n, p]) => ligneCompetence(n, p, etat.profil.coeur.includes(n))));
  const enregistrer = async () => {
    const competences = {}, coeur = [];
    for (const l of lignes.children) {
      const [n, p, c] = l.querySelectorAll("input");
      const nom = n.value === l.dataset.nom.trim() ? l.dataset.nom : n.value.trim();
      if (!nom) continue;
      competences[nom] = +p.value;
      if (c.checked) coeur.push(nom);
    }
    if (await agir("/api/competences", {competences, coeur})) informer("Compétences enregistrées");
  };
  const details = el("details", {}, el("summary", {textContent:`Voir et modifier (${lignes.children.length})`}),
    el("p", {className:"doux", textContent:"Poids de 1 à 10. ❤️ = compétence principale : sans aucune d'elles, une offre plafonne à 75 %."}),
    lignes,
    el("div", {className:"rangee"},
      el("button", {textContent:"Ajouter une compétence", onclick:() => { lignes.append(ligneCompetence()); lignes.lastChild.querySelector("input").focus(); }}),
      el("button", {className:"principal", textContent:"Enregistrer les compétences", onclick:enregistrer})));
  return {
    ajouter(nom) { lignes.append(ligneCompetence(nom)); details.open = true; },
    element: el("section", {}, el("h2", {textContent:"Mes compétences"}), details),
  };
}

// Dépôt du CV et ajout des compétences qu'il cite.
function sectionCV(competences) {
  const contenu = el("div");
  const dessiner = () => {
    const fichier = el("input", {type:"file", accept:"application/pdf", "aria-label":"Déposer un CV au format PDF"});
    const propositions = el("div");
    fichier.onchange = async () => {
      if (fichier.files[0] && await agir("/api/cv", fichier.files[0], "application/pdf")) { informer("CV enregistré"); dessiner(); }
    };
    const analyser = async () => {
      let r;
      try { r = await appel("/api/cv/analyser", {}); } catch { return; }
      const cases = r.propositions.map(n => el("input", {type:"checkbox", value:n}));
      propositions.replaceChildren(r.propositions.length
        ? el("div", {},
            el("p", {textContent:"Trouvées dans votre CV et absentes de vos compétences :"}),
            el("div", {className:"rangee"}, cases.map(c => el("label", {}, c, " " + c.value))),
            el("div", {className:"rangee"}, el("button", {textContent:"Ajouter la sélection", onclick:() => {
              const choisies = cases.filter(c => c.checked);
              choisies.forEach(c => competences.ajouter(c.value));
              propositions.replaceChildren();
              informer(`${choisies.length} ajoutée(s) : réglez les poids puis enregistrez`);
            }})))
        : el("p", {className:"doux", textContent:"Aucune nouvelle compétence reconnue dans ce CV."}));
    };
    contenu.replaceChildren(
      el("p", {className:"doux", textContent:etat.profil.cv ? "CV enregistré le " + etat.profil.cv + ". Il reste sur ce PC." : "Aucun CV. Le fichier restera sur ce PC."}),
      el("div", {className:"rangee"}, fichier,
        etat.profil.cv && el("a", {href:"/cv", target:"_blank", textContent:"Ouvrir le CV"}),
        etat.profil.cv && el("button", {textContent:"Chercher des compétences", onclick:analyser}),
        etat.profil.cv && el("button", {textContent:"Supprimer le CV", onclick: async () => {
          if (confirm("Supprimer le CV enregistré dans l'application ?") && await agir("/api/cv/supprimer", {})) dessiner();
        }})),
      propositions);
  };
  dessiner();
  return el("section", {}, el("h2", {textContent:"Mon CV"}), contenu);
}

// Valeurs par défaut de la conservation des annonces (identiques à celles du serveur).
const CONSERVATION_MAX_DEFAUT = 300;   // annonces
const CONSERVATION_MOIS_DEFAUT = 3;    // mois

// Formulaire de recherche, filtres et critères du match, enregistré en une fois.
function sectionReglages() {
  const p = etat.profil;
  const input = (value, props = {}) => el("input", {type:"text", ...props, value});
  const nombre = (value, min, max) => el("input", {type:"number", min, max, value, required:true});
  const zone = lignes => el("textarea", {rows:8, value:lignes.join("\n")});
  const ville = input(p.ville, {required:true}), rayon = nombre(p.rayon_km, 1, 200), jours = nombre(p.jours, 1, 60), relance = nombre(p.relance_jours, 1, 90);
  const salaire = nombre(p.salaire_minimum ?? 0, 0, 1000000);
  salaire.step = 1000;
  const annees = nombre(p.annees_experience ?? 0, 0, 60);
  const niveaux = {bac:"Bac", licence:"Licence", master:"Master", doctorat:"Doctorat"};
  const niveau = el("select", {}, Object.entries(niveaux).map(([v, t]) => el("option", {value:v, textContent:t})));
  niveau.value = p.niveau_formation ?? "bac";
  const liste = (valeur, proposees, unite) => {
    const s = el("select", {}, [...new Set([...proposees, valeur])].sort((a, b) => a - b)
      .map(v => el("option", {value:v, textContent:v + unite})));
    s.value = valeur;
    return s;
  };
  const garde = liste(p.conservation_max ?? CONSERVATION_MAX_DEFAUT, [100, 300, 500], " annonces");
  const mois = liste(p.conservation_mois ?? CONSERVATION_MOIS_DEFAUT, [1, 3, 5], " mois");
  const remote = el("input", {type:"checkbox", checked:p.teletravail});
  const informatique = el("input", {type:"checkbox", checked:p.categorie_informatique});
  const requetes = zone(p.requetes), exclus = zone(p.exclus), titres = zone(p.titres ?? []);
  const masquees = el("p", {className:"doux"});
  const compterMasquees = () => {
    const n = etat.profil.masquees_par_titre;
    masquees.textContent = n ? `Ce filtre masque actuellement ${n} annonce(s) conservée(s).` : "Ce filtre ne masque actuellement aucune annonce.";
  };
  compterMasquees();
  const formulaire = el("form", {},
    el("section", {}, el("h2", {textContent:"Recherche"}),
      el("div", {className:"champs"}, champ("Ville", ville), champ("Rayon en km", rayon),
        champ("Ancienneté maximale en jours", jours), champ("Relancer après (jours)", relance)),
      el("div", {className:"cases"},
        el("label", {}, remote, " Inclure le télétravail complet partout en France"),
        el("label", {}, informatique, " Rechercher dans la catégorie informatique")),
      el("div", {className:"champs"}, champ("Mots-clés cherchés (un par ligne)", requetes), champ("Mots qui écartent une offre (un par ligne)", exclus)),
      el("p", {className:"doux", textContent:"Ville, rayon et mots-clés s'appliquent à la prochaine actualisation. Chaque mot-clé consomme une requête Jooble, et le double avec le télétravail (même recherche, sans limite de distance). La catégorie informatique ajoute une recherche Adzuna."})),
    el("section", {}, el("h2", {textContent:"Filtre sur l'intitulé"}),
      el("div", {className:"champs"}, champ("Mots d'intitulé acceptés (un par ligne)", titres)),
      el("p", {className:"doux", textContent:"Une annonce n'est affichée que si son intitulé contient un de ces mots ou un de vos mots-clés cherchés. Videz la liste pour tout afficher. S'applique dès l'enregistrement."}),
      masquees),
    el("section", {}, el("h2", {textContent:"Salaire"}),
      el("div", {className:"champs"}, champ("Salaire minimum souhaité (par an, en €)", salaire)),
      el("p", {className:"doux", textContent:"Une offre dont le haut de fourchette atteint ce montant gagne 5 points de compatibilité, sinon elle en perd 5. Sans salaire dans l'annonce, rien ne change. À 0 €, le critère est désactivé. Les annonces déjà conservées en profitent après une nouvelle actualisation."})),
    el("section", {}, el("h2", {textContent:"Expérience et formation"}),
      el("div", {className:"champs"}, champ("Années d'expérience", annees), champ("Niveau de formation", niveau)),
      el("p", {className:"doux", textContent:"Quand une annonce demande un nombre d'années d'expérience ou un niveau de formation, vous gagnez 5 points de compatibilité si vous les atteignez, sinon vous en perdez 5. Sans exigence dans l'annonce, rien ne change."})),
    el("section", {}, el("h2", {textContent:"Conservation des annonces"}),
      el("div", {className:"champs"}, champ("Nombre maximum d'annonces", garde), champ("Durée maximale (mois)", mois)),
      el("p", {className:"doux"}, "Une annonce est supprimée quand elle a plus de cette durée, ou quand la limite est dépassée (les plus anciennes d'abord). "
        + "Les offres avec un statut ou une note ne sont jamais supprimées.")),
    el("div", {className:"rangee"}, el("button", {className:"principal", textContent:"Enregistrer la recherche"})));
  formulaire.onsubmit = async e => {
    e.preventDefault();
    const ok = await agir("/api/profil", {
      ville:ville.value, rayon_km:rayon.value, jours:jours.value, relance_jours:relance.value, salaire_minimum:salaire.value, annees_experience:annees.value, niveau_formation:niveau.value, conservation_max:garde.value, conservation_mois:mois.value, teletravail:remote.checked, categorie_informatique:informatique.checked,
      requetes:requetes.value.split("\n"), exclus:exclus.value.split("\n"), titres:titres.value.split("\n")});
    if (ok) { ville.value = etat.profil.ville; compterMasquees(); informer("Recherche enregistrée"); }
  };
  return formulaire;
}

// Barre de quota : bleue, ambre à partir de 80 %, rouge à 100 %.
function jaugeQuota(quota, etiquette) {
  const pct = quota.max ? Math.min(100, Math.round(100 * quota.utilise / quota.max)) : 100;
  const remplissage = el("div", {className:"jauge-remplie"});
  remplissage.style.width = pct + "%";
  remplissage.classList.add(pct >= 100 ? "plein" : pct >= 80 ? "presque" : "ok");
  return {pct, element: el("div", {className:"jauge-ligne"},
    el("div", {className:"jauge", role:"progressbar", "aria-label":etiquette, "aria-valuemin":0, "aria-valuemax":100, "aria-valuenow":pct}, remplissage),
    el("b", {textContent:pct + " %"}))};
}

function ligneQuota(nom, quota) {
  const {pct, element} = jaugeQuota(quota, `Quota ${nom} utilisé aujourd'hui`);
  const reste = Math.max(0, quota.max - quota.utilise);
  const etat_ = pct >= 100 ? `Quota atteint : ${nom} n'est plus interrogé jusqu'à demain.`
    : pct >= 80 ? `Presque atteint : il reste ${reste} requête(s).` : `Il reste ${reste} requête(s) avant la limite.`;
  return el("div", {className:"quota"},
    el("div", {className:"jauge-ligne"}, el("b", {className:"nom-quota", textContent:nom}), element.firstChild, element.lastChild),
    el("p", {className:"doux", textContent:`${quota.utilise} / ${quota.max} requêtes aujourd'hui. ${etat_}`}));
}

function sectionQuota() {
  return el("section", {}, el("h2", {textContent:"Quotas du jour"}),
    ligneQuota("Jooble", etat.quota), ligneQuota("Adzuna", etat.quota_adzuna),
    el("p", {className:"doux", textContent:"Ces jauges indiquent si une actualisation est encore possible. Elles sont remises à zéro chaque jour à minuit."}));
}

function sectionCache() {
  return el("section", {}, el("h2", {textContent:"Vider le cache"}),
    el("p", {className:"doux", textContent:"Efface toutes les annonces conservées. Les offres avec un statut ou une note, les statistiques et votre profil ne sont pas touchés. Les annonces effacées ne sont pas récupérables : seule une nouvelle actualisation peut en retrouver."}),
    el("div", {className:"rangee"}, el("button", {className:"danger", textContent:"Vider le cache", onclick: async () => {
      const sans = etat.offres.filter(o => !o.statut && !o.notes && !o.manuel).length;
      if (!confirm(`Effacer ${sans} annonce(s) conservée(s) sans statut ni note ? Cette action est définitive.`)) return;
      if (!await agir("/api/cache/vider", {})) return;
      informer("Cache vidé");
    }})));
}

PAGES.profil = {
  afficher(racine) {
    const competences = sectionCompetences();
    racine.append(el("h1", {textContent:"Mon profil"}), sectionCV(competences), competences.element, sectionReglages(), sectionCache(), sectionQuota());
  },
};
