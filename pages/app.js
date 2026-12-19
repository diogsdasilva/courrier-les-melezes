// Fichier construit par pages/construire.py à partir de static/app.js : ne pas modifier ici.
import * as pdfjs from '../static/vendor/pdf.min.mjs';
pdfjs.GlobalWorkerOptions.workerSrc = new URL('../static/vendor/pdf.worker.min.mjs', import.meta.url).href;

/* Le front ne connaît aucune clé : il envoie le PDF au serveur, qui lit, interroge l'IA et contrôle.
   Le front affiche le PDF (pdf.js) et le résultat de chaque étape. */

const $ = id => document.getElementById(id);
const service = () => $('service').value;
let CONFIG = { services: [], demandes: { tri: '', types: [], facture: '', offre: '' } };
const infoService = () => CONFIG.services.find(s => s.id === service());

/* ============ 4. LE PDF ET LE QR-FACTURE, SANS IA ============ */

async function ouvrir(fichier) {
  const octets = new Uint8Array(await fichier.arrayBuffer());
  const doc = { nom: fichier.name, fichier, qr: null, pages: [] };
  const pdf = await pdfjs.getDocument({ data: octets }).promise;
  for (let p = 1; p <= pdf.numPages; p++) {
    const page = await pdf.getPage(p);
    doc.pages.push(await photographier(page, (await page.getTextContent()).items));
  }
  await pdf.destroy();
  return doc;
}

// L'image de la page et la place de chaque mot (en fraction de page), pour l'affichage
async function photographier(page, contenu) {
  const vue = page.getViewport({ scale: 1 }), grande = page.getViewport({ scale: 2 });
  const toile = Object.assign(document.createElement('canvas'), { width: Math.ceil(grande.width), height: Math.ceil(grande.height) });
  await page.render({ canvasContext: toile.getContext('2d'), viewport: grande }).promise;
  const mots = contenu.filter(i => i.str.trim()).map(i => {
    const t = pdfjs.Util.transform(vue.transform, i.transform), h = Math.hypot(t[2], t[3]);
    return { s: i.str, x: t[4] / vue.width, y: (t[5] - h * .95) / vue.height, l: i.width / vue.width, h: h * 1.25 / vue.height };
  });
  toile.setAttribute('role', 'img');
  return { toile, mots };
}

/* ============ 5. OUTILS D'AFFICHAGE (les contrôles sont faits par le serveur) ============ */

const proche = (a, b) => Math.abs(a - b) < 0.051;                    // arrondi aux 5 centimes
const simple = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const dateValide = s => /^\d{4}-\d{2}-\d{2}$/.test(s || '') && !isNaN(Date.parse(s)) && new Date(s).toISOString().startsWith(s);
const aujourdhui = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const chf = n => n == null ? '' : n.toFixed(2).replace(/\B(?=(\d{3})+(?!\d))/g, "'");
const regle = (nom, probleme) => ({ nom, probleme: probleme || null });

const finValidite = d => d?.validite_fin ?? null;

/* ============ 6. LE PIPELINE, EXÉCUTÉ PAR LE SERVEUR ============ */

// Envoie le PDF au serveur et suit ses étapes, une ligne JSON par étape
// Appel au serveur. Toute modification porte l'en-tête X-Melezes, que le serveur exige (protection contre les autres sites).
async function api(adresse, options = {}) {
  let r;
  try { r = await fetch(adresse, { ...options, headers: { ...(options.method && options.method !== 'GET' ? { 'X-Melezes': '1' } : {}), ...options.headers } }); }
  catch { throw new Error('Le serveur ne répond pas : recharger la page'); }
  if (r.status === 401) { location.reload(); throw new Error('Connexion nécessaire'); }
  if (!r.ok) { $('message').className = ''; throw new Error((await r.json().catch(() => ({}))).detail || `Erreur du serveur (${r.status})`); }
  return r;
}
const formulaire = valeurs => { const f = new FormData(); for (const [k, v] of Object.entries(valeurs)) f.append(k, ...[v].flat()); return f; };

async function traiter(doc, etape = () => {}, garder = true, type = null) {
  const r = await api('api/traiter', { method: 'POST', body: formulaire({ document: doc.id, service: service(), seuil: $('seuil').value, garder, ...(type ? { type_force: type } : {}) }) });
  const lecteur = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let reste = '';
  for (;;) {
    const { value, done } = await lecteur.read();
    if (done) break;
    const lignes = (reste + value).split('\n'); reste = lignes.pop();
    for (const ligne of lignes.filter(Boolean)) {
      const m = JSON.parse(ligne);
      if (m.qr !== undefined) doc.qr = m.qr;
      if (m.etape) etape(m.etape);
      if (m.fiche) return { ...m.fiche, doc, controles: m.fiche.controles || [], problemes: m.fiche.problemes || [] };
    }
  }
  throw new Error('Réponse du serveur interrompue');
}
const lire = doc => traiter(doc, undefined, false); // les tests ne remplacent pas le résultat du tableau

async function parLots(elements, taille, action) {
  const file = [...elements.entries()], sorties = [];
  await Promise.all(Array.from({ length: taille }, async () => { for (let e; (e = file.shift());) sorties[e[0]] = await action(e[1], e[0]); }));
  return sorties;
}

/* ============ 7. L'AFFICHAGE ============ */

let fiches = [], docs = [], choisi = 0, traite = false, vue = 'document', filtre = null;
function el(nom, attributs = {}, ...enfants) {
  const e = Object.assign(document.createElement(nom), attributs);
  e.append(...enfants.filter(x => x != null)); return e;
}
const dateCH = s => dateValide(s) ? s.split('-').reverse().join('.') : (s || '');
const CLASSES = { 'ok': 'ok', 'à vérifier': 'verif', 'à trier à la main': 'main', 'erreur': 'main', 'doublon': 'doublon', 'validé': 'valide' };
const espacer = s => s.replace(/(.{4})(?=.)/g, '$1 ');
const pourcent = n => Math.round((n || 0) * 100) + ' %';
const nomModele = f => { const s = CONFIG.services.find(x => x.id === (f?.service || service())); return s ? `${s.nom}, ${s.modele}` : ''; };
const choisir = i => { choisi = i; afficher(); montrer(); memoriser(); };

// Où se range chaque document : le tableau est groupé par ce qu'il reste à faire
const SECTIONS = [['attente', 'En attente de traitement'], ['traiter', 'À traiter'], ['payer', 'Factures en ordre'], ['offres', 'Offres'],
  ['payees', 'Dans un fichier de paiement'], ['classees', 'Autre courrier'], ['doublons', 'Doublons ignorés']];
const fini = f => !!CLASSES[f.statut];
const payable = f => f.type === 'facture' && ['ok', 'validé'].includes(f.statut) && !!(f.qr || f.doc?.qr) && !f.paiement;
const enRetard = f => f.type === 'facture' && fini(f) && f.statut !== 'doublon' && !f.paiement && dateValide(f.d?.echeance) && f.d.echeance < aujourdhui();
function section(f) {
  if (!fini(f)) return 'attente';
  if (['à vérifier', 'à trier à la main', 'erreur'].includes(f.statut)) return 'traiter';
  if (f.statut === 'doublon') return 'doublons';
  if (f.paiement) return 'payees';
  return { facture: 'payer', offre: 'offres' }[f.type] || 'classees';
}
const garde = f => filtre === null || (filtre === 'retard' ? enRetard(f) : filtre === 'payer' ? payable(f) : section(f) === filtre);
const jours = d => Math.round((Date.parse(d) - Date.parse(aujourdhui())) / 864e5);
function quand(d) {
  if (!dateValide(d)) return '';
  const j = jours(d);
  return j < 0 ? `en retard de ${-j} jour${j < -1 ? 's' : ''}` : j === 0 ? "aujourd'hui" : `dans ${j} jour${j > 1 ? 's' : ''}`;
}

function afficher() {
  const pret = fiches.length > 0, tests = $('ongletTests').getAttribute('aria-selected') === 'true';
  $('vide').hidden = pret; $('chaine').hidden = pret && tests; if (!pret) $('piste').hidden = true; $('documents').hidden = !pret || tests; $('tests').hidden = !pret || !tests;
  resume(); comptes();
  const visibles = fiches.map((f, i) => [f, i]).filter(([f]) => garde(f));
  $('titreListe').textContent = !traite ? `${fiches.length} document${fiches.length > 1 ? 's' : ''} à traiter`
    : `${visibles.length} document${visibles.length > 1 ? 's' : ''}${filtre ? ' affiché' + (visibles.length > 1 ? 's' : '') : ''}`;
  const lignes = [];
  for (const [cle, titre] of SECTIONS) {
    const groupe = visibles.filter(([f]) => section(f) === cle)
      .sort(([a, ia], [b, ib]) => (a.d?.echeance || '9999') < (b.d?.echeance || '9999') ? -1 : (a.d?.echeance || '9999') > (b.d?.echeance || '9999') ? 1 : ia - ib);
    if (!groupe.length) continue;
    lignes.push(el('tr', { className: 'section' }, el('td', { colSpan: 6 }, titre, el('em', { textContent: groupe.length }))));
    for (const [f, i] of groupe) lignes.push(ligne(f, i));
  }
  $('corps').replaceChildren(...lignes);
  const n = fiches.filter(payable).length;
  $('payer').disabled = !n || $('lancer').disabled; $('payer').replaceChildren('Fichier de paiement', n ? el('b', { className: 'nb', textContent: n }) : '');
  avancer();
}

function ligne(f, i) {
  const d = f.d || {}, echeance = f.type === 'facture' ? d.echeance : f.type === 'offre' ? d.validite_fin : null;
  return el('tr', { className: 'fiche ' + (CLASSES[f.statut] || '') + (i === choisi ? ' choisie' : ''), onclick: () => choisir(i) },
    el('td', {}, el('button', { className: 'ouvrir', textContent: d.fournisseur || f.nom }), d.fournisseur ? el('span', { className: 'nom', textContent: f.nom }) : null),
    el('td', {}, el('span', { className: 'statut ' + (f.paiement ? 'paye' : CLASSES[f.statut] || ''), textContent: f.paiement ? 'paiement préparé' : f.statut }),
      f.problemes.length && f.statut !== 'validé' ? el('span', { className: 'pourquoi', textContent: f.problemes[0] + (f.problemes.length > 1 ? ` (+${f.problemes.length - 1})` : '') }) : null),
    el('td', { className: 'col-date', textContent: dateCH(d.date) }),
    el('td', { className: 'echeance' + (enRetard(f) ? ' retard' : '') }, dateCH(echeance),
      echeance && !f.paiement && f.statut !== 'doublon' ? el('small', { textContent: f.type === 'offre' ? (jours(echeance) < 0 ? 'offre échue' : 'validité') : quand(echeance) }) : null),
    el('td', { textContent: d.numero || '' }),
    el('td', { className: 'n', textContent: chf(d.montant_ttc) }));
}

// Les cartes du haut : un résumé de ce qu'il reste à faire, qui sert aussi de filtre
function resume() {
  if (!traite) { $('resume').replaceChildren(); return; }
  const compte = p => fiches.filter(p).length, apayer = fiches.filter(payable);
  const total = apayer.reduce((t, f) => t + (f.qr?.montant ?? f.d?.montant_ttc ?? 0), 0);
  const cartes = [[null, 'Tout le courrier', fiches.length, ''], ['traiter', 'À traiter', compte(f => section(f) === 'traiter'), 'vérifier ou classer'],
    ['payer', 'À payer', apayer.length, apayer.length ? 'CHF ' + chf(total) : ''], ['retard', 'En retard', compte(enRetard), 'échéance passée'],
    ['offres', 'Offres', compte(f => section(f) === 'offres'), ''], ['doublons', 'Doublons ignorés', compte(f => f.statut === 'doublon'), 'ne seront pas payés']];
  $('resume').replaceChildren(...cartes.map(([cle, titre, n, detail]) => el('button', { className: 'carte ' + (cle || 'tout') + (n ? '' : ' vide'), ariaPressed: String(filtre === cle),
    onclick: () => { filtre = filtre === cle ? null : cle; const v = fiches.findIndex(garde); if (!garde(fiches[choisi] || {}) && v >= 0) choisi = v; afficher(); montrer(); memoriser(); } },
    el('b', { textContent: n }), el('span', { textContent: titre }), detail ? el('small', { textContent: detail }) : null)));
}

// Sous chaque étape, ce qu'elle a produit
function comptes() {
  const n = (x, un, plusieurs) => `${x} ${x > 1 ? plusieurs : un}`;
  const finies = fiches.filter(f => CLASSES[f.statut]), lus = finies.filter(f => f.d);
  const qr = fiches.filter(f => f.qr || f.doc?.qr).length, types = { facture: 0, offre: 0, autre: 0 };
  finies.forEach(f => f.type && types[f.type]++);
  const problemes = finies.reduce((t, f) => t + (f.statut === 'à vérifier' ? f.problemes.length : 0), 0);
  const textes = !traite || !finies.length ? ['', '', '', ''] : [
    `${n(fiches.length, 'PDF', 'PDF')}, ${n(qr, 'QR-facture', 'QR-factures')}`,
    [n(types.facture, 'facture', 'factures'), n(types.offre, 'offre', 'offres'), n(types.autre, 'autre', 'autres')].filter(t => !t.startsWith('0')).join(', '),
    `${n(lus.length, 'document lu', 'documents lus')}`,
    problemes ? n(problemes, 'problème trouvé', 'problèmes trouvés') : 'Aucun problème',
    `${n(finies.filter(f => ['ok', 'validé'].includes(f.statut)).length, 'en ordre', 'en ordre')}, ${n(finies.filter(f => section(f) === 'traiter').length, 'à traiter', 'à traiter')}`];
  if (textes.length === 4) textes.push('');
  textes.forEach((t, i) => { $('compte' + (i + 1)).textContent = t; });
}

// Place chaque feuille sous son étape ; les éléments sont conservés pour que le déplacement soit animé
let jetons = [];
function avancer() {
  if (jetons.length !== fiches.length) {
    jetons = fiches.map((f, i) => el('button', { className: 'jeton', title: f.nom, ariaLabel: f.nom, textContent: String(i + 1), onclick: () => choisir(i) }));
    $('piste').replaceChildren(...jetons);
  }
  $('piste').style.height = Math.max(1, Math.ceil(fiches.length / 6)) * 42 - 6 + 'px';
  fiches.forEach((f, i) => {
    const etape = CLASSES[f.statut] ? 4 : f.etape || 0; if (fiches.length > 6 * 5) jetons[i].hidden = true;
    jetons[i].className = 'jeton ' + (CLASSES[f.statut] || (f.statut === 'en cours' ? 'actif' : ''));
    jetons[i].setAttribute('aria-pressed', i === choisi);
    jetons[i].style.left = `calc(${etape * 20}% + ${i % 6 * 34}px)`; jetons[i].style.top = Math.floor(i / 6) * 42 + 'px';
  });
}

// Pourquoi le document n'est pas « ok » : le problème, d'où il vient, quoi faire
function explications(f) {
  const liste = f.explications?.length ? f.explications : f.problemes.map(p => ({ probleme: p }));
  if (!liste.length) return null;
  return el('ol', { className: 'alertes' + (CLASSES[f.statut] === 'main' ? ' grave' : '') }, ...liste.map(c => el('li', {},
    el('strong', { textContent: c.probleme }),
    c.origine ? el('span', { className: 'origine', textContent: 'Origine : ' + c.origine }) : null,
    c.conseil ? el('span', { className: 'conseil', textContent: 'À faire : ' + c.conseil }) : null)));
}

let edition = false;
function montrer() {
  const f = fiches[choisi]; if (!f) { $('panneau').replaceChildren(); return; }
  const d = f.d || {}, onglet = (cle, nom) => { const b = el('button', { textContent: nom, onclick: () => { vue = cle; montrer(); memoriser(); } }); b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', vue === cle); return b; };
  const montant = f.type === 'facture' || f.type === 'offre' ? (f.qr?.montant ?? d.montant_ttc) : null;
  const echeance = f.type === 'facture' ? d.echeance : f.type === 'offre' ? d.validite_fin : null;
  const signe = [f.correction && `Corrigé par ${f.correction.par} le ${dateHeure(f.correction.le)}`, f.validation && `Validé par ${f.validation.par} le ${dateHeure(f.validation.le)}`,
    f.paiement && `Dans le fichier de paiement ${f.paiement.fichier} du ${dateHeure(f.paiement.le)}`].filter(Boolean).join(' · ');
  $('panneau').replaceChildren(
    el('div', { className: 'entete' },
      el('div', { className: 'ligne1' }, el('span', { className: 'statut ' + (f.paiement ? 'paye' : CLASSES[f.statut] || ''), textContent: f.paiement ? 'paiement préparé' : f.statut }),
        el('span', { className: 'fichier-nom', textContent: [f.type, f.nom].filter(Boolean).join(' · ') })),
      el('h2', { textContent: d.fournisseur || f.nom }),
      montant != null ? el('div', { className: 'montant' }, el('b', { textContent: `${f.qr?.devise || d.devise || 'CHF'} ${chf(montant)}` }),
        echeance ? el('span', { className: enRetard(f) ? 'retard' : '', textContent: `${f.type === 'offre' ? 'valable jusqu’au' : 'à payer le'} ${dateCH(echeance)}${f.type === 'facture' && !f.paiement ? ', ' + quand(echeance) : ''}` }) : null) : null,
      signe ? el('div', { className: 'trace-decision', textContent: signe }) : null,
      actions(f), edition ? correction(f) : explications(f),
      el('div', { className: 'onglets' }, el('div', { className: 'bascule' }, onglet('document', 'Document'), onglet('parcours', 'Parcours')))),
    el('div', { className: 'contenu' }, vue === 'document' ? papier(f) : parcours(f)));
}
const dateHeure = s => s ? new Date(s).toLocaleString('fr-CH', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).replace(' ', ' à ') : '';

// Ce qu'une personne peut faire sur le document ouvert
function actions(f) {
  if (!fini(f) || !f.doc?.id || $('lancer').disabled) return null;
  const b = (texte, classe, action) => el('button', { className: 'bouton petit ' + classe, textContent: texte, onclick: action });
  if (f.statut === 'erreur') return el('div', { className: 'actions' }, b('Relancer le traitement', 'fort', () => classer(f, null)));
  if (f.statut === 'à trier à la main') return el('div', { className: 'actions' },
    el('span', { className: 'note', textContent: 'Choisir le type : le modèle lira ensuite le document.' }),
    b('Facture', 'fort', () => classer(f, 'facture')), b('Offre', 'clair', () => classer(f, 'offre')), b('Autre', 'clair', () => classer(f, 'autre')));
  if (f.statut === 'doublon') return el('div', { className: 'actions' }, el('span', { className: 'note', textContent: 'Ignoré automatiquement : cette facture a déjà été reçue et ne sera pas payée.' }));
  if (f.paiement) return null; // déjà dans un fichier de paiement : plus de changement possible ici
  const liste = [];
  if (f.statut === 'à vérifier') liste.push(b('Valider', 'fort', () => decider(f, 'valider')));
  if (f.statut === 'validé') liste.push(b('Annuler la validation', 'clair', () => decider(f, 'rouvrir')));
  if (['facture', 'offre'].includes(f.type) && !f.paiement) liste.push(b(edition ? 'Fermer la correction' : 'Corriger', 'clair', () => { edition = !edition; montrer(); }));
  return liste.length ? el('div', { className: 'actions' }, ...liste) : null;
}

const nomPersonne = () => $('nomPersonne').value.trim();
async function decider(f, action, d) {
  if (action !== 'rouvrir' && !nomPersonne()) { ouvrirVolet(true); $('nomPersonne').focus(); $('message').textContent = 'Indiquez votre nom dans les réglages pour signer.'; return; }
  try {
    const fiche = await (await api(`api/documents/${f.doc.id}/decision`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, par: nomPersonne(), d }) })).json();
    const i = fiches.indexOf(f); if (i >= 0) fiches[i] = { ...fiche, doc: f.doc, controles: fiche.controles || [], problemes: fiche.problemes || [] };
    $('message').textContent = ''; edition = false; afficher(); montrer(); majRegistre();
  } catch (e) { $('message').textContent = e.message; }
}

async function classer(f, type) {
  const i = fiches.indexOf(f); occupe(true); fiches[i] = { ...f, statut: 'en cours' }; afficher(); montrer();
  try { fiches[i] = await traiter(f.doc, n => { fiches[i].etape = n; avancer(); }, true, type); }
  catch (e) { fiches[i] = erreur(f.nom, e.message, 'Serveur', 'Relancer le traitement.', { doc: f.doc }); }
  occupe(false); afficher(); montrer(); majRegistre();
}

// Corriger à la main ce que le modèle a mal lu ; le serveur refait tous les contrôles
const CORRIGER = {
  facture: [['fournisseur', 'Fournisseur'], ['numero', 'Numéro'], ['date', 'Date', 'date'], ['echeance_date', 'Échéance', 'date'], ['montant_ht', 'HT', 'number'], ['tva', 'TVA', 'number'], ['montant_ttc', 'TTC', 'number']],
  offre: [['fournisseur', 'Fournisseur'], ['date', 'Date', 'date'], ['validite_date', 'Valable jusqu’au', 'date'], ['montant_ht', 'HT', 'number'], ['tva', 'TVA', 'number'], ['montant_ttc', 'TTC', 'number']],
};
function correction(f) {
  const d = f.d || {}, champs = CORRIGER[f.type] || [];
  const valeur = cle => cle === 'echeance_date' ? (d.echeance_date || d.echeance || '') : d[cle] ?? '';
  const entrees = champs.map(([cle, nom, type]) => [cle, type, el('input', { type: type || 'text', value: valeur(cle), step: type === 'number' ? '0.01' : undefined, name: cle })]);
  return el('form', { className: 'correction', onsubmit: e => {
      e.preventDefault();
      decider(f, 'corriger', Object.fromEntries(entrees.map(([cle, type, champ]) => [cle, champ.value === '' ? null : type === 'number' ? Number(champ.value) : champ.value])));
    } },
    ...entrees.map(([cle, , champ]) => el('label', {}, champs.find(c => c[0] === cle)[1], champ)),
    el('div', { className: 'actions' }, el('button', { className: 'bouton petit fort', type: 'submit', textContent: 'Enregistrer et contrôler' }),
      el('button', { className: 'bouton petit clair', type: 'button', textContent: 'Annuler', onclick: () => { edition = false; montrer(); } })));
}

// Ce qui s'est passé à chaque étape, pour expliquer le résultat
function parcours(f) {
  const d = f.d, qr = f.doc?.qr, t = f.temps || {}, fini = !!CLASSES[f.statut];
  const infos = paires => el('dl', {}, ...paires.filter(p => p[1]).flatMap(([a, b]) => [el('dt', { textContent: a }), el('dd', { textContent: b })]));
  const brut = (titre, objet) => el('details', {}, el('summary', { textContent: titre }), el('pre', { textContent: typeof objet === 'string' ? objet : JSON.stringify(objet, null, 2) }));
  const etape = (titre, technique, duree, fait, ...contenu) => el('li', { className: fait ? '' : 'saute' },
    el('h3', {}, titre, el('span', { textContent: technique }), duree ? el('time', { textContent: duree.toFixed(1) + ' s' }) : null), ...(fait ? contenu : [el('div', { textContent: fini ? 'Pas nécessaire pour ce document' : 'Pas encore fait' })]));
  const openai = (f.service || service()) === 'openai', trie = f.confiance != null && fini, m = nomModele(f).split(', ')[1] || '';
  const probas = f.probabilites?.length ? f.probabilites.map(p => [p.value, p.probability]) : trie ? [[f.type || 'incertain', f.confiance]] : [];
  return el('ul', { className: 'parcours' },
    etape('Ouvrir', 'serveur : pypdfium2 et zxing-cpp', 0, !!f.doc, qr
      ? infos([['IBAN', espacer(qr.iban)], ['Montant', qr.montant == null ? 'non indiqué' : `${qr.devise} ${chf(qr.montant)}`], ['Référence', qr.reference && espacer(qr.reference)], ['Bénéficiaire', qr.creancier]])
      : el('div', { textContent: 'Texte lu, aucun QR-facture' })),
    etape('Trier', openai ? `API Decisions, ${m}` : nomModele(f), t.tri, trie,
      ...probas.map(([nom, p]) => { const b = el('i'); b.style.setProperty('--p', (p || 0) * 100 + '%'); return el('div', { className: 'proba' }, el('span', { textContent: nom }), b, el('b', { textContent: pourcent(p) })); }),
      brut('Question posée', CONFIG.demandes.tri + '\n\n' + CONFIG.demandes.types.map(t => `${t.value} : ${t.description}`).join('\n'))),
    etape('Extraire', openai ? `API Responses, ${m}` : nomModele(f), t.extraction, !!d, ...(d ? [
      infos([['Fournisseur', d.fournisseur], ['Date', dateCH(d.date)], ['Numéro', d.numero], ['Valable jusqu’au', f.type === 'offre' && dateCH(finValidite(d))], ['HT', chf(d.montant_ht)], ['TVA', chf(d.tva)], ['TTC', chf(d.montant_ttc)]]),
      d.lignes?.length ? el('table', { className: 'lignes' }, el('thead', {}, el('tr', {}, el('th', { textContent: 'Désignation' }), ...['Qté', 'Prix', 'Total'].map(x => el('th', { className: 'n', textContent: x })))),
        el('tbody', {}, ...d.lignes.map(l => el('tr', {}, el('td', { textContent: l.designation }), el('td', { className: 'n', textContent: l.quantite ?? '' }), el('td', { className: 'n', textContent: chf(l.prix_unitaire) }), el('td', { className: 'n', textContent: chf(l.prix_total) }))))) : null,
      brut('Demande envoyée', f.type === 'offre' ? CONFIG.demandes.offre : CONFIG.demandes.facture), brut('Réponse en JSON', d)].filter(Boolean) : [])),
    etape('Contrôler', 'serveur, sans IA', 0, !!f.controles?.length,
      el('ul', { className: 'controles' }, ...(f.controles || []).map(c => el('li', { className: c.probleme ? 'non' : '', textContent: c.probleme || c.nom })))));
}

// Retrouve sur la page une valeur lue par l'IA, pour la surligner
function situer(doc, formes, derniere) {
  const trouves = [];
  doc.pages.forEach((page, p) => page.mots.forEach(m => formes.filter(Boolean).forEach(forme => {
    const i = m.s.indexOf(forme);
    const colle = i >= 0 && (/[\d.']/.test(m.s[i - 1] || '') || /\d/.test(m.s[i + forme.length] || ''));
    if (i >= 0 && !colle) trouves.push({ p, x: m.x + m.l * i / m.s.length, y: m.y, l: m.l * forme.length / m.s.length, h: m.h });
  })));
  return derniere ? trouves.at(-1) : trouves[0];
}

function papier(f) {
  const doc = f.doc; if (!doc) return el('div', { className: 'papier' });
  const feuilles = doc.pages.map((page, i) => { page.toile.setAttribute('aria-label', `${f.nom}, page ${i + 1}`); return el('div', { className: 'feuille' }, page.toile); });
  const poser = (z, classe, texte) => {
    const e = el('div', { className: classe }, texte ? el('b', { textContent: texte }) : null);
    Object.assign(e.style, { left: z.x * 100 + '%', top: z.y * 100 + '%', width: z.l * 100 + '%', height: z.h * 100 + '%' }); feuilles[z.p].append(e); };
  const d = f.d, qr = doc.qr, conflit = f.type === 'facture' && d?.montant_ttc != null && qr?.montant != null && !proche(qr.montant, d.montant_ttc);
  if (d) {
    const montant = n => n == null ? [] : [chf(n), chf(n).replace(/'/g, '’'), n.toFixed(2)];
    for (const [formes, fin, cle] of [[[d.fournisseur]], [[dateCH(d.date), d.date]], [[d.numero]], [[dateCH(d.validite_date)]], [montant(d.montant_ht), true], [montant(d.tva), true], [montant(d.montant_ttc), true, 'ttc']]) {
      const z = situer(doc, formes, fin);
      if (z) poser(z, 'trace' + (cle && conflit ? ' conflit' : ''));
    }
  }
  if (qr) poser(qr.place, 'cadre' + (conflit ? ' conflit' : ''), qr.montant == null ? 'QR sans montant' : `QR ${chf(qr.montant)}`);
  return el('div', { className: 'papier' }, ...feuilles);
}

function verifierReglages() {
  const manque = service() === 'openai' ? !$('cle').value.trim() : !$('jeton').value.trim() || !$('produit').value.trim();
  if (window.melezes?.connecte()) { $('message').textContent = ''; return true; }
  $('message').textContent = manque ? (service() === 'openai' ? 'Coller votre clé OpenAI dans les réglages.' : 'Indiquer le jeton et le numéro du produit Infomaniak dans les réglages.') : '';
  if (manque) ouvrirVolet(true);
  return !$('message').textContent;
}
const occupe = o => {
  ['lancer', 'lancerTests', 'service', 'fichiers', 'payer'].forEach(id => $(id).disabled = o); document.querySelectorAll('.releve').forEach(b => b.disabled = o);
  // Les feuilles qui avancent ne s'affichent que pendant un traitement ; ensuite, le tableau suffit
  $('piste').hidden = !o && fiches.every(fini);
  if (!o && fiches.length) { afficher(); montrer(); }
};

for (const [onglet, autre] of [['ongletDocuments', 'ongletTests'], ['ongletTests', 'ongletDocuments']])
  $(onglet).onclick = () => { $(onglet).setAttribute('aria-selected', 'true'); $(autre).setAttribute('aria-selected', 'false'); afficher(); memoriser(); };

function ouvrirVolet(o) { $('volet').hidden = !o; $('reglages').setAttribute('aria-expanded', o); }
$('reglages').onclick = () => ouvrirVolet($('volet').hidden);
addEventListener('pointerdown', e => { if (!e.target.closest('.connexion')) ouvrirVolet(false); });
addEventListener('keydown', e => { if (e.key === 'Escape') ouvrirVolet(false); });
function etatConnexion() {
  const s = infoService(), openai = s?.id === 'openai';
  $('reglages').classList.toggle('pret', !!s); $('etatCle').textContent = s ? s.nom : 'Aucun service IA';
  $('lieu').textContent = s ? `${s.modele}, documents envoyés en ${s.pays === 'Suisse' ? 'Suisse' : 'dehors de Suisse (' + s.pays + ')'}` : '';
  document.querySelector('.techTri').textContent = s ? (openai ? `API Decisions, ${s.modele}` : s.modele) : '';
  document.querySelector('.techExtraire').textContent = s ? (openai ? `API Responses, ${s.modele}` : s.modele) : '';
}
$('service').onchange = () => { etatConnexion(); memoriser(); };

// Dès que les PDF sont choisis : affichage, sans IA
async function charger(fichiers) {
  fichiers = [...fichiers].filter(f => /\.pdf$/i.test(f.name)).sort((a, b) => a.name.localeCompare(b.name, 'fr', { numeric: true }));
  if (!fichiers.length) { $('message').textContent = 'Seuls les fichiers PDF sont acceptés.'; return; }
  if ($('fichiers').disabled) { $('message').textContent = 'Un traitement est en cours : déposer les PDF une fois qu’il est terminé.'; return; }
  $('message').textContent = ''; traite = false; choisi = 0; docs = []; dernier = null; $('csv').disabled = true;
  fiches = fichiers.map(f => ({ nom: f.name, statut: 'en cours', problemes: [] }));
  occupe(true); $('piste').hidden = false; afficher(); montrer();
  try { await api('api/documents', { method: 'DELETE' }); } catch (e) { $('message').textContent = e.message; }
  // Chaque PDF est confié au serveur, qui le garde : recharger la page ne le perd pas
  await parLots(fichiers, 3, async (fichier, i) => {
    try {
      const { id } = await (await api('api/documents', { method: 'POST', body: formulaire({ fichier: [fichier, fichier.name], ordre: i }) })).json();
      docs[i] = { ...(await ouvrir(fichier)), id }; fiches[i] = { nom: fichier.name, doc: docs[i], statut: 'en attente', problemes: [] };
    } catch (e) { fiches[i] = erreur(fichier.name, e.message, 'Fichier', "Vérifier le fichier ou demander un PDF lisible à l'expéditeur."); }
    afficher(); if (i === choisi) montrer();
  });
  occupe(false); preparerTests(); memoriser();
}
const erreur = (nom, probleme, origine, conseil, autres = {}) => ({ nom, ...autres, statut: 'erreur', problemes: [probleme], explications: [{ probleme, origine, conseil }] });

// Au chargement de la page : le serveur redonne le courrier en cours et ses résultats
async function restaurer() {
  let liste;
  try { liste = await (await api('api/documents')).json(); } catch { return; }
  if (!liste.length) return;
  fiches = liste.map(r => ({ nom: r.nom, statut: 'en cours', problemes: [] })); docs = [];
  occupe(true); afficher();
  await parLots(liste, 3, async (r, i) => {
    try {
      const blob = await (await api(`api/documents/${r.id}/pdf`)).blob();
      docs[i] = { ...(await ouvrir(new File([blob], r.nom, { type: 'application/pdf' }))), id: r.id };
      if (r.fiche) docs[i].qr = r.fiche.qr ?? docs[i].qr;
      fiches[i] = r.fiche ? { ...r.fiche, doc: docs[i], controles: r.fiche.controles || [], problemes: r.fiche.problemes || [] }
        : { nom: r.nom, doc: docs[i], statut: 'en attente', problemes: [] };
    } catch (e) { fiches[i] = erreur(r.nom, e.message, 'Serveur', 'Déposer à nouveau ce PDF.'); }
  });
  traite = liste.some(r => r.fiche);
  try { const m = JSON.parse(localStorage.getItem('affichage')) || {}; if (m.choisi < fiches.length) choisi = m.choisi; if (m.vue) vue = m.vue; filtre = m.filtre ?? null; } catch {}
  occupe(false); $('csv').disabled = !traite; afficher(); montrer(); preparerTests();
}

// Ce qui reste d'une visite à l'autre dans ce navigateur : réglages et document ouvert (jamais de clé)
function memoriser() {
  try { localStorage.setItem('affichage', JSON.stringify({ service: service(), seuil: $('seuil').value, choisi, vue, filtre,
    onglet: $('ongletTests').getAttribute('aria-selected') === 'true' ? 'tests' : 'documents' })); } catch {}
}
$('fichiers').onchange = async () => { const f = [...$('fichiers').files]; $('fichiers').value = ''; await charger(f); };
addEventListener('dragover', e => { e.preventDefault(); document.body.classList.add('survol'); });
addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('survol'); });
addEventListener('drop', e => { e.preventDefault(); document.body.classList.remove('survol'); charger(e.dataTransfer.files); });

$('lancer').onclick = async () => {
  if (!verifierReglages()) return;
  ouvrirVolet(false); occupe(true); $('csv').disabled = true; traite = true;
  // Les factures déjà dans un fichier de paiement ne sont pas relues : rien ne change pour elles
  fiches = fiches.map(f => f.doc && !f.paiement ? { nom: f.nom, doc: f.doc, statut: 'en cours', problemes: [] } : f);
  afficher(); montrer();
  await parLots(fiches.slice(), 3, async (f, i) => {
    if (!f.doc || f.paiement) return;
    try { fiches[i] = await traiter(f.doc, n => { f.etape = n; avancer(); }); }
    catch (e) { fiches[i] = erreur(f.nom, e.message, 'Serveur', 'Vérifier que le conteneur tourne, puis relancer le traitement.', { doc: f.doc }); }
    afficher(); if (i === choisi) montrer();
  });
  majRegistre();
  const aVoir = fiches.findIndex(f => f.statut !== 'ok'); if (choisi === 0 && aVoir > 0) choisi = aVoir;
  afficher(); montrer(); occupe(false); $('csv').disabled = false; memoriser();
};

// La forêt de l'écran d'accueil
$('foret').innerHTML = Array.from({ length: 46 }, (_, i) => { const x = i * 31 + (i * 37 % 17), h = 58 + (i * 53 % 62), c = ['#f2b632', '#e09a1d', '#2c6a5d', '#123c35'][(i * 7 + (i >> 2)) % 4];
  return `<path fill="${c}" d="M${x} ${150 - h}l${h * .13} ${h * .32}h${-h * .05}l${h * .12} ${h * .28}h${-h * .06}l${h * .13} ${h * .28}H${x - h * .27}l${h * .13} ${-h * .28}h${-h * .06}l${h * .12} ${-h * .28}h${-h * .05}zM${x - 2} ${150 - h * .12}h4v30h-4z"/>`; }).join('');
// Registre des factures déjà traitées, gardé par le serveur pour reconnaître les doublons
function afficherRegistre(n, f = 0) {
  $('registre').textContent = n || f ? `En mémoire : ${n} facture${n > 1 ? 's' : ''} (doublons), ${f} fournisseur${f > 1 ? 's' : ''} et leur compte habituel`
    : 'Aucune facture ni fournisseur en mémoire';
  $('viderRegistre').hidden = !(n || f);
}
const majRegistre = () => fetch('api/historique').then(r => r.json()).then(r => afficherRegistre(r.factures, r.fournisseurs)).catch(() => {});
$('viderRegistre').onclick = async () => {
  if (!confirm('Vider la mémoire des factures déjà traitées et des comptes des fournisseurs ? Une facture reçue à nouveau ne sera plus reconnue comme doublon, et un changement de compte ne sera plus signalé.')) return;
  try { const r = await (await api('api/historique', { method: 'DELETE' })).json(); afficherRegistre(r.factures, r.fournisseurs); } catch (e) { $('message').textContent = e.message; }
};

fetch('api/config').then(r => r.json()).then(c => {
  CONFIG = c; $('seuil').value = c.seuil; afficherRegistre(c.factures, c.fournisseurs);
  document.querySelectorAll('.releve').forEach(b => { b.hidden = !c.releve; }); $('deconnexion').hidden = !c.connexion;
  void c.paiement ? `Fichier de paiement : compte de ${c.debiteur} configuré` : 'Fichier de paiement : ajouter DEBITEUR_IBAN (le compte de l’hôtel) dans le fichier .env';
  $('service').replaceChildren(...c.services.map(s => el('option', { value: s.id, textContent: `${s.nom} (${s.pays})` })));
  try { const m = JSON.parse(localStorage.getItem('affichage')) || {};
    if (c.services.some(s => s.id === m.service)) $('service').value = m.service;
    if (m.seuil !== undefined && m.seuil !== '') $('seuil').value = m.seuil;
    if (m.onglet === 'tests') $('ongletTests').click(); } catch {}
  etatConnexion(); verifierReglages(); restaurer();
}).catch(() => { $('message').textContent = 'Le serveur ne répond pas : recharger la page.'; });
$('seuil').onchange = memoriser;
try { $('nomPersonne').value = localStorage.getItem('nomPersonne') || ''; } catch {}
$('nomPersonne').onchange = () => { try { localStorage.setItem('nomPersonne', nomPersonne()); } catch {} };
$('deconnexion').onclick = async () => { try { await api('api/deconnexion', { method: 'POST' }); } catch {} location.reload(); };

// Relève des PDF reçus par e-mail : ils rejoignent le courrier en cours
document.querySelectorAll('.releve').forEach(b => b.onclick = async () => {
  occupe(true); $('message').className = ''; $('message').textContent = '';
  try {
    const { ajoutes } = await (await api('api/releve', { method: 'POST' })).json();
    occupe(false);
    if (!ajoutes.length) { $('message').className = 'info'; $('message').textContent = 'Aucun nouveau PDF dans la boîte e-mail.'; return; }
    await restaurer(); $('message').className = 'info'; $('message').textContent = `${ajoutes.length} PDF reçu${ajoutes.length > 1 ? 's' : ''} par e-mail, à traiter.`;
  } catch (e) { occupe(false); $('message').textContent = e.message; }
});

// Fichier de paiement pour l'e-banking (pain.001) : chaque facture n'y entre qu'une fois
$('payer').onclick = async () => {
  $('message').className = '';
  if (!CONFIG.paiement) { $('message').textContent = 'Ajouter DEBITEUR_IBAN (le compte de l’hôtel) dans le fichier .env, puis redémarrer le conteneur.'; return; }
  try {
    const a = await (await api('api/paiement')).json();
    if (!a.factures.length) { $('message').textContent = 'Aucune facture à payer.'; return; }
    const liste = a.factures.map(x => `• ${x.fournisseur || x.nom} : CHF ${chf(x.montant)}${x.echeance ? ', échéance ' + dateCH(x.echeance) : ''}`).join('\n');
    if (!confirm(`Créer le fichier de paiement pour ${a.factures.length} facture${a.factures.length > 1 ? 's' : ''}, total CHF ${chf(a.total)} ?\n\n${liste}\n\nÀ importer dans l’e-banking, qui montrera chaque paiement avant de l’exécuter. Ces factures n’entreront plus dans un autre fichier.`)) return;
    const r = await api('api/paiement', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids: a.factures.map(x => x.id) }) });
    const nom = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'paiement.xml';
    const url = URL.createObjectURL(await r.blob());
    el('a', { href: url, download: nom }).click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    const serveur = await (await api('api/documents')).json();
    for (const x of serveur) { const i = fiches.findIndex(f => f.doc?.id === x.id); if (i >= 0 && x.fiche) fiches[i] = { ...fiches[i], paiement: x.fiche.paiement }; }
    $('message').className = 'info'; $('message').textContent = `Fichier ${nom} téléchargé : à importer dans l’e-banking.`;
    afficher(); montrer();
  } catch (e) { $('message').textContent = e.message; }
};
afficher();

$('csv').onclick = () => {
  const cellule = v => { let s = String(v ?? ''); if (typeof v === 'string' && /^[=+\-@\t]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
  const entetes = ['Document', 'Type', 'Fournisseur', 'Date', 'Numéro', 'Échéance ou validité', 'HT', 'TVA', 'TTC', 'IBAN', 'Référence', 'Lignes', 'Statut', 'À vérifier'];
  const lignes = fiches.map(f => { const d = f.d || {}, qr = f.type === 'facture' ? f.doc?.qr : null;
    return [f.nom, f.type, d.fournisseur, dateCH(d.date), d.numero, f.type === 'offre' ? dateCH(finValidite(d)) : dateCH(d.echeance), d.montant_ht, d.tva, d.montant_ttc, qr?.iban, qr?.reference && qr.reference + ' ',
      d.lignes?.map(l => `${l.designation} : ${l.quantite ?? '?'} × ${chf(l.prix_unitaire ?? l.prix_total)}`).join(' | '), f.statut, f.problemes.join(' | ')]; });
  const url = URL.createObjectURL(new Blob(['﻿' + [entetes, ...lignes].map(l => l.map(cellule).join(';')).join('\r\n')], { type: 'text/csv' }));
  el('a', { href: url, download: 'documents.csv' }).click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
};

/* ============ 8. BONUS : JEU DE RÉFÉRENCE ET STABILITÉ ============ */

const CHAMPS = {
  facture: [['fournisseur', 'Fournisseur'], ['date', 'Date', 'date'], ['numero', 'Numéro'], ['montant_ht', 'HT', 'number'], ['tva', 'TVA', 'number'], ['montant_ttc', 'TTC', 'number']],
  offre: [['fournisseur', 'Fournisseur'], ['date', 'Date', 'date'], ['validite', 'Valable jusqu’au', 'date'], ['nb_lignes', 'Nombre de lignes', 'number'], ['montant_ttc', 'TTC', 'number']],
  autre: [],
};
let references = [], dernier = null;
try { references = JSON.parse(localStorage.getItem('references')) || []; } catch {}
const garder = () => { try { localStorage.setItem('references', JSON.stringify(references)); } catch {} };

function preparerTests() {
  const noms = docs.filter(Boolean).map(d => d.nom); if (!noms.length) return;
  const cinq = noms.find(n => /^0?5\D/.test(n)) || noms[0], defaut = [...new Set([cinq, ...noms])];
  for (let i = 0; i < Math.min(3, noms.length); i++)
    if (!references[i] || !noms.includes(references[i].nom))
      references[i] = { nom: defaut.find(n => !references.some(r => r?.nom === n)) || noms[i], type: 'facture', v: {} };
  references = references.slice(0, Math.min(3, noms.length));
  $('docStable').replaceChildren(...noms.map(n => el('option', { value: n, textContent: n }))); $('docStable').value = cinq;
  dessinerReferences(noms);
}

function dessinerReferences(noms = docs.filter(Boolean).map(d => d.nom)) {
  const liste = (nom, valeurs, choisie, change) => { const s = el('select', { ariaLabel: nom, onchange: () => change(s.value) }, ...valeurs.map(v => el('option', { value: v, textContent: v }))); s.value = choisie; return s; };
  const lu = (r, champ) => { const c = dernier?.find(c => c.doc === r.nom && c.champ === champ);
    return el('span', { className: 'lu' + (c ? (c.bon ? ' juste' : ' faux') : ''), textContent: c ? (c.bon ? 'juste' : `lu : ${c.lu === '' ? 'rien' : c.lu}`) : '' }); };
  $('refs').replaceChildren(...references.map(r => el('div', { className: 'ref' },
    el('div', { className: 'choix' },
      liste('Document', noms, r.nom, v => { r.nom = v; r.v = {}; dernier = null; garder(); dessinerReferences(noms); }),
      liste('Type', Object.keys(CHAMPS), r.type, v => { r.type = v; dernier = null; garder(); dessinerReferences(noms); })),
    ...CHAMPS[r.type].map(([cle, nom, type]) => { const i = el('input', { type: type || 'text', ariaLabel: nom, value: r.v[cle] ?? '', oninput: () => { r.v[cle] = i.value; garder(); } });
      if (type === 'number') i.step = 'any'; return el('label', { className: 'champ' }, el('span', { textContent: nom }), i, lu(r, nom)); }),
    dernier ? el('div', { className: 'champ' }, el('span', { textContent: 'Type' }), el('span', { textContent: r.type }), lu(r, 'Type')) : null)));
}

const valeurLue = (l, cle) => cle === 'validite' ? finValidite(l.d) : cle === 'nb_lignes' ? l.d.lignes?.length : l.d[cle];
function egal(lu, attendu, type) {
  if (type === 'number') return lu != null && Math.abs(lu - Number(attendu)) < 0.005;
  return type === 'date' ? lu === attendu : simple(lu) === simple(attendu);
}

async function testReference() {
  const resultats = [];
  await parLots(references, 3, async (r, i) => {
    const l = await lire(docs.find(d => d?.nom === r.nom)), attendus = CHAMPS[r.type].filter(([c]) => (r.v[c] ?? '') !== '');
    resultats[i] = [{ doc: r.nom, champ: 'Type', attendu: r.type, lu: l.type ?? 'à trier à la main', bon: l.type === r.type },
      ...attendus.map(([cle, nom, type]) => { const lu = l.d ? valeurLue(l, cle) : null; return { doc: r.nom, champ: nom, attendu: r.v[cle], lu: lu ?? '', bon: egal(lu, r.v[cle], type) }; })];
  });
  return resultats.flat();
}

async function testStabilite(nom) {
  const doc = docs.find(d => d?.nom === nom); let faits = 0;
  const lectures = await parLots(Array(10).fill(doc), 2, async d => {
    const l = await lire(d); $('avancement').textContent = `Relecture ${++faits} / 10`; return JSON.stringify([l.type, l.d]); });
  const compte = {}; lectures.forEach(l => compte[l] = (compte[l] || 0) + 1);
  return Math.max(...Object.values(compte));
}

const historique = [];
$('lancerTests').onclick = async () => {
  if (!verifierReglages()) return;
  if (!references.some(r => CHAMPS[r.type].some(([c]) => (r.v[c] ?? '') !== ''))) { $('avancement').textContent = "Notez d'abord les bonnes réponses."; return; }
  occupe(true); $('avancement').textContent = 'Jeu de référence';
  try {
    const modele = nomModele(), nom = $('docStable').value;
    const champs = await testReference(), stable = await testStabilite(nom);
    historique.unshift({ modele, champs, stable, nom }); dernier = champs; $('avancement').textContent = ''; dessinerReferences();
    const td = t => el('td', { textContent: t });
    $('scores').replaceChildren(el('table', {}, el('thead', {}, el('tr', {}, ...['Modèle', 'Champs justes', 'Réponses identiques', 'Document relu'].map(t => el('th', { textContent: t })))),
      el('tbody', {}, ...historique.map(h => el('tr', {}, td(h.modele), td(`${h.champs.filter(c => c.bon).length} sur ${h.champs.length}`), td(`${h.stable} sur 10`), td(h.nom))))));
  } catch (e) { $('avancement').textContent = e.message; }
  occupe(false);
};
