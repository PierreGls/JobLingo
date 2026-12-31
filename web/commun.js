const $ = id => document.getElementById(id);
const PAGES = {};   // nom -> {afficher(racine, argument), changer(argument)}
let etat, page;

// Tout le texte venant des API et des sites passe par textContent, jamais par innerHTML.
// Crée un élément HTML : propriétés (ou attributs aria-*, data-*, role), puis enfants ; les valeurs vides sont ignorées.
function el(balise, props = {}, ...enfants) {
  const e = document.createElement(balise);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("aria-") || k.startsWith("data-") || k === "role") e.setAttribute(k, v);
    else e[k] = v;
  }
  e.append(...enfants.flat(2).filter(x => x !== null && x !== undefined && x !== false && x !== ""));
  return e;
}
const champ = (libelle, controle) => el("label", {className:"champ"}, el("span", {textContent:libelle}), controle);
const etiquette = (texte, classe = "") => el("span", {className:"etiquette " + classe, textContent:texte});
const euros = n => n.toLocaleString("fr-FR") + " € / an";
const jourCourt = d => new Date(d).toLocaleDateString("fr-FR", {weekday:"short", day:"numeric", month:"short"});
const dateHeure = d => new Date(d).toLocaleString("fr-FR", {dateStyle:"short", timeStyle:"short"});

let minuterie;
function informer(message) {
  $("info").textContent = message;
  clearTimeout(minuterie);
  minuterie = setTimeout(() => $("info").textContent = "", 4000);
}

function signaler(message) {
  $("erreur").textContent = message;
  $("erreur").scrollIntoView({block:"nearest"});
  return new Error(message);
}
// GET sans corps, POST avec. Affiche l'erreur en haut de page puis la propage.
async function appel(url, corps, type = "application/json") {
  $("erreur").textContent = "";
  let r, j;
  try {
    r = await fetch(url, corps === undefined ? {} : {method:"POST", headers:{"Content-Type":type},
      body: type === "application/json" ? JSON.stringify(corps) : corps});
    j = await r.json();
  } catch {
    throw signaler("L'application ne répond pas : vérifiez que la fenêtre de lancer.bat est ouverte.");
  }
  if (!r.ok) throw signaler("Échec : " + j.erreur);
  return j;
}
// Appel dont la réponse arrive ligne par ligne (une ligne JSON par événement), pour suivre une tâche longue.
async function fluxEvenements(url, corps, surEvenement) {
  let r;
  try {
    r = await fetch(url, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(corps)});
  } catch {
    throw new Error("L'application ne répond pas : vérifiez que la fenêtre de lancer.bat est ouverte.");
  }
  if (!r.ok) {
    let m = "";
    try { m = (await r.json()).erreur; } catch {}
    throw new Error("Échec : " + (m || "erreur " + r.status));
  }
  const lecteur = r.body.getReader(), decodeur = new TextDecoder();
  let reste = "";
  const traiter = ligne => { if (ligne.trim()) surEvenement(JSON.parse(ligne)); };
  for (;;) {
    let morceau;
    try { morceau = await lecteur.read(); }
    catch { throw new Error("La connexion avec l'application a été interrompue."); }
    if (morceau.done) break;
    reste += decodeur.decode(morceau.value, {stream:true});
    const lignes = reste.split("\n"); reste = lignes.pop();
    lignes.forEach(traiter);
  }
  traiter(reste);
}
// Action qui renvoie le nouvel état. Retourne false en cas d'échec.
async function agir(url, corps, type) {
  try { etat = await appel(url, corps, type); return true; }
  catch { return false; }
}

// Navigation par l'ancre de l'adresse : #/page ou #/page/argument.
function router() {
  const [nom, argument] = location.hash.replace(/^#\//, "").split("/");
  const cible = PAGES[nom] ? nom : "accueil";
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === "#/" + cible) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  $("erreur").textContent = "";
  if (cible === page && PAGES[cible].changer) return PAGES[cible].changer(argument);
  page = cible;
  $("page").replaceChildren();
  PAGES[cible].afficher($("page"), argument);
}

async function demarrer() {
  if (!await agir("/api/etat")) return;
  addEventListener("hashchange", router);
  router();
}
