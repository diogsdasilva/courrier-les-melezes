"""Réglages lus dans les variables d'environnement (fichier .env). Les clés ne quittent jamais le serveur."""
import os

OPENAI_CLE = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODELE = os.getenv("OPENAI_MODEL", "gpt-6-luna").strip()
OPENAI_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

INFOMANIAK_JETON = os.getenv("INFOMANIAK_TOKEN", "").strip()
INFOMANIAK_PRODUIT = os.getenv("INFOMANIAK_PRODUCT_ID", "").strip()
INFOMANIAK_MODELE = os.getenv("INFOMANIAK_MODEL", "mistralai/Ministral-3-14B-Instruct-2512").strip()
INFOMANIAK_URL = os.getenv("INFOMANIAK_BASE_URL", "https://api.infomaniak.com").rstrip("/")

DOSSIER_DONNEES = os.getenv("DOSSIER_DONNEES", "/donnees")
SEUIL = float(os.getenv("SEUIL_CONFIANCE", "0.8"))
TAILLE_MAX = int(os.getenv("TAILLE_MAX_MO", "10")) * 1024 * 1024
PAGES_MAX = int(os.getenv("PAGES_MAX", "20"))
APPELS_MAX = int(os.getenv("APPELS_IA_SIMULTANES", "4"))  # limite les appels à l'IA en parallèle, pour le crédit et les quotas
DOCUMENTS_MAX = int(os.getenv("DOCUMENTS_MAX", "200"))  # nombre de PDF gardés dans le courrier en cours
# Noms d'hôte acceptés : protège contre les sites qui tenteraient d'utiliser l'application à distance (DNS rebinding)
HOTES = [h.strip() for h in os.getenv("HOTES_AUTORISES", "localhost,127.0.0.1").split(",") if h.strip()]


def services():
    """Les services IA réellement configurés, dans l'ordre de préférence."""
    liste = []
    if OPENAI_CLE:
        liste.append({"id": "openai", "nom": "OpenAI", "modele": OPENAI_MODELE, "pays": "États-Unis"})
    if INFOMANIAK_JETON and INFOMANIAK_PRODUIT:
        liste.append({"id": "infomaniak", "nom": "Infomaniak", "modele": INFOMANIAK_MODELE, "pays": "Suisse"})
    return liste

# Fichier de paiement : le compte de l'hôtel qui paie
DEBITEUR_NOM = os.getenv("DEBITEUR_NOM", "Hôtel Les Mélèzes SA").strip()
DEBITEUR_IBAN = os.getenv("DEBITEUR_IBAN", "").replace(" ", "").strip().upper()
DEBITEUR_BIC = os.getenv("DEBITEUR_BIC", "").strip().upper()

# Relève des PDF reçus par e-mail (IMAP). Vide = fonction désactivée.
IMAP_HOTE = os.getenv("IMAP_HOTE", "").strip()
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))
IMAP_UTILISATEUR = os.getenv("IMAP_UTILISATEUR", "").strip()
IMAP_MOT_DE_PASSE = os.getenv("IMAP_MOT_DE_PASSE", "")
IMAP_DOSSIER = os.getenv("IMAP_DOSSIER", "INBOX").strip()
RELEVE_MINUTES = int(os.getenv("RELEVE_MINUTES", "0"))  # 0 = seulement avec le bouton

# Connexion par mot de passe. Vide = pas de connexion (application sur son propre ordinateur).
MOT_DE_PASSE = os.getenv("MOT_DE_PASSE", "")
COOKIE_SECURISE = os.getenv("COOKIE_SECURISE", "0") == "1"  # 1 derrière HTTPS (VPS)


def releve_active():
    return bool(IMAP_HOTE and IMAP_UTILISATEUR and IMAP_MOT_DE_PASSE)
