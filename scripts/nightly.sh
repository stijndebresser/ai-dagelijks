#!/usr/bin/env bash
# Nachtelijke refresh: nieuws ophalen, data committen en naar GitHub pushen.
# Wordt aangeroepen door de Hermes-cronjob (gebruiker: agent), niet door GitHub Actions.
set -euo pipefail

REPO_DIR="/home/agent/projects/ai-dagelijks"
LOG_DIR="${HOME}/.ai-dagelijks"
mkdir -p "$LOG_DIR"
exec >> "${LOG_DIR}/refresh.log" 2>&1

echo "=== $(date -Is) start"

cd "$REPO_DIR"
export PATH="/home/agent/.hermes/tools/node-26.15.1-linux-x64/bin:/usr/local/bin:/usr/bin:/bin"

# Houd de lokale repo gelijk met origin (data-commits van eerdere nachten).
git pull --rebase --autostash origin main || {
  echo "git pull mislukt; afgebroken zodat niets verloren gaat."
  exit 1
}

python3 scripts/refresh.py

if git diff --quiet -- docs/data && [ -z "$(git status --porcelain docs/data)" ]; then
  echo "Geen wijzigingen in docs/data; niets te committen."
  echo "=== $(date -Is) klaar (ongewijzigd)"
  exit 0
fi

git add docs/data
if git diff --cached --quiet; then
  echo "Geen gestagede wijzigingen."
  exit 0
fi

EDITION="$(TZ=Europe/Amsterdam date +%F)"
git -c user.name="AI Dagelijks Bot" -c user.email="ai-dagelijks@users.noreply.github.com" \
  commit -m "data: editie ${EDITION}"

for attempt in 1 2 3; do
  if git push origin main; then
    echo "Gepusht: editie ${EDITION}"
    echo "=== $(date -Is) klaar"
    exit 0
  fi
  echo "Push-poging ${attempt} mislukt; opnieuw proberen na rebase."
  sleep 5
  git pull --rebase --autostash origin main || true
done

echo "Push definitief mislukt." >&2
exit 1
