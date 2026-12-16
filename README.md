# Les Mélèzes, courrier entrant

Exercice : une page qui trie les factures, les offres et les lettres d'un hôtel fictif, en tire les informations utiles et les contrôle.

**Ouvrir l'application :** https://diogsdasilva.github.io/courrier-les-melezes/

1. Ajouter sa propre clé OpenAI (bouton en haut à droite). Elle n'est ni enregistrée ni partagée.
2. Déposer des PDF, puis cliquer sur « Traiter ».

| Étape | Technique |
|---|---|
| Ouvrir | pdf.js pour le texte, jsQR pour le QR-facture, sans IA |
| Trier | API Decisions, `gpt-6-luna` |
| Extraire | API Responses, `gpt-6-luna`, réponse imposée par un schéma JSON |
| Contrôler | Calculs du programme, sans IA |

Les documents déposés sont envoyés au service IA choisi. Ne pas y mettre de vrais documents confidentiels.
