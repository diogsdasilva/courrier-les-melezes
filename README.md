# Les Mélèzes, courrier entrant

Application de tri du courrier de l'Hôtel Les Mélèzes SA (exercice « Le pipeline de documents », Brevet fédéral AI Business Specialist, module 2).

Elle trie chaque PDF (facture, offre ou autre), lit le QR-facture sans IA, extrait les données avec un modèle et calcule un statut « ok » ou « à vérifier ».

## Fonctionnalités

- Tri, lecture du QR-facture sans IA, extraction, contrôles et statut calculé par le programme (consigne de l'exercice).
- Raison de chaque problème : origine et marche à suivre.
- Doublons : un doublon certain (même fichier, même référence QR, même numéro et montant) est ignoré et ne sera pas payé ; un doublon probable reste « à vérifier ».
- Fournisseurs connus : alerte de fraude si un fournisseur connu demande soudain à être payé sur un autre compte.
- Valider, corriger ou classer un document à la main, signé du nom de la personne.
- Échéance de chaque facture, factures en retard en tête.
- Fichier de paiement pain.001 pour l'e-banking (`DEBITEUR_IBAN` dans `.env`) ; une facture n'y entre qu'une fois.
- Relève des PDF reçus par e-mail (IMAP, réglages `IMAP_*`).
- Connexion par mot de passe (`MOT_DE_PASSE`), pour une mise en ligne.

## Architecture

Une seule application, dans un seul conteneur :

- **Back-end** (Python, FastAPI) : reçoit le PDF, lit le texte et le QR-facture (pypdfium2 et zxing-cpp), appelle le modèle, fait les contrôles et renvoie le résultat de chaque étape.
- **Front-end** (HTML et JavaScript, servi par le back-end) : dépose les PDF, les affiche avec pdf.js et montre le tableau, le parcours de chaque document et les tests.

Le navigateur ne parle qu'au back-end. Les clés restent dans le fichier `.env` du serveur : elles ne passent jamais par le navigateur, le code ou GitHub.

Le serveur garde les PDF déposés, leurs résultats et la liste des factures déjà traitées dans le volume Docker `donnees`. Recharger la page ou redémarrer le conteneur ne perd rien.

| Étape | Où | Outil |
|---|---|---|
| Ouvrir | serveur | pypdfium2 (texte), zxing-cpp (QR-facture) |
| Trier | serveur | OpenAI, API Decisions, ou Infomaniak, chat completions |
| Extraire | serveur | OpenAI, API Responses avec le PDF, ou Infomaniak avec le texte |
| Contrôler | serveur | calculs du programme, sans IA |
| Ranger | serveur et navigateur | doublons (registre des factures déjà traitées), tableau, filtres, export CSV |

## Utiliser l'application

### En ligne, sans rien installer (GitHub Codespaces)

L'application tourne dans un conteneur Docker sur les serveurs de GitHub. Les clés sont les secrets Codespaces du dépôt : elles ne sont jamais dans le code.

1. Une seule fois : dans **Settings › Secrets and variables › Codespaces** du dépôt, ajouter `MOT_DE_PASSE` (obligatoire), `OPENAI_API_KEY` et/ou `INFOMANIAK_TOKEN` + `INFOMANIAK_PRODUCT_ID`, et au besoin `DEBITEUR_IBAN`.
2. **Code › Codespaces › Create codespace on main**. L'application se construit et démarre toute seule (quelques minutes la première fois).
3. Onglet **Ports** : clic droit sur le port 8000 › **Port Visibility › Public**, puis copier l'adresse (`https://…-8000.app.github.dev`).
4. Partager l'adresse et le mot de passe. Tout le monde utilise le même courrier et les clés du dépôt.

Le Codespace s'arrête après un temps d'inactivité (réglable dans les paramètres GitHub) et consomme le quota gratuit du compte. Pour le relancer : **Code › Codespaces**, puis le Codespace existant ; les données sont conservées.

### Sur son propre ordinateur (Docker)

Il faut [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows : avec WSL).

1. Télécharger le dépôt (**Code › Download ZIP**) ou `git clone`.
2. Copier `.env.example` en `.env` et y mettre sa propre clé OpenAI, son jeton Infomaniak, ou les deux.
3. Dans le dossier : `docker compose up --build`, puis ouvrir [http://localhost:8000](http://localhost:8000).

Pour arrêter : `Ctrl+C`, puis `docker compose down`. Les données restent dans le volume ; `docker compose down -v` les efface.

L'image est aussi publiée par GitHub à chaque modification : `ghcr.io/diogsdasilva/courrier-les-melezes:latest`.

### Première version (une seule page HTML)

La version de l'exercice en une seule page, où l'on colle sa clé OpenAI, reste en ligne sur [GitHub Pages](https://diogsdasilva.github.io/courrier-les-melezes/) (fichier `index.html` à la racine).

## Fichiers

- `app/main.py` : les adresses de l'API, les protections et l'enchaînement des étapes
- `app/courrier.py` : le courrier en cours, gardé pour survivre au rechargement de la page
- `app/historique.py` : le registre des factures déjà traitées (doublons)
- `app/paiement.py` : le fichier de paiement pain.001
- `app/releve.py` : la relève des e-mails
- `app/acces.py` : la connexion par mot de passe
- `app/normaliser.py` : remet la réponse du modèle dans la forme attendue avant les contrôles
- `app/pdf.py` : lecture du PDF et du QR-facture
- `app/ia.py` : appels à OpenAI et à Infomaniak
- `app/controles.py` : les contrôles (IBAN, référence, montants, validité, lignes)
- `app/demandes.py` : les consignes données au modèle et les schémas JSON
- `app/reglages.py` : les réglages lus dans `.env`
- `.devcontainer/` : le lancement automatique dans GitHub Codespaces
- `.github/workflows/` : tests et publication de l'image Docker à chaque modification
- `static/` : le front-end, avec pdf.js et la police en local (aucun appel à un CDN)

## API

Toute requête qui modifie quelque chose doit porter l'en-tête `X-Melezes: 1`.

- `GET /api/config` : services configurés, modèles et seuil (jamais les clés)
- `GET /api/documents`, `POST /api/documents`, `DELETE /api/documents` : le courrier en cours
- `GET /api/documents/{id}/pdf` : un PDF déposé
- `POST /api/traiter` : un document (`document`), le service (`openai` ou `infomaniak`) et le seuil ; renvoie une ligne JSON par étape, puis la fiche finale
- `GET /api/historique`, `DELETE /api/historique` : le registre des doublons
- `GET /sante` : état du service

## Sécurité

- Clés uniquement dans `.env`, jamais dans l'image, le code ou le navigateur.
- Port ouvert seulement sur l'ordinateur (`127.0.0.1`), noms d'hôte limités (`HOTES_AUTORISES`).
- En-tête `X-Melezes` obligatoire pour modifier : un autre site ne peut pas dépenser le crédit IA ni effacer les données.
- Seuls les PDF sont acceptés (10 Mo, 20 pages au plus), lus un par un ; noms de fichiers nettoyés.
- Les contrôles sont faits par le programme : un PDF qui essaie de manipuler le modèle ne peut pas obtenir un « ok ».
- Conteneur sans droits d'administration, en lecture seule, sans privilèges Linux.
- Politique de sécurité du navigateur stricte (CSP) : aucun script extérieur, aucun code injecté.

## Tests

`tests/` contient 35 tests automatiques avec un faux service IA : les 8 documents du cours, la mémoire, les doublons, les nouvelles fonctionnalités, et 15 tests de sécurité (fichiers piégés, attaques depuis un autre site, injection dans le PDF, charge).

```
pip install -r requirements.txt pytest reportlab segno pikepdf
python -m pytest tests
```
