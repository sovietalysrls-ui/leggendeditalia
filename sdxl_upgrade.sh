#!/bin/bash
# Attesa GPU libera -> upgrade SDXL completo -> rimontaggio -> copia su Desktop
set -e
cd /home/andrea/.unsloth/studio/sandbox/__LOCALID_26DAPw0/milano-ig
PY=python3
SLUGS="re_magi biscione oca_ambrose dragagna cranio_ospedale ultima_cena moise"

echo "[watcher] attendo GPU libera (attualmente $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) MiB in uso)"
while true; do
  used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  if [ "$used" -lt 3000 ]; then break; fi
  sleep 300
done
echo "[watcher] GPU libera: $used MiB. Inizio upgrade SDXL."

# backup immagini SD-turbo
for s in $SLUGS; do
  d=output/$s/images
  if [ ! -d "$d/images_sd_backup" ]; then
    mkdir -p "$d/images_sd_backup"
    cp $d/tavola_*.png "$d/images_sd_backup/" 2>/dev/null || true
  fi
done

$PY generate_images.py --model stabilityai/sdxl-turbo --force --storia $SLUGS

for s in $SLUGS; do
  echo "[watcher] rimonto $s"
  $PY assemble.py --slug $s
done

# aggiorna anche le cover nel Desktop e i reel
for s in $SLUGS; do
  cp output/$s/reel_$s.mp4 /home/andrea/Desktop/MilanoIG/$s/
  rm -rf /home/andrea/Desktop/MilanoIG/$s/carousel
  cp -r output/$s/carousel /home/andrea/Desktop/MilanoIG/$s/
  mkdir -p /home/andrea/Desktop/MilanoIG/$s/immagini_sdxl
  cp output/$s/images/tavola_*.png /home/andrea/Desktop/MilanoIG/$s/immagini_sdxl/ 2>/dev/null || true
done
touch output/SDXL_UPGRADE_DONE
echo "[watcher] FATTO. Flegge: output/SDXL_UPGRADE_DONE"
