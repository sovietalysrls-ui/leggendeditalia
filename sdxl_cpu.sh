#!/bin/bash
# Upgrade SDXL su CPU (X99, 28 core). La chat viene in pausa finche' llama e' chiuso:
# Unsloth Studio lo riavvia da solo dopo.
set -e
cd /home/andrea/.unsloth/studio/sandbox/__LOCALID_26DAPw0/milano-ig
PY=venv/bin/python
SLUGS="re_magi biscione oca_ambrose dragagna cranio_ospedale ultima_cena moise"

echo "[cpu] $(date) scarico SDXL-Turbo..."
$PY -c "from huggingface_hub import snapshot_download; snapshot_download('stabilityai/sdxl-turbo'); print('download OK')"

echo "[cpu] $(date) chiudo llama-server per liberare RAM..."
LPID=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | head -1)
[ -n "$LPID" ] && kill $LPID 2>/dev/null || true
for i in $(seq 1 30); do
  av=$(free -g | awk '/Mem:/{print $7}')
  [ "$av" -gt 12 ] && break
  sleep 10
done
echo "[cpu] RAM disponibile: $(free -g | awk '/Mem:/{print $7}') GB"

export OMP_NUM_THREADS=28
export CUDA_VISIBLE_DEVICES=""
echo "[cpu] $(date) generazione SDXL su CPU (82 immagini, ~2-4 min cad.)..."
$PY generate_images.py --model stabilityai/sdxl-turbo --force --storia $SLUGS

for s in $SLUGS; do
  echo "[cpu] $(date) rimonto $s"
  python3 assemble.py --slug $s || echo "[cpu] ERRORE assemble $s"
done

for s in $SLUGS; do
  cp output/$s/reel_$s.mp4 /home/andrea/Desktop/MilanoIG/$s/
  cp output/$s/caption.txt /home/andrea/Desktop/MilanoIG/$s/ 2>/dev/null || true
  rm -rf /home/andrea/Desktop/MilanoIG/$s/carousel
  cp -r output/$s/carousel /home/andrea/Desktop/MilanoIG/$s/
  mkdir -p /home/andrea/Desktop/MilanoIG/$s/immagini_sdxl
  cp output/$s/images/tavola_*.png /home/andrea/Desktop/MilanoIG/$s/immagini_sdxl/
done
touch output/SDXL_UPGRADE_DONE
echo "[cpu] $(date) FATTO."
