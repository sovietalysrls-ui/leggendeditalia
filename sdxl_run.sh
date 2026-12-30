#!/bin/bash
# 1) scarica SDXL-Turbo (non serve la GPU)
# 2) chiude llama-server (il modello della chat) per liberare la VRAM
# 3) genera tutte le tavole in SDXL, rimonta, aggiorna Desktop
cd /home/andrea/.unsloth/studio/sandbox/__LOCALID_26DAPw0/milano-ig
SLUGS="re_magi biscione oca_ambrose dragagna cranio_ospedale ultima_cena moise"

echo "[upgrade] $(date) scarico SDXL-Turbo..."
python3 - <<'EOF'
from huggingface_hub import snapshot_download
snapshot_download("stabilityai/sdxl-turbo")
print("download OK")
EOF
echo "[upgrade] $(date) download finito"

echo "[upgrade] chiudo llama-server per liberare la GPU..."
LPID=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader | head -1)
if [ -n "$LPID" ]; then kill $LPID 2>/dev/null; fi
for i in $(seq 1 24); do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  [ "$used" -lt 4000 ] && break
  sleep 5
done
kill -9 $LPID 2>/dev/null
used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
echo "[upgrade] GPU ora a $used MiB"

echo "[upgrade] backup immagini SD-turbo..."
for s in $SLUGS; do
  d=output/$s/images
  mkdir -p "$d/images_sd_backup"
  cp -n $d/tavola_*.png "$d/images_sd_backup/" 2>/dev/null || true
done

echo "[upgrade] $(date) generazione SDXL (82 immagini)..."
python3 generate_images.py --model stabilityai/sdxl-turbo --force --storia $SLUGS
rc=$?
if [ $rc -ne 0 ]; then
  echo "[upgrade] generatione fallita (rc=$rc), riprovo tra 60s..."
  sleep 60
  python3 generate_images.py --model stabilityai/sdxl-turbo --force --storia $SLUGS
fi

for s in $SLUGS; do
  echo "[upgrade] $(date) rimonto $s"
  python3 assemble.py --slug $s || echo "[upgrade] ERRORE assemble $s"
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
echo "[upgrade] $(date) FATTO."
