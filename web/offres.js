const STATUTS = {interessante:"Intéressante", postule:"Postulé", relance:"Relancée", ignoree:"Ignorée"};
const ONGLETS = {"":"Offres", interessante:"Intéressantes", postule:"Postulé", relance:"Relancées", ignoree:"Ignorées"};
const filtres = {q:"", min:0, tri:"score", remote:false};
let onglet = "";

const dansOnglet = (o, v) => o.statut === v;

function ligneCalcul(libelle, valeur, classe = "") {
  return el("li", {className:classe}, el("span", {textContent:libelle}), el("b", {textContent:valeur}));
}

// Barre du match : un segment par origine des points, et un repère sur le score final.
function jaugeMatch(d) {
  const g = d.segments;
  const seg = (classe, pts, nom) => pts > 0 && el("div", {className:"seg " + classe, title:`${nom} : ${Math.round(pts * 10) / 10} points`, style:`width:${pts}%`});
  const piste = el("div", {className:"piste"},
    seg("requises", g.requises, "Compétences requises"), seg("appreciees", g.appreciees, "Compétences appréciées"), seg("bonus", g.bonus, "Bonus (salaire, expérience, formation)"),
    seg("malus", g.malus, "Malus (salaire, expérience, formation)"));
  const repere = el("div", {className:"repere", style:`left:${d.final}%`});
  const legende = [["requises", "Compétences requises", g.requises], ["appreciees", "Compétences appréciées", g.appreciees],
    ["bonus", "Bonus (salaire, expérience, formation)", g.bonus], ["malus", "Malus (salaire, expérience, formation)", g.malus]]
    .filter(([, , v]) => v > 0)
    .map(([c, n, v]) => el("span", {className:"leg"}, el("i", {className:"seg " + c}), n,
      el("span", {className:"sr-only", textContent:` : ${Math.round(v * 10) / 10} points`})));
  return el("div", {className:"jauge-match"},
    el("div", {className:"grand-pct"}, el("span", {className:"sr-only", textContent:"Match : "}), d.final + " %"),
    el("div", {className:"rail", "aria-hidden":"true"}, piste, repere),
    el("div", {className:"legende"}, legende));
}

// Fenêtre qui refait le calcul du score étape par étape (les règles sont dans offres.py, fonction score).
function detailMatch(o) {
  const d = o.detail;
  const boite = el("dialog", {className:"detail", "aria-label":"Détail du match"});
  const fermer = () => { boite.close(); boite.remove(); };
  const croix = el("button", {className:"croix", type:"button", "aria-label":"Fermer", title:"Fermer", textContent:"✕", onclick:fermer});
  const corps = [croix, el("h2", {textContent:o.intitule})];
  if (!d.evalue) {
    corps.push(el("p", {textContent:"Aucune compétence de votre profil ni technologie connue n'a été reconnue dans cette annonce : il n'y a donc pas de pourcentage. Le salaire, l'expérience et la formation seuls n'en créent pas."}));
  } else {
    const fmt = n => String(n).replace(".", ",");
    const etapes = [
      ligneCalcul(`Total des poids de vos compétences trouvées (poids ÷ 10)`, fmt(d.acquis)),
      ligneCalcul(`Pénalité : ${d.manquantes.length} technologie(s) manquante(s) × 0,4`, "− " + fmt(d.penalite)),
      ligneCalcul(`Base : acquis ÷ (acquis + pénalité)`, d.base + " %")];
    if (d.unique) etapes.push(ligneCalcul("Une seule compétence citée : estimation moins fiable", "× 0,8"));
    if (!d.coeur) etapes.push(ligneCalcul("Aucune compétence cœur trouvée : plafond", d.plafonne ? "limité à 75 %" : "plafond 75 % (non atteint)"));
    if (d.salaire) etapes.push(ligneCalcul(
      `Salaire : ${euros(d.salaire.propose)} (haut de fourchette) ${d.salaire.points > 0 ? "≥" : "<"} minimum ${euros(d.salaire.minimum)}`,
      (d.salaire.points > 0 ? "+" : "−") + " 5 points"));
    const NIV = {bac:"Bac", licence:"Licence", master:"Master", doctorat:"Doctorat"};
    const signe = c => (c.points > 0 ? "+" : "−") + " 5 points";
    if (d.experience) etapes.push(ligneCalcul(
      `Expérience : l'annonce demande ${d.experience.requis} an(s), vous en avez ${d.experience.vous}`, signe(d.experience)));
    if (d.formation) etapes.push(ligneCalcul(
      `Formation : l'annonce demande ${NIV[d.formation.requis]}, vous avez ${NIV[d.formation.vous]}`, signe(d.formation)));
    etapes.push(ligneCalcul("Résultat (entre 0 et 100)", d.final + " %", "total"));
    corps.push(
      jaugeMatch(d),
      el("h3", {textContent:`Compétences validées (${d.competences.length})`}),
      d.competences.length
        ? el("div", {}, d.competences.map(c => etiquette(`✓ ${c.nom} · poids ${c.poids}${c.coeur ? " · requise" : ""}`, "oui")))
        : el("p", {className:"doux", textContent:"Aucune."}),
      el("h3", {textContent:`Compétences non validées (${d.manquantes.length})`}),
      d.manquantes.length
        ? el("div", {}, d.manquantes.map(c => etiquette("manque : " + c, "non")))
        : el("p", {className:"doux", textContent:"Aucune : l'annonce ne demande rien que vous n'ayez pas."}),
      el("h3", {textContent:"Détail du calcul"}), el("ul", {className:"calcul"}, etapes));
  }
  boite.append(...corps);
  boite.addEventListener("click", e => { if (e.target === boite) fermer(); });  // clic en dehors
  boite.addEventListener("close", () => boite.remove());                          // Échap
  document.body.append(boite);
  boite.showModal();
}

// Une offre de la liste, avec son statut et ses notes, enregistrés dès qu'on les change.
function carte(o) {
  const lieu = [o.lieu, o.distance === null ? "" : o.distance + " km"].filter(x => x).join(", ");
  const lien = /^https?:\/\//i.test(o.lien) && el("a", {className:"voir", href:o.lien, target:"_blank", rel:"noopener noreferrer", textContent:"Voir l'annonce"});
  const statut = el("select", {"aria-label":"Statut de " + o.intitule, "data-id":o.id},
    el("option", {value:"", textContent:"Sans statut"}),
    Object.entries(STATUTS).map(([v, t]) => el("option", {value:v, textContent:t})));
  statut.value = o.statut;
  statut.onchange = () => changerStatut(statut);
  const notes = el("input", {type:"text", className:"note", value:o.notes.replace(/\s*\n\s*/g, " "), maxLength:5000, "aria-label":"Notes sur " + o.intitule, placeholder:"Notes..."});
  notes.onchange = async () => { if (await agir("/api/suivi", {id:o.id, notes:notes.value})) informer("Note enregistrée"); };
  const contact = [o.contact_nom, o.mail, o.tel].filter(x => x).join(" · ");
  const dates = [o.date_postule && "Postulé le " + jourCourt(o.date_postule), o.date_relance && "Relancé le " + jourCourt(o.date_relance)]
    .filter(x => x).join(" · ");
  return el("article", {className:"offre"},
    el("button", {className:"pct", type:"button", title:"Voir le détail du calcul", onclick:() => detailMatch(o)},
      o.score === null ? "?" : o.score + " %",
      el("small", {textContent:o.score === null ? "non évalué" : "match"})),
    el("div", {},
      el("h2", {textContent:o.intitule}),
      el("div", {className:"doux", textContent:[o.entreprise, o.contrat, lieu].filter(x => x).join(" · ")}),
      el("div", {className:"doux", textContent:[jourCourt(o.date), o.source, o.salaire && euros(o.salaire), o.experience_requise && `${o.experience_requise} ${o.experience_requise > 1 ? "ans" : "an"} d'expérience`].filter(x => x).join(" · ")}),
      el("div", {},
        o.nouveau && etiquette("Nouveau", "neuf"),
        !o.manuel && Date.now() - new Date(o.date) < 72 * 36e5 && etiquette("Moins de 72 h", "neuf"),
        o.teletravail && etiquette("Télétravail complet", "neuf"),
        o.expiree && etiquette("Absente de la dernière recherche")),
      el("div", {},
        o.competences.map(c => etiquette("✓ " + c, "oui")),
        o.manquantes.map(c => etiquette("manque : " + c, "non"))),
      contact && el("div", {textContent:contact}),
      dates && el("div", {textContent:dates}),
      el("div", {className:"rangee"}, statut,
        // À droite du cadre ; « Voir l'annonce » au-dessus de « Supprimer » quand les deux existent.
        el("div", {className:"boutons"}, lien,
          (o.manuel || o.statut === "ignoree") && el("button", {className:"supprimer", textContent:"Supprimer", onclick:() => supprimer(o)}))),
      notes));
}

async function supprimer(o) {
  if (!confirm(`Supprimer définitivement « ${o.intitule} » ?` + (o.notes ? " Sa note sera perdue." : "") + (o.manuel ? "" : " Elle ne reviendra pas aux prochaines actualisations."))) return;
  const rang = [...$("liste").querySelectorAll("article")].findIndex(a => a.querySelector("h2").textContent === o.intitule);
  if (!await agir("/api/supprimer", {id:o.id}) || page !== "offres") return;
  informer("Offre supprimée");
  lister();
  const l = [...$("liste").querySelectorAll("select")];
  (l[Math.min(rang, l.length - 1)] || $("onglets").querySelector("[aria-current]"))?.focus();
}

async function viderIgnorees() {
  const ignorees = etat.offres.filter(o => o.statut === "ignoree");
  const notees = ignorees.filter(o => o.notes).length;
  if (!confirm(`Supprimer définitivement les ${ignorees.length} offre(s) ignorée(s) ?`
    + (notees ? ` Les notes de ${notees} d'entre elles seront perdues.` : "") + " Cette action est définitive.")) return;
  if (!await agir("/api/ignorees/vider", {}) || page !== "offres") return;
  informer("Offres ignorées supprimées");
  lister();
  $("onglets").querySelector("[aria-current]")?.focus();
}

// La liste est reconstruite : on rend le focus à la même offre, ou à la suivante si elle change d'onglet.
async function changerStatut(select) {
  const id = select.dataset.id;
  const selects = () => [...$("liste").querySelectorAll("select")];
  const rang = selects().indexOf(select);
  if (!await agir("/api/suivi", {id, statut:select.value}) || page !== "offres") return;
  const ailleurs = document.activeElement !== document.body && document.activeElement !== select;
  informer(select.value ? "Déplacée dans « " + ONGLETS[select.value] + " »" : "Statut retiré");
  lister();
  if (ailleurs) return;
  const l = selects();
  (l.find(x => x.dataset.id === id) || l[Math.min(rang, l.length - 1)] || $("onglets").querySelector("[aria-current]"))?.focus();
}

// Reconstruit les onglets et la liste selon l'onglet, les filtres et le tri.
function lister() {
  if (page !== "offres") return;
  $("onglets").replaceChildren(...Object.entries(ONGLETS).map(([v, t]) => {
    const a = el("a", {href:"#/offres" + (v ? "/" + v : ""), textContent:`${t} (${etat.offres.filter(o => dansOnglet(o, v)).length})`});
    if (v === onglet) a.setAttribute("aria-current", "page");
    return a;
  }));
  // Seulement dans « Ignorées », et porte sur toutes les offres ignorées, quels que soient les filtres.
  $("vider-ignorees").hidden = onglet !== "ignoree" || !etat.offres.some(o => dansOnglet(o, "ignoree"));
  const q = filtres.q.toLowerCase();
  const l = etat.offres.filter(o => dansOnglet(o, onglet) &&
    (!filtres.min || o.score >= filtres.min) && (!filtres.remote || o.teletravail) &&
    (o.intitule + " " + o.entreprise + " " + o.lieu).toLowerCase().includes(q));
  if (filtres.tri === "date") l.sort((a, b) => new Date(b.date) - new Date(a.date));
  else l.sort((a, b) => (b.score ?? 20) - (a.score ?? 20));  // « ? » passe devant les offres sans rapport
  $("nombre").textContent = l.length + (l.length > 1 ? " offres affichées" : " offre affichée");
  $("liste").replaceChildren(...l.map(carte));
  if (!l.length) $("liste").append(el("p", {className:"doux", textContent:
    etat.offres.length ? "Aucune offre dans cet onglet avec ces filtres." : "Lancez une actualisation depuis l'accueil, ou ajoutez une offre."}));
}

// Lit une annonce en direct : le serveur envoie une ligne JSON par étape (voir imports.etapes_lecture).
const lireEnDirect = (url, surEvenement) => fluxEvenements("/api/lien", {url}, surEvenement);

const ICONES_ETAPE = {ok:"✓", manque:"–", erreur:"✕"};

// Bouton « Ajouter une offre » et sa fenêtre : saisie à la main ou pré-remplie depuis un lien.
function panneauAjout() {
  const texte = (props = {}) => el("input", {type:"text", ...props});
  const f = {lien:texte({type:"url", placeholder:"https://…"}), lienAnnonce:texte({type:"url", placeholder:"https://… (conservé avec l'offre)"}), intitule:texte({required:true, placeholder:"Ex. Technicien de maintenance"}), entreprise:texte({placeholder:"Nom de l'entreprise"}), lieu:texte({placeholder:"Ville"}),
    contrat:texte({placeholder:"CDI, CDD…"}), salaire:texte({placeholder:"ex. 38000"}),
    description:el("textarea", {rows:5, placeholder:"Collez ici le texte de l'annonce : compétences, expérience, formation…"}),
    notes:texte({placeholder:"Notes..."}),
    statut:el("select", {},
      el("option", {value:"interessante", textContent:"Intéressante"}), el("option", {value:"postule", textContent:"Postulé"}),
      el("option", {value:"relance", textContent:"Relancée"}), el("option", {value:"", textContent:"Sans statut"}))};
  const avis = el("p", {className:"doux", role:"status"});
  const erreurAjout = el("p", {className:"erreur-ajout", role:"alert"});
  const suivi = el("ul", {className:"suivi-lecture", "aria-live":"polite"});
  const lignesEtapes = {};
  const montrerEtape = e => {
    let li = lignesEtapes[e.etape];
    if (!li) { li = lignesEtapes[e.etape] = el("li", {}, el("span", {className:"icone-etape"}), el("span", {className:"libelle-etape"}), el("span", {className:"detail-etape doux"})); suivi.append(li); }
    li.className = "etape " + e.etat;
    const [icone, libelle, detail] = li.children;
    icone.textContent = ICONES_ETAPE[e.etat] || "";
    libelle.textContent = e.libelle; detail.textContent = e.etat === "erreur" ? "" : e.detail || "";  // l'explication de l'erreur est affichée en dessous
  };
  const lire = el("button", {type:"button", className:"lire", onclick: async () => {
    if (!f.lien.value.trim()) return f.lien.focus();
    lire.disabled = true; lire.classList.add("occupe");
    avis.textContent = ""; erreurAjout.textContent = ""; suivi.replaceChildren(); for (const k in lignesEtapes) delete lignesEtapes[k];
    let resultat = null;
    try {
      await lireEnDirect(f.lien.value.trim(), e => {
        if (e.erreur) erreurAjout.textContent = e.erreur;
        else if (e.fin) resultat = e.fin;
        else montrerEtape(e);
      });
      if (resultat) {
        for (const k of ["intitule", "entreprise", "lieu", "contrat", "salaire", "description"]) f[k].value = resultat[k];
        f.lienAnnonce.value = f.lien.value.trim();
        avis.textContent = resultat.complet ? "Vérifiez les champs, puis enregistrez."
          : "Lecture partielle : vérifiez le titre et collez le texte complet de l'annonce.";
      } else if (!erreurAjout.textContent) {
        erreurAjout.textContent = "La lecture s'est interrompue avant la fin.";
      }
    } catch (e) { erreurAjout.textContent = e.message; }
    lire.disabled = false; lire.classList.remove("occupe");
  }}, el("span", {className:"rond", "aria-hidden":"true"}), " Lire l'annonce");
  const boite = el("dialog", {className:"detail ajout", "aria-label":"Ajouter une offre"});
  const fermer = () => { boite.close(); boite.remove(); };
  const formulaire = el("form", {},
    el("button", {className:"croix", type:"button", "aria-label":"Fermer", title:"Fermer", textContent:"✕", onclick:fermer}),
    el("h2", {textContent:"Ajouter une offre"}),
    el("p", {className:"doux", textContent:"Collez un lien pour pré-remplir les champs, ou saisissez l'offre à la main."}),
    el("section", {className:"bloc-lien"},
      el("div", {className:"rangee"}, champ("Lien de l'annonce", f.lien), lire), suivi, avis, erreurAjout),
    el("div", {className:"separateur", role:"separator"}, el("span", {textContent:"ou à la main"})),
    el("div", {className:"champs"}, champ("Poste (obligatoire)", f.intitule), champ("Entreprise", f.entreprise), champ("Lieu", f.lieu),
      champ("Contrat", f.contrat), champ("Salaire annuel", f.salaire), champ("Statut", f.statut)),
    champ("Lien de l'annonce", f.lienAnnonce),
    champ("Texte de l'annonce (sert au calcul du match)", f.description),
    champ("Notes", f.notes),
    el("div", {className:"actions-ajout"},
      el("button", {type:"button", textContent:"Annuler", onclick:fermer}),
      el("button", {className:"principal", textContent:"Enregistrer l'offre"})));
  boite.append(formulaire);
  boite.addEventListener("click", e => { if (e.target === boite) fermer(); });  // clic en dehors
  boite.addEventListener("close", () => boite.remove());                          // Échap
  formulaire.onsubmit = async e => {
    e.preventDefault();
    const corps = Object.fromEntries(Object.entries(f).map(([k, c]) => [k, c.value]));
    corps.lien = corps.lienAnnonce.trim() || corps.lien.trim(); delete corps.lienAnnonce;  // le lien saisi plus bas prime
    erreurAjout.textContent = "";
    try { etat = await appel("/api/ajouter", corps); }
    catch (err) { $("erreur").textContent = ""; erreurAjout.textContent = err.message; return; }  // l'erreur reste visible dans la fenêtre
    formulaire.reset(); avis.textContent = ""; erreurAjout.textContent = ""; suivi.replaceChildren(); for (const k in lignesEtapes) delete lignesEtapes[k]; fermer();
    informer("Offre ajoutée");
    location.hash = "#/offres" + (corps.statut ? "/" + corps.statut : "");
    lister();
  };
  return el("button", {className:"principal", type:"button", textContent:"+ Ajouter une offre", onclick: () => {
    document.body.append(boite); boite.showModal(); f.lien.focus();
  }});
}

PAGES.offres = {
  afficher(racine, argument) {
    onglet = argument in ONGLETS ? argument : "";
    const q = el("input", {type:"search", value:filtres.q, placeholder:"Poste, entreprise, lieu", "aria-label":"Rechercher"});
    const min = el("select", {"aria-label":"Match minimum"}, [0, 30, 50, 70].map(v =>
      el("option", {value:v, textContent:v ? `Match ${v} % et plus` : "Tout match"})));
    const tri = el("select", {"aria-label":"Tri"},
      el("option", {value:"score", textContent:"Meilleur match"}), el("option", {value:"date", textContent:"Plus récentes"}));
    const remote = el("input", {type:"checkbox", checked:filtres.remote});
    min.value = filtres.min; tri.value = filtres.tri;
    let attente;  // la liste n'est reconstruite qu'après une courte pause dans la frappe
    q.oninput = () => { filtres.q = q.value; clearTimeout(attente); attente = setTimeout(lister, 150); };
    min.onchange = () => { filtres.min = +min.value; lister(); };
    tri.onchange = () => { filtres.tri = tri.value; lister(); };
    remote.onchange = () => { filtres.remote = remote.checked; lister(); };
    racine.append(el("div", {className:"entete"}, el("h1", {textContent:"Mes offres"}), panneauAjout()),
      el("nav", {className:"onglets", id:"onglets", "aria-label":"Suivi"}),
      el("div", {className:"rangee filtres"}, q, min, tri, el("label", {}, remote, " Télétravail complet")),
      el("div", {className:"entete"}, el("p", {className:"doux", id:"nombre", "aria-live":"polite"}),
        el("button", {className:"supprimer", id:"vider-ignorees", type:"button", textContent:"Vider les offres ignorées", hidden:true, onclick:viderIgnorees})),
      el("div", {id:"liste"}));
    lister();
  },
  changer(argument) { onglet = argument in ONGLETS ? argument : ""; lister(); },
};
