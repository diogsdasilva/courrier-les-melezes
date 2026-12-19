// Relais Cloudflare de la version GitHub Pages (compte Cloudflare privé de Diogo Da Silva).
// 1. Avec le mot de passe de l'application, il appelle OpenAI et Infomaniak avec les clés gardées dans ses secrets :
//    les clés ne sont jamais envoyées au navigateur. Secrets : MOT_DE_PASSE, OPENAI_API_KEY, INFOMANIAK_TOKEN, INFOMANIAK_PRODUCT_ID.
// 2. Sans mot de passe, il transmet à Infomaniak le jeton collé par la personne (Infomaniak refuse les appels venant d'une page web).
const ORIGINES = ['https://diogsdasilva.github.io'];
const ANCIEN = /^\/2\/ai\/\d+\/openai\/v1\/(chat\/completions|models)$/;
const OPENAI = /^\/openai\/v1\/(decisions|responses|models)$/;
const DUREE = 12 * 3600, TAILLE_MAX = 15e6;
const MODELE_IK = 'mistralai/Ministral-3-14B-Instruct-2512';
const texte = new TextEncoder();

const b64 = o => btoa(String.fromCharCode(...new Uint8Array(o))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
async function cle(env) {
  const graine = await crypto.subtle.digest('SHA-256', texte.encode('melezes|' + env.MOT_DE_PASSE + '|' + (env.OPENAI_API_KEY || '') + (env.INFOMANIAK_TOKEN || '')));
  return crypto.subtle.importKey('raw', graine, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
}
async function signer(env, fin) { return fin + '.' + b64(await crypto.subtle.sign('HMAC', await cle(env), texte.encode(String(fin)))); }
async function valide(env, jeton) {
  const [fin, sig] = String(jeton || '').split('.');
  if (!env.MOT_DE_PASSE || !/^\d+$/.test(fin || '') || Number(fin) < Date.now() / 1000 || !sig) return false;
  const octets = Uint8Array.from(atob(sig.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
  return crypto.subtle.verify('HMAC', await cle(env), octets, texte.encode(fin));
}
async function memeTexte(a, b) {  // comparaison à durée constante
  const [x, y] = await Promise.all([a, b].map(s => crypto.subtle.digest('SHA-256', texte.encode(String(s)))));
  const u = new Uint8Array(x), v = new Uint8Array(y); let d = 0; for (let i = 0; i < u.length; i++) d |= u[i] ^ v[i]; return d === 0;
}
const services = env => [
  ...(env.OPENAI_API_KEY ? [{ id: 'openai' }] : []),
  ...(env.INFOMANIAK_TOKEN && env.INFOMANIAK_PRODUCT_ID ? [{ id: 'infomaniak', modele: env.INFOMANIAK_MODEL || MODELE_IK }] : []),
];

export default {
  async fetch(req, env) {
    const origine = req.headers.get('Origin') || '';
    const cors = { 'Access-Control-Allow-Origin': ORIGINES.includes(origine) ? origine : ORIGINES[0], 'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Acces',
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Max-Age': '86400', 'Vary': 'Origin' };
    const json = (o, code = 200) => new Response(JSON.stringify(o), { status: code, headers: { ...cors, 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
    const refus = (code, message) => json({ error: { message } }, code);
    if (!ORIGINES.includes(origine)) return refus(403, 'Origine non autorisée');
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (Number(req.headers.get('Content-Length') || 0) > TAILLE_MAX) return refus(413, 'Document trop volumineux');
    const url = new URL(req.url);
    const transmettre = async (cible, entetes) => {
      const r = await fetch(cible, { method: req.method, headers: { ...entetes, 'Content-Type': 'application/json' }, body: req.method === 'POST' ? req.body : undefined });
      const h = new Headers(cors); for (const n of ['Content-Type', 'Retry-After']) if (r.headers.get(n)) h.set(n, r.headers.get(n));
      return new Response(r.body, { status: r.status, headers: h });
    };

    if (url.pathname === '/connexion' && req.method === 'POST') {
      if (!env.MOT_DE_PASSE) return refus(503, 'Le mot de passe de l’application n’est pas encore configuré');
      const { mot_de_passe } = await req.json().catch(() => ({}));
      if (!(await memeTexte(mot_de_passe || '', env.MOT_DE_PASSE))) {
        await new Promise(f => setTimeout(f, 1500));  // ralentit les essais à la chaîne
        return refus(401, 'Mot de passe incorrect');
      }
      const fin = Math.floor(Date.now() / 1000) + DUREE;
      return json({ jeton: await signer(env, fin), fin, services: services(env) });
    }

    if (OPENAI.test(url.pathname) || url.pathname === '/infomaniak/chat') {
      if (!['GET', 'POST'].includes(req.method)) return refus(405, 'Méthode non autorisée');
      if (!(await valide(env, req.headers.get('X-Acces')))) return refus(401, 'Session expirée : reconnectez-vous avec le mot de passe de l’application');
      if (url.pathname === '/infomaniak/chat') {
        if (!env.INFOMANIAK_TOKEN || !env.INFOMANIAK_PRODUCT_ID) return refus(503, 'Infomaniak n’est pas configuré dans le relais');
        return transmettre(`https://api.infomaniak.com/2/ai/${env.INFOMANIAK_PRODUCT_ID}/openai/v1/chat/completions`, { Authorization: 'Bearer ' + env.INFOMANIAK_TOKEN });
      }
      if (!env.OPENAI_API_KEY) return refus(503, 'OpenAI n’est pas configuré dans le relais');
      return transmettre('https://api.openai.com' + url.pathname.slice('/openai'.length), { Authorization: 'Bearer ' + env.OPENAI_API_KEY });
    }

    if (ANCIEN.test(url.pathname) && ['GET', 'POST'].includes(req.method))
      return transmettre('https://api.infomaniak.com' + url.pathname, { Authorization: req.headers.get('Authorization') || '' });
    return refus(404, 'Adresse non autorisée');
  }
};
