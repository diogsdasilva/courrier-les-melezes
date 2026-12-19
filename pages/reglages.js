// Réglages propres à la version GitHub Pages : les champs du service choisi, et ce qui peut être gardé d'une visite à l'autre.
// Les clés ne sont jamais enregistrées (consigne de l'exercice) ; le reste l'est dans ce navigateur.
const $ = id => document.getElementById(id);
const garder = ['produit', 'modeleIk', 'ibanHotel'];
for (const id of garder) {
  try { $(id).value = localStorage.getItem('reglage-' + id) || ''; } catch {}
  $(id).addEventListener('change', () => { try { localStorage.setItem('reglage-' + id, $(id).value.trim()); } catch {} });
}
// Les champs de clé ne s'affichent que si la personne choisit d'utiliser sa propre clé
let propre = false;
const montrerChamps = () => document.querySelectorAll('.ia').forEach(l => { l.hidden = !propre || !l.classList.contains($('service').value || 'openai'); });
$('service').addEventListener('change', montrerChamps);
new MutationObserver(montrerChamps).observe($('service'), { childList: true });
montrerChamps();

// Écran d'entrée : le mot de passe de l'application suffit (les clés de l'hôtel restent dans le relais).
// « Utiliser ma propre clé » le ferme pour coller une clé dans les réglages.
const connecte = window.melezes.connecte();
document.querySelectorAll('.ia').forEach(l => l.classList.toggle('cache', connecte));
if (connecte) {
  document.querySelectorAll('.ia').forEach(l => { l.hidden = true; });
  $('service').addEventListener('change', () => document.querySelectorAll('.ia').forEach(l => { l.hidden = true; }));
  new MutationObserver(() => document.querySelectorAll('.ia').forEach(l => { l.hidden = true; })).observe($('service'), { childList: true });
} else {
  try { sessionStorage.removeItem('propreCle'); } catch {}
  $('entree').hidden = false;
  $('ouvrirEntree').hidden = false;
  $('ouvrirEntree').onclick = () => { $('entree').hidden = false; $('motDePasse').focus(); };
}
$('formEntree').onsubmit = async e => {
  e.preventDefault(); $('entrer').disabled = true; $('erreurEntree').textContent = '';
  try { await window.melezes.connecter($('motDePasse').value); location.reload(); }
  catch (err) { $('erreurEntree').textContent = err.message; $('motDePasse').select(); }
  finally { $('entrer').disabled = false; }
};
$('propreCle').onclick = () => { propre = true; montrerChamps(); $('entree').hidden = true; $('ouvrirEntree').hidden = false; };
