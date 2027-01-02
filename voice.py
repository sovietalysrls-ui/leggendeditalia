# -*- coding: utf-8 -*-
"""Genera la traccia vocale italiana di ogni storia con Kokoro ufficiale (voce 'im_nicola').
Uso: python voice.py [--slug slug ...]
Scrive output/<slug>/voce.wav e durate_tavole.txt per il montaggio."""
import argparse, hashlib, json, os, re
import pronuncia
import numpy as np
import soundfile as sf

BASE = os.path.dirname(os.path.abspath(__file__))
SLUGS = ["biscione", "oca_ambrose", "dragagna", "cranio_ospedale", "ultima_cena", "moise", "re_magi"]
SR = 22050

_pipe = None
def engine():
    global _pipe
    if _pipe is None:
        from kokoro import KPipeline
        p = KPipeline(lang_code='i')
        # dove lavora la voce lo dice il controllo del sistema (STUDIO_VOCE). Sul processore
        # usa tutti i core veri (OMP_NUM_THREADS). Sulla scheda video si prova; se non va, processore.
        dove = 'cpu'
        if os.environ.get("STUDIO_VOCE") == "gpu":
            try:
                import torch
                if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2500 * 1024 * 1024:
                    p.model = p.model.to('cuda'); dove = 'cuda'
            except Exception:
                dove = 'cpu'
        if dove == 'cpu':
            p.model = p.model.to('cpu')
        print(f"voce: lavoro su {'scheda video' if dove == 'cuda' else 'processore'}", flush=True)
        _pipe = p
    return _pipe

VOCE = "im_nicola"

# il testo per la voce passa dal dizionario delle pronunce (pronuncia.py): stesse
# regole degli audiolibri. `pulisci` resta qui col suo nome per chi lo usava gia'.
pulisci = pronuncia.pulisci
testo_voce = pronuncia.testo_voce

def parla(testo, out_wav, speed=1.0):
    """sintetizza con il pacchetto ufficiale kokoro e salva l'audio."""
    pipe = engine()
    def _pezzi():
        # sulla scheda video l'audio torna come dato della scheda: va riportato nella memoria normale
        return [np.asarray(a.detach().cpu().numpy() if hasattr(a, "detach") else a, dtype=np.float32)
                for _, _, a in pipe(testo, voice=VOCE, speed=speed)]
    try:
        chunks = _pezzi()
    except Exception as e:
        if "cuda" not in str(next(pipe.model.parameters()).device):
            raise
        print(f"voce: sulla scheda video ha dato errore ({str(e)[:80]}): continuo sul processore", flush=True)
        pipe.model = pipe.model.to('cpu')
        chunks = _pezzi()
    if not chunks:
        chunks = [np.zeros(24000, dtype=np.float32)]
    sf.write(out_wav, np.concatenate(chunks), 24000)
    return out_wav

def read_wav(path):
    data, sr = sf.read(path, dtype="float32")
    if data.ndim > 1:
        data = data[:, 0]
    if sr != SR:
        n = int(round(len(data) * SR / sr))
        data = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(data)), data)
    return data, SR

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", nargs="*", default=SLUGS)
    ap.add_argument("--speed", type=float, default=1.0)
    args = ap.parse_args()

    import wave
    for slug in args.slug:
        import citta_lib
        p = f"{citta_lib.outdir(citta_lib.citta_di(slug), slug)}/sceneggiatura.json"
        if not os.path.exists(p):
            print(f"{slug}: manca sceneggiatura, salto")
            continue
        d = json.load(open(p, encoding="utf-8"))
        tavole = d["tavole"]
        out_wav = f"{citta_lib.outdir(citta_lib.citta_di(slug), slug)}/voce.wav"
        # ---- ogni pezzo (copertina, tavola, schermata finale) ha il suo file audio ----
        # Il nome del file dipende dal testo che la voce legge davvero (dopo il
        # dizionario delle pronunce). Se cambi una parola o una pronuncia, cambia
        # solo il pezzo che la contiene: gli altri si riusano, non si rileggono.
        _c = citta_lib.citta_di(slug)
        cartella = f"{citta_lib.outdir(_c, slug)}/voce_pezzi"
        os.makedirs(cartella, exist_ok=True)
        pezzi = pronuncia.testi_della_storia(d, _c)
        segments, usati, nuovi, riusati = [], set(), [], 0
        for pz in pezzi:
            chiave = hashlib.sha1(f"{VOCE}|{args.speed}|{pz['testo']}".encode("utf-8")).hexdigest()[:16]
            f = f"{cartella}/{chiave}.wav"
            usati.add(f"{chiave}.wav")
            if os.path.exists(f) and os.path.getsize(f) > 1000:
                riusati += 1
            else:
                tmp = f"{cartella}/.{chiave}.inlavorazione.wav"
                parla(pz["testo"], tmp, args.speed)
                os.replace(tmp, f)
                nuovi.append(pz)
            data, sr = read_wav(f)
            dur = len(data) / sr
            if pz["tipo"] == "copertina":
                meta = {"n": 0, "cover": True, "sec_target": max(4.0, dur + 1.0)}
                print(f"  {slug} COVER: {meta['sec_target']:.1f}s", flush=True)
            elif pz["tipo"] == "chiusura":
                # 1,5 s di coda: la domanda resta a schermo un attimo dopo l'ultima parola
                meta = {"n": 99, "chiusura": True, "sec_target": max(5.0, dur + 1.5)}
                print(f"  {slug} CHIUSURA: {meta['sec_target']:.1f}s", flush=True)
            else:
                meta = {"n": pz["n"]}
                print(f"  {slug} tavola {int(pz['n']):02d}: {dur:.1f}s", flush=True)
            segments.append((data, dur, meta))
        # via i pezzi che non servono piu' (testi vecchi)
        for vecchio in os.listdir(cartella):
            if vecchio.endswith(".wav") and vecchio not in usati:
                os.remove(f"{cartella}/{vecchio}")
        # cosa ha letto la voce: lo studio lo confronta per sapere se e' da rifare
        with open(f"{citta_lib.outdir(_c, slug)}/voce_testi.json", "w", encoding="utf-8") as fj:
            json.dump([pz["testo"] for pz in pezzi], fj, ensure_ascii=False)
        quali = ", ".join("copertina" if p["tipo"] == "copertina" else "finale" if p["tipo"] == "chiusura"
                          else f"tavola {p['n']}" for p in nuovi) or "nessuno"
        print(f"VOCE|{len(nuovi)}|{riusati}|{quali}", flush=True)

        # durata esatta per tavola (min 5s): il video userà questi stessi valori
        # e l'audio viene riempito di silenzio fino a essa -> sincrono perfetto
        secs = []
        parts = []
        for data, dur, t in segments:
            sec = t.get("sec_target") or max(5.0, dur + 0.7)
            secs.append(f"{sec:.2f}")
            parts.append(data)
            pad = sec - dur
            if pad > 0:
                parts.append(np.zeros(int(pad * SR), dtype=np.float32))
        with open(f"{citta_lib.outdir(citta_lib.citta_di(slug), slug)}/durate_tavole.txt", "w") as f:
            f.write(" ".join(secs))
        mix = np.concatenate(parts)
        stereo = np.stack([mix, mix], axis=1)
        pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
        with wave.open(out_wav, "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        print(f"{slug}: voce.wav — {len(mix)/SR:.1f}s su {len(tavole)} tavole", flush=True)

if __name__ == "__main__":
    main()
