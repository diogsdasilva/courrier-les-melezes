// Page de connexion : le mot de passe part au serveur, qui pose un cookie de session illisible par la page
document.getElementById('formulaire').addEventListener('submit', async e => {
  e.preventDefault();
  const bouton = document.getElementById('entrer'), erreur = document.getElementById('erreur');
  bouton.disabled = true; erreur.textContent = '';
  try {
    const r = await fetch('/api/connexion', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Melezes': '1' },
      body: JSON.stringify({ mot_de_passe: document.getElementById('motDePasse').value }) });
    if (r.ok) { location.replace('/'); return; }
    erreur.textContent = (await r.json().catch(() => ({}))).detail || 'Connexion impossible';
  } catch { erreur.textContent = 'Le serveur ne répond pas'; }
  bouton.disabled = false;
});
