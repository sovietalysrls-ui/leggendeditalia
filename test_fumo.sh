#!/usr/bin/env bash
# Test di fumo: py_compile su tutti i .py + --help sui moduli principali.
# Si ferma al primo errore; stampa TUTTO OK a fine.
set -e
cd "$(dirname "$0")"

PY=./venv/bin/python
PK=./venv-kokoro/bin/python

echo "== py_compile su tutti i .py =="
for f in *.py; do
  echo "  $f"
  $PY -m py_compile "$f"
done

echo "== --help sui moduli =="
echo "  pipeline.py"
$PY pipeline.py --help > /dev/null
echo "  generate_images.py"
$PY generate_images.py --help > /dev/null
echo "  assemble.py"
$PY assemble.py --help > /dev/null
echo "  voice.py (venv-kokoro)"
$PK voice.py --help > /dev/null
echo "  synth_music.py (venv-kokoro)"
$PK synth_music.py --help > /dev/null
echo "  cover.py"
$PY cover.py --help > /dev/null
echo "  nuova_storia.py"
$PY nuova_storia.py --help > /dev/null

echo "TUTTO OK"
