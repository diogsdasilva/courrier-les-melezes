// Réglages propres à la version GitHub Pages : les champs du service choisi, et ce qui peut être gardé d'une visite à l'autre.
// Les clés ne sont jamais enregistrées (consigne de l'exercice) ; le reste l'est dans ce navigateur.
const $ = id => document.getElementById(id);
const garder = ['produit', 'modeleIk', 'ibanHotel'];
for (const id of garder) {
  try { $(id).value = localStorage.getItem('reglage-' + id) || ''; } catch {}
  $(id).addEventListener('change', () => { try { localStorage.setItem('reglage-' + id, $(id).value.trim()); } catch {} });
}
const montrerChamps = () => document.querySelectorAll('.ia').forEach(l => { l.hidden = !l.classList.contains($('service').value || 'openai'); });
$('service').addEventListener('change', montrerChamps);
new MutationObserver(montrerChamps).observe($('service'), { childList: true });
montrerChamps();
