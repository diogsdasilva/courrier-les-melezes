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


REGLAGES_IA = """<label>Service IA<select id="service"></select></label>
      <label class="ia openai">Clé OpenAI<input type="password" id="cle" autocomplete="off" spellcheck="false" placeholder="sk-…"></label>
      <label class="ia infomaniak" hidden>Jeton Infomaniak<input type="password" id="jeton" autocomplete="off" spellcheck="false"></label>
      <label class="ia infomaniak" hidden>Numéro du produit AI Tools<input id="produit" inputmode="numeric" autocomplete="off"></label>
      <label class="ia infomaniak" hidden>Modèle<input id="modeleIk" autocomplete="off" placeholder="mistralai/Ministral-3-14B-Instruct-2512"></label>
      <p class="note">La clé reste dans cette page : elle n’est jamais enregistrée et disparaît quand l’onglet se ferme.</p>"""

page = (STATIC / "index.html").read_text(encoding="utf-8")
page = remplacer(page, 'href="/favicon.svg"', 'href="static/favicon.svg"')
page = remplacer(page, 'url("/vendor/', 'url("static/vendor/')
page = remplacer(page, 'class="marque" href="/"', 'class="marque" href="./"')
page = remplacer(page, '<label>Service IA<select id="service"></select></label>', REGLAGES_IA)
page = remplacer(page, '<p class="note" id="etatPaiement"></p>',
                 '<label>IBAN du compte de l’hôtel, pour le fichier de paiement<input id="ibanHotel" autocomplete="off" spellcheck="false" placeholder="CH.."></label>')
page = remplacer(page, '<script type="module" src="/app.js"></script>',
                 '<script src="pages/jsQR.js"></script>\n<script type="module" src="pages/serveur.js"></script>\n'
                 '<script type="module" src="pages/app.js"></script>\n<script type="module" src="pages/reglages.js"></script>')
(RACINE / "index.html").write_text(page, encoding="utf-8")

code = (STATIC / "app.js").read_text(encoding="utf-8")
code = remplacer(code, "from '/vendor/pdf.min.mjs'", "from '../static/vendor/pdf.min.mjs'")
code = remplacer(code, "workerSrc = '/vendor/pdf.worker.min.mjs'", "workerSrc = new URL('../static/vendor/pdf.worker.min.mjs', import.meta.url).href")
code = remplacer(code, "fetch('/api/", "fetch('api/")
code = code.replace("api('/api/", "api('api/").replace("api(`/api/", "api(`api/")
code = remplacer(code, """$('message').textContent = CONFIG.services.length ? '' : "Aucun service IA n'est configuré sur le serveur : ajoutez une clé dans le fichier .env, puis redémarrez le conteneur.";""",
                 """const manque = service() === 'openai' ? !$('cle').value.trim() : !$('jeton').value.trim() || !$('produit').value.trim();
  $('message').textContent = manque ? (service() === 'openai' ? 'Coller votre clé OpenAI dans les réglages.' : 'Indiquer le jeton et le numéro du produit Infomaniak dans les réglages.') : '';
  if (manque) ouvrirVolet(true);""")
code = code.replace("vérifier que le conteneur tourne", "recharger la page")
code = remplacer(code, "$('etatPaiement').textContent =", "void")
(PAGES / "app.js").write_text("// Fichier construit par pages/construire.py à partir de static/app.js : ne pas modifier ici.\n" + code, encoding="utf-8")
print("Version GitHub Pages construite.")
