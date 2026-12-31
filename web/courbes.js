// Courbes en SVG : lissage monotone (jamais sous zéro), survol, et axes visibles même sans données.
function svg(balise, attributs = {}, ...enfants) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", balise);
  for (const [k, v] of Object.entries(attributs)) e.setAttribute(k, v);
  e.append(...enfants);
  return e;
}

// Courbe cubique monotone (Fritsch-Carlson) : elle ne dépasse jamais les valeurs réelles.
function chemin(points) {
  if (points.length < 2) return "";
  const pente = points.slice(1).map((p, i) => (p[1] - points[i][1]) / (p[0] - points[i][0]));
  const tangente = points.map((_, i) => {
    const a = pente[i - 1] ?? pente[i], b = pente[i] ?? pente[i - 1];
    return a * b <= 0 ? 0 : 2 * a * b / (a + b);
  });
  return points.slice(1).reduce((d, [x, y], i) => {
    const [x0, y0] = points[i], t = (x - x0) / 3;
    return d + `C${x0 + t},${y0 + tangente[i] * t} ${x - t},${y - tangente[i + 1] * t} ${x},${y}`;
  }, `M${points[0]}`);
}

let numeroCourbe = 0;
// series : [{nom, couleur, valeurs:[...]}] ; libelles : un texte par point de l'axe horizontal.
function courbe({libelles, series, description, vide}) {
  const boite = el("div", {className:"courbe"});
  const bulle = el("div", {className:"bulle", hidden:true});
  const aucune = series.every(s => s.valeurs.every(v => !v));
  const dessiner = () => {
    const L = boite.clientWidth - 16, H = 220, g = 32, d = 14, h = 12, b = 26;
    if (L <= 0) return;
    const n = libelles.length;
    const sommet = Math.max(4, ...series.flatMap(s => s.valeurs));
    const pas = Math.ceil(sommet / 4), max = pas * 4;
    const x = i => n > 1 ? g + i * (L - g - d) / (n - 1) : (g + L - d) / 2;
    const y = v => h + (H - h - b) * (1 - v / max);
    const image = svg("svg", {width:L, height:H, role:"img", "aria-label":description});
    for (let v = 0; v <= max; v += pas) image.append(
      svg("line", {x1:g, x2:L - d, y1:y(v), y2:y(v), class:"grille"}),
      svg("text", {x:g - 8, y:y(v) + 4, "text-anchor":"end"}, String(v)));
    // Un libellé sur k, pour qu'ils ne se chevauchent pas.
    const k = Math.max(1, Math.ceil(n * 56 / (L - g - d)));
    libelles.forEach((t, i) => {
      if ((n - 1 - i) % k) return;
      image.append(svg("text", {x:x(i), y:H - 6, "text-anchor": n === 1 ? "middle" : i === 0 ? "start" : i === n - 1 ? "end" : "middle"}, t));
    });
    // Sans aucun point, une courbe plate à zéro garde le graphique en place.
    const tracees = n ? series : [{couleur:series[0].couleur, valeurs:[]}];
    for (const s of tracees) {
      const points = n ? s.valeurs.map((v, i) => [x(i), y(v)]) : [[g, y(0)], [L - d, y(0)]];
      const ligne = chemin(points);
      if (ligne) {
        const id = "degrade" + ++numeroCourbe;
        const arret = (o, a) => { const e = svg("stop", {offset:o, "stop-opacity":a}); e.style.stopColor = s.couleur; return e; };
        image.append(svg("defs", {}, svg("linearGradient", {id, x1:0, x2:0, y1:0, y2:1}, arret(0, .28), arret(1, 0))),
          svg("path", {d:`${ligne}L${points.at(-1)[0]},${y(0)}L${points[0][0]},${y(0)}Z`, fill:`url(#${id})`}));
        const trait = svg("path", {d:ligne, class:"trait"});
        trait.style.stroke = s.couleur;
        image.append(trait);
      }
      if (n) points.forEach(([px, py]) => {
        const point = svg("circle", {cx:px, cy:py, r:4, class:"point"});
        point.style.fill = s.couleur;
        image.append(point);
      });
    }
    if (n) {
      const repere = svg("line", {y1:h, y2:y(0), class:"repere", visibility:"hidden"});
      image.append(repere);
      image.onpointermove = e => {
        const px = e.clientX - image.getBoundingClientRect().left;
        const i = n > 1 ? Math.max(0, Math.min(n - 1, Math.round((px - g) / (L - g - d) * (n - 1)))) : 0;
        repere.setAttribute("x1", x(i)); repere.setAttribute("x2", x(i)); repere.setAttribute("visibility", "visible");
        bulle.replaceChildren(el("b", {textContent:libelles[i]}), ...series.map(s => el("div", {textContent:`${s.nom} : ${s.valeurs[i]}`})));
        bulle.hidden = false;
        bulle.style.left = Math.max(0, Math.min(L - bulle.offsetWidth, x(i) - bulle.offsetWidth / 2)) + "px";
      };
      image.onpointerleave = () => { bulle.hidden = true; repere.setAttribute("visibility", "hidden"); };
    }
    bulle.hidden = true;
    boite.replaceChildren(image, bulle);
    if (aucune) boite.append(el("p", {className:"doux vide", textContent:vide}));
  };
  new ResizeObserver(dessiner).observe(boite);
  return boite;
}
