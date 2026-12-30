#!/usr/bin/env bash
# Avvia il workflow completo "Storie e Leggende di Milano".
#   ./pipeline.sh                     tutte le storie (salta il gia' fatto)
#   ./pipeline.sh --storia moise      una sola storia
#   ./pipeline.sh --force-image       rigenera le immagini
#   ./pipeline.sh --wait-gpu          attende GPU libera e usa SDXL
cd "$(dirname "$0")"
./venv/bin/python pipeline.py "$@"
