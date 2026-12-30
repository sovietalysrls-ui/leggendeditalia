# -*- coding: utf-8 -*-
"""Rigenera le tavole segnalate con prompt corretti (epoca bloccata, figura singola, no mani)."""
import json, os, time
import torch
from diffusers import AutoPipelineForText2Image

BASE = os.path.dirname(os.path.abspath(__file__))
ERA = ("fifteenth century Milan, period accurate, medieval renaissance stone city, "
       "antique, no modern elements, no modern buildings, no contemporary clothes")

FIX = {
 ("biscione",2): "medieval knight in black armor seen from behind, standing alone on a torchlit medieval Milan street, holding a banner with a green serpent swallowing a man, single figure only, no dwarf, no second person, " + ERA,
 ("dragagna",8): "medieval Milanese crowd celebrating in a stone street at night, all figures standing firmly on the ground seen from behind, red and gold banners, no jumping, no flying people, " + ERA,
 ("dragagna",11): "dragon silhouette flying against a blood red moon above the medieval Milan skyline with the duomo and city towers, no skyscrapers, no modern buildings, " + ERA,
 ("oca_ambrose",3): "one single monk in brown robe reading by candlelight in a medieval library, one person only, no duplicate figures, no twins, seen in profile, " + ERA,
 ("cranio_ospedale",2): "medieval renaissance hospital under construction, stone masons in period tunics laying stones with wooden scaffolds and torchlight, no safety vests, no modern equipment, no helmets, " + ERA,
 ("cranio_ospedale",3): "a friar kneeling beside a sick man by a wooden table holding a skull, candlelight in a renaissance hospital room, two figures standing on the ground, no floating, no ghost, " + ERA,
 ("cranio_ospedale",4): "an old ink drawing of a human skull on aged parchment on a wooden table with candles, still life, no hands, " + ERA,
 ("cranio_ospedale",11): "an antique iron lantern hanging on an ancient mossy stone wall at night, fog, no hands, close-up, " + ERA,
 ("ultima_cena",3): "one single painter in renaissance clothing working on a large canvas in a candlelit studio, single figure, no duplicate, no twin, seen from behind, " + ERA,
 ("ultima_cena",6): "an apothecary seen from behind among shelves of glass bottles in a candlelit workshop, single figure, face hidden, " + ERA,
 ("ultima_cena",9): "a single hand holding a lit candle against a dark wall, one hand only, five fingers, anatomically correct, close-up, " + ERA,
 ("moise",5): "close-up of a cold bronze statue hand holding a bronze scroll, statue material, patina, one hand only, no fingers fused, " + ERA,
}

def main():
    print("Carico SDXL-Turbo su CPU...", flush=True)
    pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sdxl-turbo", torch_dtype=torch.float32)
    pipe = pipe.to("cpu")
    pipe.set_progress_bar_config(disable=True)
    jobs = sorted(FIX)
    for slug, n in jobs:
        p = f"{BASE}/output/{slug}/sceneggiatura.json"
        j = json.load(open(p, encoding="utf-8"))
        for t in j["tavole"]:
            if t["n"] == n:
                old = t["prompt"]; t["prompt"] = FIX[(slug,n)]
        out = f"{BASE}/output/{slug}/images/tavola_{n:02d}.png"
        bak = f"{BASE}/output/{slug}/images/images_sd_backup/tavola_{n:02d}_sdxl_v1.png"
        if os.path.exists(out) and not os.path.exists(bak):
            os.system(f'cp "{out}" "{bak}"')
        g = torch.Generator().manual_seed(20261229 + n*37 + abs(hash(slug))%1000)
        t0 = time.time()
        img = pipe(t["prompt"], generator=g, num_inference_steps=4, guidance_scale=0.0,
                   width=1024, height=1280).images[0]
        img.convert("RGB").save(out)
        print(f"[{slug} {n}] ok ({time.time()-t0:.0f}s)", flush=True)
    json.dump(j, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("FATTO")

main()
