"""Construit la version GitHub Pages (index.html à la racine et pages/app.js) à partir de la version Docker (static/).

À relancer après chaque modification de static/index.html ou static/app.js :  python3 pages/construire.py
"""
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
STATIC, PAGES = RACINE / "static", RACINE / "pages"


def remplacer(texte, avant, apres):
    if avant not in texte:
        raise SystemExit(f"Introuvable dans la source : {avant[:60]!r}")
    return texte.replace(avant, apres)


REGLAGES_IA = """<button class="bouton principal" id="ouvrirEntree" type="button" hidden>Se connecter avec le mot de passe</button>
      <label>Service IA<select id="service"></select></label>
      <label class="ia openai">Clé OpenAI<input type="password" id="cle" autocomplete="off" spellcheck="false" placeholder="sk-…"></label>
      <label class="ia infomaniak" hidden>Jeton Infomaniak<input type="password" id="jeton" autocomplete="off" spellcheck="false"></label>
      <label class="ia infomaniak" hidden>Numéro du produit AI Tools<input id="produit" inputmode="numeric" autocomplete="off"></label>
      <label class="ia infomaniak" hidden>Modèle<input id="modeleIk" autocomplete="off" placeholder="mistralai/Ministral-3-14B-Instruct-2512"></label>
      <p class="note ia openai infomaniak">La clé reste dans cette page : elle n’est jamais enregistrée et disparaît quand l’onglet se ferme.</p>"""

ENTREE = """<div class="entree" id="entree" hidden>
  <form id="formEntree">
    <h2>Les Mélèzes, courrier entrant</h2>
    <label>Mot de passe de l’application<input type="password" id="motDePasse" autocomplete="current-password" required autofocus></label>
    <p class="note erreur" id="erreurEntree" role="alert"></p>
    <button class="bouton principal" type="submit" id="entrer">Entrer</button>
    <button class="lien" type="button" id="propreCle">Utiliser ma propre clé à la place</button>
  </form>
</div>"""
STYLE_ENTREE = """.entree{position:fixed;inset:0;z-index:50;display:grid;place-items:center;background:rgba(18,60,53,.55);backdrop-filter:blur(3px)}
.entree[hidden]{display:none}
.entree form{background:#fff;border-radius:16px;padding:32px;width:min(420px,92vw);display:grid;gap:14px;box-shadow:0 20px 60px rgba(0,0,0,.25)}
.entree h2{margin:0 0 4px;font-size:20px}
.entree label{display:grid;gap:6px;font-size:14px}
.entree input{font:inherit;padding:10px 12px;border:1px solid #cfd8d4;border-radius:10px}
.entree .erreur{color:#b3261e;margin:0;min-height:1em}
.entree .lien{background:none;border:0;color:#2c6a5d;text-decoration:underline;cursor:pointer;font:inherit;font-size:14px}"""

page = (STATIC / "index.html").read_text(encoding="utf-8")
page = remplacer(page, 'href="/favicon.svg"', 'href="static/favicon.svg"')
page = remplacer(page, 'url("/vendor/', 'url("static/vendor/')
page = remplacer(page, 'class="marque" href="/"', 'class="marque" href="./"')
page = remplacer(page, '<label>Service IA<select id="service"></select></label>', REGLAGES_IA)
page = remplacer(page, '<p class="note" id="etatPaiement"></p>',
                 '<label>IBAN du compte de l’hôtel, pour le fichier de paiement<input id="ibanHotel" autocomplete="off" spellcheck="false" placeholder="CH.."></label>')
page = page.replace('<header', ENTREE + '\n<header', 1)
page = remplacer(page, '</style>', STYLE_ENTREE + '\n</style>')
page = remplacer(page, '<script type="module" src="/app.js"></script>',
                 '<script src="pages/jsQR.js"></script>\n<script type="module" src="pages/serveur.js"></script>\n'
                 '<script type="module" src="pages/app.js"></script>\n<script type="module" src="pages/reglages.js"></script>')
# Numéro de version sur chaque script : le navigateur reprend toujours la dernière version, jamais un fichier gardé en cache
import hashlib
version = hashlib.sha256("".join((PAGES / n).read_text(encoding="utf-8") for n in ["serveur.js", "reglages.js"]).encode() + (STATIC / "app.js").read_bytes()).hexdigest()[:10]
for n in ["jsQR.js", "serveur.js", "app.js", "reglages.js"]:
    page = page.replace(f'src="pages/{n}"', f'src="pages/{n}?v={version}"')
(RACINE / "index.html").write_text(page, encoding="utf-8")

code = (STATIC / "app.js").read_text(encoding="utf-8")
code = remplacer(code, "from '/vendor/pdf.min.mjs'", "from '../static/vendor/pdf.min.mjs'")
code = remplacer(code, "workerSrc = '/vendor/pdf.worker.min.mjs'", "workerSrc = new URL('../static/vendor/pdf.worker.min.mjs', import.meta.url).href")
code = remplacer(code, "fetch('/api/", "fetch('api/")
code = code.replace("api('/api/", "api('api/").replace("api(`/api/", "api(`api/")
code = remplacer(code, """$('message').textContent = CONFIG.services.length ? '' : "Aucun service IA n'est configuré sur le serveur : ajoutez une clé dans le fichier .env, puis redémarrez le conteneur.";""",
                 """const manque = service() === 'openai' ? !$('cle').value.trim() : !$('jeton').value.trim() || !$('produit').value.trim();
  if (window.melezes?.connecte()) { $('message').textContent = ''; return true; }
  $('message').textContent = manque ? 'Se connecter avec le mot de passe de l’application.' : '';
  if (manque) document.getElementById('entree').hidden = false;""")
code = code.replace("vérifier que le conteneur tourne", "recharger la page")
code = remplacer(code, "$('etatPaiement').textContent =", "void")
(PAGES / "app.js").write_text("// Fichier construit par pages/construire.py à partir de static/app.js : ne pas modifier ici.\n" + code, encoding="utf-8")
print("Version GitHub Pages construite.")
