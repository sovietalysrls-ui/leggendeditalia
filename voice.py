# -*- coding: utf-8 -*-
"""Genera la traccia vocale italiana di ogni storia con Kokoro ufficiale (voce 'im_nicola').
Uso: python voice.py [--slug slug ...]
Scrive output/<slug>/voce.wav e durate_tavole.txt per il montaggio."""
import argparse, json, os, re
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
        p.model = p.model.to('cpu')
        _pipe = p
    return _pipe

def pulisci(testo):
    """rendi il testo leggibile dal TTS: via emoji e simboli, punteggiatura semplice."""
    t = testo.replace("\n", " ")
    t = re.sub(r"[^\w\sàèéìòóù.,;:!?'\u2019-]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def parla(testo, out_wav, speed=1.0):
    """sintetizza con il pacchetto ufficiale kokoro e salva l'audio."""
    pipe = engine()
    chunks = [np.asarray(a, dtype=np.float32) for _, _, a in pipe(testo, voice='im_nicola', speed=speed)]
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
        segments = []
        # copertina: intro brand della citta' + titolo
        import citta_lib as _cl
        _c = _cl.citta_di(slug)
        cover_text = pulisci(_cl.REG[_c].get("apribile", f"Storie, racconti e leggende di {_c}") + ".")
        tmp = f"/tmp/kokoro_{slug}_00.wav"
        parla(cover_text, tmp, args.speed)
        cdata, csr = read_wav(tmp)
        csec = max(4.0, len(cdata) / csr + 1.0)
        segments.append((cdata, len(cdata) / csr, {"n": 0, "cover": True, "sec_target": csec}))
        os.remove(tmp)
        print(f"  {slug} COVER: {csec:.1f}s", flush=True)
        for t in tavole:
            testo = pulisci(t.get("voce") or t["overlay"]) or "..."
            tmp = f"/tmp/kokoro_{slug}_{t['n']}.wav"
            parla(testo, tmp, args.speed)
            data, sr = read_wav(tmp)
            segments.append((data, len(data) / sr, t))
            os.remove(tmp)
            print(f"  {slug} tavola {t['n']:02d}: {len(data)/sr:.1f}s", flush=True)
        # schermata finale: invito a mettere like, seguire e commentare
        fine_text = pulisci(_cl.chiusura(_c).get("voce") or "")
        if fine_text:
            tmp = f"/tmp/kokoro_{slug}_fine.wav"
            parla(fine_text, tmp, args.speed)
            fdata, fsr = read_wav(tmp)
            # 1,5 s di coda: la domanda resta a schermo un attimo dopo l'ultima parola
            fsec = max(5.0, len(fdata) / fsr + 1.5)
            segments.append((fdata, len(fdata) / fsr, {"n": 99, "chiusura": True, "sec_target": fsec}))
            os.remove(tmp)
            print(f"  {slug} CHIUSURA: {fsec:.1f}s", flush=True)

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
