# -*- coding: utf-8 -*-
import json, time, torch
from diffusers import AutoPipelineForText2Image
P = "output/oca_ambrose/sceneggiatura.json"
j = json.load(open(P, encoding="utf-8"))
t = [x for x in j["tavole"] if x["n"] == 3][0]
t["prompt"] = ("one single monk in brown robe reading by candlelight in a medieval library, "
               "one person only, no duplicate figures, seen in profile, fifteenth century Milan, "
               "period accurate, no modern elements")
print("Carico...", flush=True)
pipe = AutoPipelineForText2Image.from_pretrained("stabilityai/sdxl-turbo", torch_dtype=torch.float32).to("cpu")
pipe.set_progress_bar_config(disable=True)
g = torch.Generator().manual_seed(777)
img = pipe(t["prompt"], generator=g, num_inference_steps=4, guidance_scale=0.0, width=1024, height=1280).images[0]
img.convert("RGB").save("output/oca_ambrose/images/tavola_03.png")
json.dump(j, open(P, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok", flush=True)
