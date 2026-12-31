# Milano IG Studio

> **Pipeline 100% locale** che trasforma storie e leggende di una città in
> caroselli Instagram e reel verticali **IG + TikTok**, con immagini SDXL,
> voce italiana sintetizzata, musica procedurale originale e montaggio
> automatico con safe-zone per ogni piattaforma.

Nessun servizio cloud, nessuna API a pagamento: LLM, immagini, voce e musica
vengono generati in locale (funziona anche solo su CPU, testato su un X99 da server).

---

## La pipeline

```
 Wikipedia ──> LLM locale (Ollama) ──> 12 tavole: overlay + narrazione
                                        │
                 ┌──────────────────────┼───────────────────────┐
                 ▼                      ▼                       ▼
        SDXL / Juggernaut XL      Kokoro TTS (it)        synth_music.py
        12 immagini tavole       voce + durate esatte   musica dark 72 BPM
        + copertina brand        per ogni tavola        (sidechain ducking)
                 └──────────────────────┬───────────────────────┘
                                        ▼
                              assemble.py (ffmpeg)
                 ┌──────────────────────┴──────────────────────┐
                 ▼                      ▼                      ▼
           carousel 4:5           reel IG 9:16          reel TikTok 9:16
          (13 slide PNG)       safe-zone + watermark  safe-zone + watermark
```

## Caratteristiche

### ✍️ Scrittura
- Storia di 12 tavole generata da **Ollama** (LLM locale) partendo da Wikipedia
- Ogni tavola ha **overlay** (testo a schermo), **voce** (narrazione) e **ruolo**
  (hook, sviluppo, CTA…): testi pensati per il formato verticale
- Critica automatica e riscrittura delle tavole deboli (`scrittore_storie.py`)
- **Deduplica SQLite** tra città: non si racconta due volte la stessa storia
- Prompt engineering CLIP curato: il tokenizer giusto, head stilistico fuori dai
  77 token della scena (senza questo le tavole escono tutte uguali)

### 🎨 Immagini
- SDXL via diffusers: **Juggernaut XL** su GPU, **SDXL-Turbo** su CPU
- Look "cinematic dark" applicato al salvataggio (`look.py`): grading una sola volta
- Rigenerazione singola tavola dalla UI, con cronologia versioni per ogni tavola

### 🎙 Audio
- Voce italiana con **Kokoro** (TTS locale, voce `im_nicola`)
- Ogni tavola dura **esattamente** quanto la voce che la legge
- **Musica originale procedurale** (numpy/scipy): droni, archi sintetici, 72 BPM,
  con sidechain-ducking automatico sulla voce (`synth_music.py`)

### 🎬 Montaggio — doppio export per piattaforma
Due video finali distinti, con safe-zone e brand diversi:

| | 📱 Instagram Reel | 🎵 TikTok |
|---|---|---|
| Testo a schermo | fondo a 420 px dal basso | fondo a 560 px dal basso |
| Margini laterali | 100 px | 140 px (colonna icone) |
| Font hook / testo | 72 / 60 px | 68 / 56 px |
| Watermark | «CITTÀ · STORIE» oro in alto | idem, più trasparente |
| Ken Burns | ✓ zoom lento 6% | ✓ |
| Fade + mix audio | ✓ | ✓ |

Plus: **carousel 4:5** (13 slide) per il feed, **copertina brand** con doppia
 cornice dorata e nome città, caption pronta da incollare.

### 🖥 Studio web (Flask, porta 8777)
- **Workflow visuale** a stadi: scrittura → immagini → voce → musica → montaggio
- Log live con cosa sta facendo il programma e **quale modello** usa
- Misuratori **VRAM / RAM / SWAP** e rilevamento GPU occupata
- Edizione di tutti i testi tavola per tavola, rigenerazione singola (🎲)
- Rifai tutto / testi / immagini / voce / musica separatamente
- Player con **toggle IG ⇄ TikTok** e download della versione selezionata
- Multi-città con tab: **Milano, Bergamo, Roma** (+ facile da estendere)

## Requisiti

- Linux (testato su Ubuntu), Python 3.10+
- `ffmpeg` nel PATH
- **Ollama** con un modello locale (default `gemma4:26b`, configurabile con
  `SCRITTORE_MODEL`)
- GPU opzionale (CUDA): senza, tutto gira su CPU — lento ma funzionante

## Installazione

```bash
git clone https://github.com/<tu>/<repo>.git && cd <repo>

# venv principale (torch, diffusers, flask, pillow…)
python3 -m venv venv
./venv/bin/pip install torch diffusers transformers accelerate \
    pillow numpy scipy flask soundfile huggingface_hub psutil
# oppure: ./venv/bin/pip install -r requirements.txt

# venv dedicato a Kokoro (TTS)
python3 -m venv venv-kokoro
./venv-kokoro/bin/pip install kokoro soundfile
# oppure: ./venv-kokoro/bin/pip install -r requirements-kokoro.txt

# LLM locale
ollama pull gemma4:26b        # o il modello che preferisci
```

## Uso

```bash
# interfaccia web (il modo consigliato)
./avvia_studio.sh              # -> http://localhost:8777

# pipeline da terminale
./pipeline.sh --storia moise   # una storia
./pipeline.sh                  # tutte, saltando gia' fatto
```

Montaggio singolo (carousel + entrambi i reel):
```bash
./venv/bin/python assemble.py --slug <slug>
```

Aggiungere una città:
```bash
./venv/bin/python nuova_citta.py --slug napoli --nome Napoli
```

## Struttura

| File | Ruolo |
|---|---|
| `studio.py` + `studio.html` | server Flask + interfaccia web |
| `scrittore_storie.py` | scrittura 12 tavole con LLM + critica |
| `suggest_storie.py` | proposta storie da Wikipedia |
| `generate_images.py` | immagini SDXL (GPU o CPU) + prompt CLIP |
| `cover.py` | copertina brand per città |
| `voice.py` | voce Kokoro italiana + durate per tavola |
| `synth_music.py` | musica procedurale originale |
| `assemble.py` | carousel + reel IG + reel TikTok (safe-zone, watermark, ffmpeg) |
| `look.py` | grading "cinematic dark" |
| `db_storie.py` | SQLite deduplica tra città |
| `citta_lib.py` / `citta.json` | registro città e path canonici |
| `pipeline.py` / `workflow.py` | orchestrazione da terminale |
| `regen_worker.py` | worker rigenerazione tavole |

## Note da X99 da server

Sì, funziona pure solo su CPU (28 core, nessuna GPU): le immagini richiedono
pochi minuti l'una, il resto della pipeline (voce, musica, montaggio) è
veloce. La generazione procede in background: puoi chiudere la pagina e
riaprirla quando vuoi.

## Licenza

MIT — vedi [LICENSE](LICENSE).
