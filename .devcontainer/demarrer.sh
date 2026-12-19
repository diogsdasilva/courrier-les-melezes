#!/usr/bin/env bash
# Démarre l'application dans le Codespace. Les clés viennent des secrets Codespaces du dépôt, jamais du code.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -z "${MOT_DE_PASSE:-}" ]; then
  echo "Secret MOT_DE_PASSE absent : l'application ne démarre pas, car son adresse peut être publique." >&2
  exit 1
fi

# Le fichier .env est recréé à chaque démarrage à partir des secrets ; il n'est jamais envoyé sur GitHub (.gitignore)
umask 077
{
  for v in OPENAI_API_KEY OPENAI_MODEL INFOMANIAK_TOKEN INFOMANIAK_PRODUCT_ID INFOMANIAK_MODEL MOT_DE_PASSE DEBITEUR_IBAN DEBITEUR_NOM; do
    # Entre guillemets simples : Docker ne transforme pas les $ ; une apostrophe dans une valeur n'est pas acceptée
    if [ -n "${!v:-}" ]; then
      case "${!v}" in *"'"*) echo "Le secret $v contient une apostrophe : la retirer." >&2; exit 1;; esac
      printf "%s='%s'\n" "$v" "${!v}"
    fi
  done
  echo "HOTES_AUTORISES=localhost,127.0.0.1,*.app.github.dev"
  echo "COOKIE_SECURISE=1"
} > .env

# Attendre le moteur Docker, puis construire et lancer le conteneur
for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done
docker compose up -d --build
echo "Application lancée : onglet Ports du Codespace, port 8000."
