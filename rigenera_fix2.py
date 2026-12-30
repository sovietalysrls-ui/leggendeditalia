# -*- coding: utf-8 -*-
"""Rigenera le 7 tavole critiche su CPU con ERA_FIX già integrato."""
import json, os, time, torch
from diffusers import AutoPipelineForText2Image

BASE = os.path.dirname(os.path.abspath(__file__))
ERA = ("fifteenth century Milan, period accurate, medieval renaissance stone city, "
       "antique, no modern elements, no modern buildings, no contemporary clothes")

CRITICHE = {
 ("cranio_ospedale", 2): "medieval renaissance hospital under construction, stone masons in period tunics laying stones with wooden scaffolds and torchlight, no safety vests, no modern equipment, no helmets, " + ERA,
 ("cranio_ospedale", 3): "a friar kneeling beside a sick man by a wooden table holding a skull, candlelight in a renaissance hospital room, two figures standing on the ground, no floating, no ghost, " + ERA,
 ("cranio_ospedale", 4): "an old ink drawing of a human skull on aged parchment on a wooden table with candles, still life, no hands, no modern elements, " + ERA,
 ("cranio_ospedale", 11): "an antique iron lantern hanging on an ancient mossy stone wall at night, fog, close-up, no hands, " + ERA,
 ("ultima_cena", 7): "an empty canvas with a single candle in a dark room, chiaroscuro, no faces, no crowds, abstract texture, " + ERA,
 ("moise", 5): "close-up of a cold bronze statue hand holding a bronze scroll, statue material, patina, one hand only, no fingers fused, no human skin, " + ERA,
 ("moise", 9): "medieval renaissance statue of Moses with horns on a stone pedestal, candlelight, fog, single figure, stone material, " + ERA,
}

def main():
    print("Carico SDXL-Turbo su CPU...", flush=True)
    pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sdxl-turbo", torch_dtype=torch.float32).to("cpu")
    pipe.set_progress_bar_config(disable=True)
    for slug, n in sorted(CRITICHE):
        p = f"{BASE}/output/{slug}/sceneggiatura.json"
        j = json.load(open(p, encoding="utf-8"))
        for t in j["tavole"]:
            if t["n"] == n:
                t["prompt"] = CRITICHE[(slug,n)]
        out = f"{BASE}/output/{slug}/images/tavola_{n:02d}.png"
        g = torch.Generator().manual_seed(20261229 + n*37 + abs(hash(slug))%1000)
        t0 = time.time()
        img = pipe(t["prompt"], generator=g, num_inference_steps=4, guidance_scale=0.0, width=1024, height=1280).images[0]
        img.convert("RGB").save(out)
        print(f"[{slug} {n}] ok ({time.time()-t0:.0f}s)", flush=True)
    print("FATTO")

main()
