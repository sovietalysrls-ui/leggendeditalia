import sys
from huggingface_hub import snapshot_download
try:
    p = snapshot_download(
        "RunDiffusion/Juggernaut-XL-v9",
        allow_patterns=["model_index.json", "scheduler/*", "text_encoder/*",
                        "text_encoder_2/*", "tokenizer/*", "tokenizer_2/*",
                        "unet/*", "vae/*"],
        max_workers=4,
    )
    print("COMPLETO:", p, flush=True)
except Exception as e:
    print("ERRORE:", e, flush=True)
    sys.exit(1)
