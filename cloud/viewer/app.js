// Comportement de la page publique (index.html) : lit GET /api/videos et affiche le résultat.
const $ = (id) => document.getElementById(id);

// un nom de fichier contenant du HTML s'affiche tel quel, il n'est pas exécuté.
function el(tag, props = {}, ...enfants) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...enfants.filter((x) => x != null));
  return e;
}

/* ---------- Mise en forme des données ---------- */

const ETAPES = [["downscale", "Réduction"], ["langident", "Langue"], ["subtitle", "Sous-titres"],
                ["animal", "Animaux"], ["upload", "Envoi"]];
const ANIMAUX = { bird: ["oiseau", "oiseaux"], cat: ["chat", "chats"], dog: ["chien", "chiens"],
  horse: ["cheval", "chevaux"], sheep: ["mouton", "moutons"], cow: ["vache", "vaches"],
  elephant: ["éléphant", "éléphants"], bear: ["ours", "ours"], zebra: ["zèbre", "zèbres"],
  giraffe: ["girafe", "girafes"] };
const SANS_PAROLE = "-";
const nomsLangues = new Intl.DisplayNames("fr", { type: "language" });
const majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1);

const codeLangue = (v) => v.metadata?.language?.language || SANS_PAROLE;
function nomLangue(code) {
  if (code === SANS_PAROLE) return "Sans parole";
  try { return majuscule(nomsLangues.of(code)); } catch { return code; }
}
const animaux = (v) => v.metadata?.animals?.animals ?? [];
const nomAnimal = (label, n = 1) => (ANIMAUX[label] ?? [label, label])[n > 1 ? 1 : 0];
const sousTitres = (v) => v.metadata?.subtitles?.segments > 0;

function temps(s) {
  s = Math.floor(s);
  const mm = Math.floor(s / 60) % 60, ss = String(s % 60).padStart(2, "0");
  return s >= 3600 ? `${Math.floor(s / 3600)}:${String(mm).padStart(2, "0")}:${ss}` : `${mm}:${ss}`;
}
const date = (iso) => new Date(iso).toLocaleString("fr", { dateStyle: "long", timeStyle: "short" });
const url = (v, fichier) => `/api/videos/${encodeURIComponent(v.job_id)}/${fichier}`;

/* ---------- Affichage ---------- */

let videos = [];

// Met à jour une liste SANS recréer ce qui n'a pas changé : sinon les images clignoteraient
function synchroniser(conteneur, liste, creer) {
  const anciens = new Map([...conteneur.children].map((e) => [e.dataset.cle, e]));
  liste.forEach((v, i) => {
    const cle = JSON.stringify(v);
    let e = anciens.get(cle);
    if (e) anciens.delete(cle); else { e = creer(v); e.dataset.cle = cle; }
    if (conteneur.children[i] !== e) conteneur.insertBefore(e, conteneur.children[i] ?? null);
  });
  anciens.forEach((e) => e.remove());
}

function ligneJob(v) {
  if (v.status === "failed") {
    return el("div", { className: "job" }, el("strong", {}, v.filename),
      el("span", { className: "echec" }, "L’analyse a échoué"));
  }
  const n = ETAPES.findIndex(([id]) => id === v.step);
  return el("div", { className: "job" },
    el("div", {}, el("strong", {}, v.filename),
      el("small", {}, n < 0 ? "En attente" : `Étape ${n + 1} sur ${ETAPES.length} : ${ETAPES[n][1].toLowerCase()}`)),
    el("ol", { className: "etapes", ariaHidden: "true" }, ...ETAPES.map(([, nom], i) =>
      el("li", { className: i < n ? "faite" : i === n ? "active" : "" }, nom))));
}

// Image d'une carte : le début de la vidéo, chargé seulement quand la carte devient visible.
const visibles = new IntersectionObserver((entrees) => {
  for (const { isIntersecting, target } of entrees) {
    if (isIntersecting) { target.src = target.dataset.src; visibles.unobserve(target); }
  }
}, { rootMargin: "200px" });

function carte(v) {
  const image = el("video", { muted: true, preload: "metadata", playsInline: true, tabIndex: -1 });
  image.dataset.src = url(v, "video") + "#t=1";
  visibles.observe(image);
  const duree = el("span", { className: "duree", hidden: true });
  image.onloadedmetadata = () => {
    if (Number.isFinite(image.duration)) { duree.textContent = temps(image.duration); duree.hidden = false; }
  };
  const vus = animaux(v).map((a) => `${a.count} ${nomAnimal(a.label, a.count)}`).join(", ");
  return el("a", { className: "carte", href: "#" + encodeURIComponent(v.job_id) },
    el("div", { className: "image" }, image, duree),
    el("div", { className: "texte" }, el("h3", {}, v.filename),
      el("p", {}, nomLangue(codeLangue(v)) + (sousTitres(v) ? ", sous-titrée" : "")),
      vus ? el("p", {}, majuscule(vus)) : null));
}

function remplirSelect(select, tous, options) {
  const cle = JSON.stringify(options);
  if (select.dataset.cle === cle) return;  // ne pas refermer un menu que le visiteur a ouvert
  const choix = select.value;
  select.replaceChildren(new Option(tous, ""), ...options.map(([valeur, nom]) => new Option(nom, valeur)));
  select.value = options.some(([valeur]) => valeur === choix) ? choix : "";
  select.dataset.cle = cle;
}
function optionsDe(valeurs, nom) {
  return [...new Set(valeurs)].map((x) => [x, nom(x)]).sort((a, b) => a[1].localeCompare(b[1], "fr"));
}

const sansAccents = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

function afficher() {
  const enCours = videos.filter((v) => v.status === "processing");
  const jobs = [...enCours, ...videos.filter((v) => v.status === "failed")];
  const finies = videos.filter((v) => v.status === "done");
  $("encours").hidden = jobs.length === 0;
  $("titrejobs").textContent = enCours.length ? "En cours d’analyse" : "Analyses échouées";
  synchroniser($("jobs"), jobs, ligneJob);

  $("filtres").hidden = finies.length === 0;
  remplirSelect($("langue"), "Toutes", optionsDe(finies.map(codeLangue), nomLangue));
  remplirSelect($("animal"), "Tous",
    optionsDe(finies.flatMap((v) => animaux(v).map((a) => a.label)), (l) => majuscule(nomAnimal(l))));

  const texte = sansAccents($("texte").value.trim()), langue = $("langue").value, animal = $("animal").value;
  const choisies = finies.filter((v) => sansAccents(v.filename).includes(texte)
    && (!langue || codeLangue(v) === langue)
    && (!animal || animaux(v).some((a) => a.label === animal)));
  synchroniser($("grille"), choisies, carte);

  const filtre = Boolean(texte || langue || animal);
  $("effacer").hidden = !filtre;
  $("compte").textContent = finies.length === 0 ? "" : filtre ? `(${choisies.length} sur ${finies.length})` : `(${finies.length})`;
  $("vide").hidden = choisies.length > 0;
  $("vide").textContent = filtre ? "Aucune vidéo ne correspond à ces filtres."
    : "Aucune vidéo terminée pour l’instant. Elles apparaîtront ici dès la fin de leur analyse.";
}

/* ---------- Lecteur : l'adresse de la page contient la vidéo ouverte (#job_id),
   donc on peut partager le lien, et « précédent » ferme le lecteur. ---------- */

const lecteur = $("lecteur");

function ouvrirSelonAdresse() {
  let id = "";
  try { id = decodeURIComponent(location.hash.slice(1)); } catch { /* adresse mal formée : on l'ignore */ }
  const v = videos.find((x) => x.job_id === id && x.status === "done");
  if (!v) { if (lecteur.open) lecteur.close(); return; }
  if (lecteur.open && lecteur.dataset.id === id) return;
  lecteur.dataset.id = id;

  const video = el("video", { controls: true, autoplay: true, playsInline: true, src: url(v, "video") });
  if (sousTitres(v)) {
    const code = codeLangue(v);
    video.append(el("track", { kind: "subtitles", default: true, src: url(v, "subtitles"),
      srclang: code === SANS_PAROLE ? "und" : code, label: nomLangue(code) }));
  }
  const liste = animaux(v).map((a) => el("button", {
    type: "button", className: "saut", title: "Aller à ce moment de la vidéo",
    onclick: () => { video.currentTime = a.first_seen_s; video.play().catch(() => {}); },
  }, `${a.count} ${nomAnimal(a.label, a.count)} à ${temps(a.first_seen_s)}`));

  const m = v.metadata ?? {}, original = m.video?.original, confiance = m.language?.confidence;
  const duree = Object.values(m.timings_ms ?? {}).reduce((a, b) => a + b, 0);
  const infos = [
    ["Langue", nomLangue(codeLangue(v)) + (confiance > 0 ? ` (sûr à ${Math.round(confiance * 100)} %)` : "")],
    ["Sous-titres", sousTitres(v) ? "Oui, à activer ou couper dans le lecteur" : "Aucun"],
    ["Animaux", liste.length ? el("div", {}, ...liste) : "Aucun détecté"],
    original?.width ? ["Vidéo d’origine", `${original.width} × ${original.height}`] : null,
    duree ? ["Analyse", `${(duree / 1000).toLocaleString("fr", { maximumFractionDigits: 1 })} s de calcul`] : null,
    ["Ajoutée le", date(m.created_at ?? v.updated_at)],
  ].filter(Boolean);

  lecteur.replaceChildren(video, el("div", { className: "infos" },
    el("div", { className: "haut" }, el("h2", { id: "titre" }, v.filename),
      el("button", { type: "button", onclick: () => lecteur.close() }, "Fermer")),
    el("dl", {}, ...infos.flatMap(([nom, valeur]) => [el("dt", {}, nom), el("dd", {}, valeur)]))));
  if (!lecteur.open) lecteur.showModal();
}

lecteur.addEventListener("close", () => {
  lecteur.replaceChildren();  // arrête la lecture et le téléchargement
  lecteur.dataset.id = "";
  if (location.hash) history.pushState(null, "", location.pathname + location.search);
});
lecteur.addEventListener("click", (e) => { if (e.target === lecteur) lecteur.close(); });  // clic à côté
addEventListener("hashchange", ouvrirSelonAdresse);
addEventListener("popstate", ouvrirSelonAdresse);

/* ---------- Filtres et actualisation ---------- */

$("filtres").addEventListener("input", afficher);
$("filtres").addEventListener("submit", (e) => e.preventDefault());
$("filtres").addEventListener("reset", () => setTimeout(afficher));  // après la remise à zéro des champs

async function actualiser() {
  try {
    const r = await fetch("/api/videos", { signal: AbortSignal.timeout(10000) });
    if (!r.ok) throw new Error(r.status);
    const premiere = $("vide").textContent === "Chargement…";
    videos = await r.json();
    $("panne").hidden = true;
    $("copie").textContent = r.headers.get("X-Served-By") ?? "inconnue";
    $("pied").hidden = false;
    afficher();
    if (premiere) ouvrirSelonAdresse();
  } catch {
    $("panne").hidden = false;  // on garde à l'écran les dernières données reçues
  }
  setTimeout(actualiser, 4000);  // après la réponse : jamais deux demandes en même temps
}
actualiser();
