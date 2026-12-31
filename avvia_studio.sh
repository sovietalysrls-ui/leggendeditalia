#!/bin/bash
# Avvia Milano IG Studio e apre il browser. Se e' gia' in esecuzione, apre solo il browser.
BASE="$(cd "$(dirname "$0")" && pwd)"
URL="http://localhost:8777"

cd "$BASE" || exit 1

# se il server non risponde, lo avvia (in background, sopravvive alla chiusura del terminale)
if ! curl -s -o /dev/null --max-time 2 "$URL"; then
    setsid ./venv/bin/python studio.py > /tmp/studio.log 2>&1 &
    # aspetta fino a 30s che il server sia su
    for i in $(seq 1 30); do
        curl -s -o /dev/null --max-time 2 "$URL" && break
        sleep 1
    done
fi

xdg-open "$URL"
