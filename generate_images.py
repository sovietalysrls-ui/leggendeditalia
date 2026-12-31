# -*- coding: utf-8 -*-
"""Genera le tavole. Uso: python generate_images.py --storia slug1 slug2 ...
Modello default 'capable' (Juggernaut XL / SDXL Base) su GPU; --model
stabilityai/sdxl-turbo per la modalita' turbo (CPU o GPU)."""
import argparse, json, os, time
import citta_lib
import look as look_mod
import torch
from diffusers import AutoPipelineForText2Image

# ---- modello "capace": la modalita' default del progetto ----
# Turbo (4 step) va bene in fretta ma sbaglia anatomia/dettagli: per le tavole
# definitive usiamo un modello SDXL "capace" (Juggernaut XL, o SDXL Base come
# riserva) a ~28 step con guidance vera: negativi funzionanti, dettagli giusti.
# Juggernaut e' un CHECKPOINT SINGOLO FILE (.safetensors): va caricato con
# from_single_file. SDXL Base invece e' una cartella diffusers normale.
CAPABLE_FALLBACK = "stabilityai/stable-diffusion-xl-base-1.0"
CAPABLE_STEPS = 28
CAPABLE_CFG = 6.0


def _trova_capable_locale():
    """cerca un Juggernaut XL in formato DIFFUSERS gia' scaricato in cache:
    snapshot con model_index.json + unet/*.safetensors. Ritorna la cartella."""
    import glob
    base = os.path.expanduser("~/.cache/huggingface/hub")
    cands = sorted(glob.glob(f"{base}/models--RunDiffusion--Juggernaut-XL-*"
                             f"/snapshots/*/model_index.json"),
                   key=os.path.getmtime, reverse=True)
    for c in cands:
        d = os.path.dirname(c)
        if glob.glob(f"{d}/unet/*.safetensors") and glob.glob(f"{d}/vae/*.safetensors"):
            return d
    return None


def carica_capable(dtype):
    """Carica il modello capace, in ordine di preferenza:
    1. Juggernaut XL (formato diffusers) gia' scaricato in cache
    2. Juggernaut XL single-file (.safetensors) in cache
    3. SDXL Base (diffusers, riserva)
    Ritorna (pipe, descrizione)."""
    loc = _trova_capable_locale()
    if loc:
        print(f"Carico modello CAPACE: Juggernaut XL (diffusers, da cache)", flush=True)
        return AutoPipelineForText2Image.from_pretrained(loc, torch_dtype=dtype), "juggernaut-xl"
    import glob
    base = os.path.expanduser("~/.cache/huggingface/hub")
    ck = sorted(glob.glob(f"{base}/models--RunDiffusion--Juggernaut-XL-*"
                          f"/snapshots/*/*.safetensors"),
                key=os.path.getmtime, reverse=True)
    if ck:
        try:
            from diffusers import StableDiffusionXLPipeline
            print(f"Carico modello CAPACE (single-file): {os.path.basename(ck[0])}", flush=True)
            pipe = StableDiffusionXLPipeline.from_single_file(
                ck[0], torch_dtype=dtype, use_safetensors=True)
            return pipe, os.path.basename(ck[0])
        except Exception as e:
            print(f"ATT: single-file non caricabile ({e}); ripiego su SDXL Base", flush=True)
    print(f"Modello CAPACE: {CAPABLE_FALLBACK} (riserva)", flush=True)
    pipe = AutoPipelineForText2Image.from_pretrained(CAPABLE_FALLBACK, torch_dtype=dtype)
    return pipe, CAPABLE_FALLBACK

BASE = os.path.dirname(os.path.abspath(__file__))
STYLE = ("dark cinematic gothic illustration, night, fog and floating embers, deep teal "
         "shadows with ember-orange accents, dramatic chiaroscuro lighting, painterly "
         "digital art, highly detailed, movie poster composition, moody atmosphere")

# Versione CORTA per il prompt positivo: CLIP tronca a 77 token, quindi lo stile
# va MESSE PER PRIMO e il testo descrittivo viene tagliato se serve.
STYLE_SHORT = ("dark gothic cinematic, night, fog, deep teal shadows, "
               "ember-orange accents, chiaroscuro, graphic novel style")
# Testa anti-doppioni: SOLO il frammento essenziale nel prompt positivo (con il
# tokenizer giusto = 11 token). Il resto delle protezioni figure vive nel NEGATIVE,
# per non rubare token alla scena (era la causa di tutte le tavole uguali:
# un head da 26 token + epoca + stile azzerava la descrizione della scena).
FIG_HEAD = ", wide shot, seen from behind, dark silhouettes"


def epoca_breve(epoca):
    """Versione CORTA dell'epoca per il prompt: 'twentieth century AD, modern era'
    -> 'twentieth century'. Con il tokenizer giusto 1-3 token contro 10+."""
    if not epoca:
        return ""
    m = _re.search(r'(\w+(?:teenth|tieth))\s+century', epoca.lower())
    if m:
        return m.group(1) + " century"
    for k in ("black death", "renaissance", "medieval", "longobard", "victorian",
              "baroque", "roman", "ancient", "sforza", "visconti", "leonardo",
              "early modern"):
        if k in epoca.lower():
            return k
    return ""
# Anti-anacronismi: ora nel negative (guidance 2.0), non nel prompt positivo,
# per non rubare token allo stile.
MODERN_NEG = "modern elements, electric lights, glass windows, cars, wires, anachronism"


def fit_prompt(head, testo_base, tok, max_tokens=72):
    """Prompts entro il limite CLIP di 77 token. Restituisce (prompt, parole_di_scena).
    ATTENZIONE: il tokenizer DEVE essere quello VERAMENTE usato dalla pipeline
    (pipe.tokenizer). In passato si caricava CLIPTokenizer.from_pretrained(model)
    senza subfolder: prendeva un tokenizer di fallback VUOTO (vocab=2), il conteggio
    era spazzatura e la scena veniva tagliata via tutta -> immagini identiche."""
    words = testo_base.split()
    p = f"{head}, {testo_base}" if head else testo_base
    while words and len(tok(p, add_special_tokens=False)["input_ids"]) > max_tokens:
        words.pop()
        p = (f"{head}, {' '.join(words)}") if head else " ".join(words)
    return p, len(words)


def epoca_di(t):
    """Epoca precisa della tavola: campo esplicito, o estratto da overlay/prompt."""
    epoca = (t.get("epoca") or "").strip()
    if not epoca:
        epoca = estrai_epoca((t.get("overlay", "") + " " + t.get("prompt", "")).strip())
    return epoca


def build_prompt(t, tok, max_tokens=72):
    """Prompt finale per una tavola, PRIORITA' GARANTITA ALLA SCENA:
    se i token finiscono si perde prima il frammento figura, poi l'epoca,
    mai la descrizione della scena."""
    # il "soggetto" letterale va SEMPRE in testa: e' la traduzione visiva del
    # testo (fioraio nel testo -> fioraio nell'immagine) e nessuna troncatura
    # dei token puo' perderlo per prima
    subj = (t.get("soggetto") or "").strip().rstrip(".").strip()
    fig = bool(FIGURE_RE.search(t["prompt"] + " " + subj))
    scene = t["prompt"].strip().rstrip(".").strip()
    if subj:
        scene = subj if not scene else subj + ", " + scene
    epoca = epoca_breve(epoca_di(t))
    frag = FIG_HEAD if fig else ", period accurate"
    heads = [STYLE_SHORT + (", " + epoca if epoca else "") + frag,
             STYLE_SHORT + frag,
             STYLE_SHORT]
    p, n = "", 0
    for h in heads:
        p, n = fit_prompt(h, scene, tok, max_tokens)
        if n >= 4:  # la scena e' sopravvissuta in forma utile
            return p
    return p  # ultima spiaggia: meglio head corto che scena azzerata

# EPOCA: ogni tavola ha un campo "epoca" con il periodo storico preciso.
# Se manca, viene estratto dall'overlay (anno, secolo, parole chiave).
# L'epoca viene iniettata nel prompt come vincolo forte per bloccare anacronismi.
import re as _re

EPOCHE_MAP = {
    "sec IX": "ninth century AD, medieval",
    "sec X": "tenth century AD, medieval",
    "sec XI": "eleventh century AD, medieval",
    "sec XII": "twelfth century AD, medieval",
    "sec XIII": "thirteenth century AD, high medieval",
    "sec XIV": "fourteenth century AD, late medieval",
    "sec XV": "fifteenth century AD, early renaissance",
    "sec XVI": "sixteenth century AD, high renaissance",
    "1200": "thirteenth century AD, high medieval",
    "1250": "thirteenth century AD, high medieval",
    "1277": "thirteenth century AD, high medieval, visconti era",
    "1300": "fourteenth century AD, late medieval",
    "1348": "fourteenth century AD, black death plague era",
    "1400": "fifteenth century AD, early renaissance",
    "1450": "fifteenth century AD, early renaissance",
    "1466": "fifteenth century AD, sforza era",
    "1480": "fifteenth century AD, early renaissance",
    "1492": "fifteenth century AD, leonardo da vinci era",
    "1500": "sixteenth century AD, high renaissance",
    "medievale": "medieval period, middle ages",
    "medioevo": "medieval period, middle ages",
    "rinascimento": "renaissance period, 15th-16th century",
    "romano": "roman era, ancient period",
    "longobardi": "longobard era, 6th-8th century AD",
}

def estrai_epoca(testo):
    """Estrae il periodo storico da un testo (overlay o prompt)."""
    t = testo.lower()
    # prima cerca anni espliciti (1277, 1450, ...)
    m = _re.search(r'\b(1[0-9]{3})\b', testo)
    if m:
        anno = int(m.group(1))
        if anno < 500: return "early medieval period, 5th-6th century"
        if anno < 1000: return "medieval period, middle ages"
        if anno < 1300: return "high medieval period, 13th century"
        if anno < 1500: return "late medieval / early renaissance period"
        if anno < 1700: return "renaissance or early modern period"
        return "early modern period"
    # poi secoli e parole chiave
    for k, v in EPOCHE_MAP.items():
        if k.lower() in t:
            return v
    return "medieval period, middle ages"  # default sicuro

def epoca_prompt(t):
    """Restituisce la stringa epoca da iniettare nel prompt per questa tavola.
    
    REGOLA: ogni tavola DEVE avere il periodo storico esplicito nel prompt.
    Se il campo "epoca" esiste, lo usiamo sempre (anche se il prompt contiene
    parole generiche come "medieval" o "gothic" — servono il secolo preciso).
    """
    # usa il campo esplicito se presente
    epoca = t.get("epoca", "").strip()
    if not epoca:
        # fallback: estrai da overlay + prompt
        testo = (t.get("overlay", "") + " " + t.get("prompt", "")).strip()
        epoca = estrai_epoca(testo)
    
    # Se l'epoca contiene già un secolo/anno specifico (es. "thirteenth century AD"),
    # iniettalaa sempre. Solo se è generica (es. "medieval period") e il prompt
    # ha già riferimenti, possiamo saltare.
    prompt_lower = t["prompt"].lower()
    #边界 di parola: "ad" non deve matchare "made"/"coiled" ecc.
    ha_secolo = bool(_re.search(r'\b(century|centuries|ad\b|bc\b|anno|medieval|renaissance|middle ages)\b', prompt_lower))
    epoca_generica = epoca in ["medieval period, middle ages", "early modern period"]
    
    if ha_secolo and epoca_generica:
        return ""  # già presente nel prompt, epoca generica
    
    return f", {epoca}, period accurate, no anachronisms, no modern elements"

# Anti-anacronismi globale: blocca elementi moderni in ogni prompt.
ERA_FIX = ("period accurate historical setting, antique, no modern elements, "
           "no modern buildings, no contemporary clothes, no electric lights, "
           "no safety vests, no industrial equipment, no plastic, no glass windows modern")

# Le figure sono il punto debole dei modelli: le teniamo lontane, di spalle, senza volti né mani.
FIGURE_FIX = ("wide shot, human figures small in frame, seen from behind as dark silhouettes, "
              "faces hidden in shadow, no visible hands, "
              "EXACTLY ONE HEAD per figure, two arms only, no extra limbs, "
              "every character appears exactly once, no duplicate characters, no twins, "
              "both feet firmly planted on the stone floor, "
              "single clean silhouette, anatomically correct")

# Anti-artefatti universali: ogni prompt, sempre (SD-turbo a cfg=0 ignora i negativi,
# ma qui funzionano come token positivi di stile; con SDXL diventeranno negativi veri).
NEG = ("deformed, extra limbs, extra arms, extra legs, duplicate eyes, two faces, "
       "fused bodies, multiple heads, floating person, flying figure, glitch, watermark, text, "
       "duplicate characters, extra people, twins, cloned figures, crowd of identical figures")
import re
FIGURE_RE = re.compile(r"\b(man|men|woman|women|figure|knight|monk|crowd|people|portrait|face|hand|arm|priest|duke|leonardo|soldier|saint|silhouette|florist|baker|merchant|fisherman|blacksmith|beggar|mother|father|child|children|wife|husband|ghost|body|corpse|skull)s?\b", re.I)
SEED = 20261229

def _proc_esterne_gpu():
    """[(pid, MB, nome)] di processi GPU che NON siamo noi (il modello del chat
    puo' riaccendersi in mezzo alla generazione e causare OOM)."""
    import subprocess as sp
    try:
        out = sp.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                      "--format=csv,noheader,nounits"],
                     capture_output=True, text=True, timeout=30)
        res = []
        for line in out.stdout.strip().splitlines():
            pid, mb = [x.strip() for x in line.split(",")[:2]]
            pid = int(pid); mb = int(mb)
            if pid == os.getpid():
                continue
            try:
                cmd = open(f"/proc/{pid}/cmdline", "rb").read().decode("utf-8", "replace")
            except OSError:
                cmd = "?"
            if "generate_images.py" in cmd or "regen_worker.py" in cmd:
                continue
            nome = os.path.basename(cmd.split("\x00")[0]) or cmd[:20]
            res.append((pid, mb, nome))
        return res
    except Exception:
        return []

def _svuota_da_esterni(timeout=90):
    """Uccide i processi GPU esterni (il utente ha già scelto 'svuota la GPU':
    la scheda deve restare libera per TUTTA la generazione). Ritorna i pids uccisi."""
    import subprocess as sp, signal
    pids = [p for p, _, _ in _proc_esterne_gpu()]
    for p in pids:
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    t_end = time.time() + timeout
    while time.time() < t_end:
        time.sleep(3)
        if not _proc_esterne_gpu():
            break
    for p in pids:
        try:
            os.kill(p, signal.SIGKILL)
        except OSError:
            pass
    for _ in range(6):
        time.sleep(3)
        if not _proc_esterne_gpu():
            break
    return pids

def _genera_con_retry(pipe, prompt, g, kw, svuota_ok=False, max_tentativi=3):
    """Genera un'immagine; se arriva OOM e la GPU e' stata rioccupata da processi
    esterni, li elimina e ritenta (max 3 volte: il modello del chat puo' essere
    riavviato dal suo supervisore e rioccupare la scheda piu' volte di fila).
    svuota_ok=False (default): non tocca processi esterni, rilancia l'errore."""
    for _ in range(max_tentativi):
        try:
            return pipe(prompt, generator=g, **kw).images[0]
        except torch.cuda.OutOfMemoryError:
            est = _proc_esterne_gpu()
            torch.cuda.empty_cache()
            if not est or not svuota_ok:
                raise
            uccisi = _svuota_da_esterni()
            print(f"[OOM] GPU rioccupata da {', '.join(n for _, _, n in est)} "
                  f"(pids {uccisi}): eliminati e ritento.", flush=True)
            time.sleep(10)   # lascia stabilizzare la VRAM dopo l'uccisione
    raise RuntimeError("OOM persistente: la GPU viene rioccupata da processi esterni")


def _tb_log(out_path, msg):
    """Trasparenza: il traceback COMPLETO finisce su <storia>/generazione.log.
    Lo studio prima teneva solo le ultime 6 righe: i debug erano impossibili."""
    import traceback
    try:
        p = os.path.join(os.path.dirname(os.path.dirname(out_path)), "generazione.log")
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%d/%m %H:%M:%S')} === {msg}\n")
            f.write(traceback.format_exc())
    except Exception:
        pass

def _libera_gpu(pipe=None):
    """Scarica il modello dalla VRAM e libera la memoria CUDA."""
    import gc
    try:
        if pipe is not None:
            del pipe
        torch.cuda.empty_cache()
        torch.cuda.synchronize()
    except Exception:
        pass
    gc.collect()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--storia", nargs="+", required=True)
    ap.add_argument("--model", default="capable",
                    help="'capable' (default, Juggernaut/SDXL Base), 'stabilityai/sdxl-turbo' "
                         "o un path locale .safetensors")
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"],
                    help="force: 'cuda' per il modello capace dopo aver svuotato la GPU")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--force", action="store_true", help="rigenera anche se esistono gia")
    ap.add_argument("--tavola", type=int, nargs="+", help="genera solo queste tavole (batch: modello caricato una sola volta)")
    ap.add_argument("--svuota-ok", action="store_true",
                    help="l'utente ha scelto 'svuota' nel popup: autorizza a chiudere i processi GPU esterni")
    args = ap.parse_args()

    jobs = []
    for slug in args.storia:
        citta = citta_lib.citta_di(slug)
        p = f"{citta_lib.outdir(citta, slug)}/sceneggiatura.json"
        if not os.path.exists(p):
            raise SystemExit(f"ERRORE: manca {p} — passa prima da milano.py")
        script = json.load(open(p, encoding="utf-8"))
        for t in script["tavole"]:
            if args.tavola is not None and t["n"] not in args.tavola:
                continue
            out = f"{citta_lib.outdir(citta, slug)}/images/tavola_{t['n']:02d}.png"
            if args.force or not os.path.exists(out):
                jobs.append((slug, t, out))
    if not jobs:
        print("Tutte le tavole già generate. Niente da fare."); return

    def _vram_libera_mb():
        try:
            import subprocess as _sp
            o = _sp.run(["nvidia-smi", "--query-gpu=memory.free",
                         "--format=csv,noheader,nounits"],
                        capture_output=True, text=True, timeout=30)
            return int(o.stdout.strip().splitlines()[0])
        except Exception:
            return 0

    vram = _vram_libera_mb()
    cuda_ok = torch.cuda.is_available()
    capable = args.model == "capable" or args.model.lower().endswith(".safetensors")
    # Il modello CAPACE va SOLO su GPU: su CPU sarebbero 30-40 min/immagine.
    # Se richiesto --device cuda (lo studio ha svuotato la GPU) e la VRAM non
    # basta ancora, meglio fermarsi subito con un errore chiaro che OOM a meta'.
    if args.device == "cuda":
        need = 7000 if capable else 4500
        if not cuda_ok or vram < need:
            raise SystemExit(f"ERRORE: --device cuda richiesto ma VRAM libera {vram}MiB "
                             f"(serve {need}MiB). Chiudi i processi che occupano la GPU e riprova.")
        device = "cuda"
    elif capable:
        if not (cuda_ok and vram >= 7000):
            raise SystemExit(f"ERRORE: il modello capace richiede la GPU "
                             f"(VRAM libera: {vram}MiB, serve 7000MiB). "
                             f"Per la CPU usa --model stabilityai/sdxl-turbo.")
        device = "cuda"
    else:
        # SDXL-Turbo ha bisogno di ~4GB: se la VRAM e' occupata (es. dal LLM del chat)
        # andiamo su CPU invece di andare in OOM. MAI sd-turbo: look diverso dal pacchetto.
        device = "cuda" if (cuda_ok and "sdxl" in args.model and vram >= 4500) else "cpu"
        if cuda_ok and device == "cpu" and "sdxl" in args.model:
            print(f"VRAM libera solo {vram}MiB (sotto i 4500): generatione su CPU "
                  f"(~4-5 min/immagine, look identico)", flush=True)
    dtype = torch.float16 if device == "cuda" else torch.float32
    print(f"Carico {args.model} ({device})... {len(jobs)} immagini da generare", flush=True)

    def ricarica():
        """(ri)carica il modello: usato anche per i retry, perche' un processo
        nuovo/ricaricato ha contesto CUDA pulito e dtype consistenti (gli errori
        tipo 'Input type (c10::Half) and bias type (float)' dopo la morte di un
        processo CUDA si curano cosi')."""
        if args.model.lower().endswith(".safetensors"):
            from diffusers import StableDiffusionXLPipeline
            p = StableDiffusionXLPipeline.from_single_file(
                args.model, torch_dtype=dtype, use_safetensors=True)
        elif capable:
            p, _desc = carica_capable(dtype)
        else:
            p = AutoPipelineForText2Image.from_pretrained(args.model, torch_dtype=dtype)
        return p.to(device)

    pipe = ricarica()
    # IL tokenizer della pipeline, sempre: mai caricarne uno a parte (il fallback
    # senza subfolder e' vuoto e ha rotto il fit -> tutte le immagini uguali).
    tok = pipe.tokenizer
    if tok.vocab_size < 10000:
        raise SystemExit(f"ERRORE: tokenizer corrotto (vocab={tok.vocab_size})")
    pipe = pipe.to(device)
    pipe.set_progress_bar_config(disable=True)
    g = torch.Generator(device="cuda" if device == "cuda" else "cpu").manual_seed(args.seed)

    cur = None
    fallite = []
    for _i, (slug, t, out) in enumerate(jobs, 1):
        if slug != cur:
            print(f"--- {slug} ---"); cur = slug
        os.makedirs(os.path.dirname(out), exist_ok=True)
        t0 = time.time()
        fig = bool(FIGURE_RE.search(t["prompt"] + " " + (t.get("soggetto") or "")))
        prompt = build_prompt(t, tok)
        # seed diverso per tavola: niente stesso rumore iniziale -> composizioni diverse
        g.manual_seed(args.seed + t["n"])
        sdxl = capable or "sdxl" in args.model
        # Capace (28 step, guidance vera): i NEGATIVI funzionano sempre -> li
        # passiamo SEMPRE (bloccano anacronismi e doppioni senza rischi).
        # SDXL-Turbo: 4 step; con cfg=0.0 i negativi vengono IGNORATI da
        # diffusers, quindi si usano solo con guidance 2.0 quando ci sono figure.
        if capable:
            kw = dict(num_inference_steps=CAPABLE_STEPS, guidance_scale=CAPABLE_CFG,
                      negative_prompt=NEG + ", " + MODERN_NEG,
                      width=832, height=1472)
        else:
            kw = dict(num_inference_steps=4 if sdxl else 6,
                      guidance_scale=(3.0 if fig else 0.0),
                      negative_prompt=(NEG + ", " + MODERN_NEG) if fig else None,
                      width=832 if sdxl else 720, height=1472 if sdxl else 1280)
        # la GPU DEVE restare libera per tutta la generazione: se il modello del
        # chat si riaccende in mezzo, lo eliminiamo prima che causi un OOM
        if device == "cuda" and _i > 1:
            est = _proc_esterne_gpu()
            if est:
                if args.svuota_ok:
                    uccisi = _svuota_da_esterni()
                    print(f"GPU rioccupata da {', '.join(n for _, _, n in est)} "
                          f"(pids {uccisi}): eliminata per proteggere la generazione.", flush=True)
                    torch.cuda.empty_cache()
                else:
                    print(f"⚠ GPU usata anche da {', '.join(n for _, _, n in est)}: "
                          f"proseguo senza toccare nulla.", flush=True)
        # TOLLERANZA: un errore su UNA tavola non abortisce piu' le altre 11.
        # Si ritenta fino a 3 volte; dopo 2 fallimenti si ricarica il modello
        # da zero (contesto GPU pulito) prima dell'ultimo tentativo.
        img = None
        for tent in range(1, 4):
            try:
                img = _genera_con_retry(pipe, prompt, g, kw, svuota_ok=args.svuota_ok)
                break
            except Exception as e:
                _tb_log(out, f"tavola {t['n']}: tentativo {tent}/3 fallito ({type(e).__name__})")
                print(f"[ERRORE] tavola {t['n']} tent. {tent}/3: {e}", flush=True)
                if tent < 3:
                    try:
                        del pipe
                    except Exception:
                        pass
                    torch.cuda.empty_cache()
                    import gc as _gc; _gc.collect()
                    pipe = ricarica()   # processo/modello 'resettato': dtype coerenti
                    pipe.set_progress_bar_config(disable=True)
        if img is None:
            fallite.append(t["n"])
            print(f"PROGRESSI|{_i}|{len(jobs)}|{t['n']}", flush=True)
            continue
        img = img.convert("RGB")
        # look finale (grana+vignettatura) incorporate nell'immagine stessa:
        # le tavole rigenerate poi avranno lo STESSO filtro delle batch
        img = look_mod.film_grade(img)
        img.save(out)
        sp = f"{os.path.dirname(out)}/.look_ok/{os.path.basename(out)}.txt"
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        open(sp, "w").write("look1\n")
        del img
        if device == "cuda":
            torch.cuda.empty_cache()  # libera VRAM tra una tavola e l'altra
        print(f"[{slug} {t['n']:02d}/{t['ruolo']}] ok ({time.time()-t0:.0f}s)", flush=True)
        # riga-macchina per lo studio: progresso live senza parsare il testo umano
        print(f"PROGRESSI|{_i}|{len(jobs)}|{t['n']}", flush=True)
    _libera_gpu(pipe)  # scarica il modello: VRAM restituita subito dopo la generazione
    if fallite:
        # riga-macchina per lo studio: sa subito quali tavole ritentare
        print(f"FALLITE|{len(fallite)}|{','.join(map(str, fallite))}", flush=True)
        print("FATTO CON ERRORI.", flush=True)
        raise SystemExit(1)
    print("FATTO.")

if __name__ == "__main__":
    main()
