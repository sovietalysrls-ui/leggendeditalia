# -*- coding: utf-8 -*-
"""Sintetizzatore procedurale — musica dark cinematic originale per il carosello Milano."""
import hashlib
import numpy as np, wave, os
BASE = os.path.dirname(os.path.abspath(__file__))

SR = 44100
BPM = 72
BEAT = 60.0 / BPM  # 0.833s

def t_axis(dur): return np.arange(int(SR * dur)) / SR

def lowpass(x, cutoff):
    # filtro one-pole semplice
    rc = 1.0 / (2 * np.pi * cutoff)
    dt = 1.0 / SR
    a = dt / (rc + dt)
    y = np.zeros_like(x)
    acc = 0.0
    # versione vettorializzata approssimata con lfilter manuale (chunk)
    from scipy.signal import lfilter
    return lfilter([a], [1, a - 1], x)

def env_ad(n, a, d, s=0.0, r=0.0, total=None):
    """inviluppo attack-decay(-sustain-release)"""
    e = np.zeros(n)
    na, nd = int(a * SR), int(d * SR)
    na = min(na, n); nd = min(nd, n - na)
    e[:na] = np.linspace(0, 1, na)
    e[na:na+nd] = np.linspace(1, s, nd)
    if r > 0:
        nr = int(r * SR)
        if na + nd + nr <= n:
            e[na+nd:na+nd+nr] = np.linspace(s, 0, nr)
    return e

def saw(freq, dur, detune=0.0):
    t = t_axis(dur)
    f = freq * (2 ** (detune / 1200.0))
    ph = (t * f) % 1.0
    return 2 * ph - 1

def strings(freq, dur, vol=0.2, cutoff=900):
    """archi finti: 3 saw detunati + lowpass + attack lento"""
    n = int(SR * dur)
    x = (saw(freq, dur, -6) + saw(freq, dur, 5) + saw(freq * 0.5, dur, 0)) / 3.0
    from scipy.signal import lfilter
    a = (1.0 / SR) / (1.0 / (2 * np.pi * cutoff) + 1.0 / SR)
    x = lfilter([a], [1, a - 1], x)
    e = env_ad(n, dur * 0.35, dur * 0.5, s=0.7, r=dur * 0.3)
    return x * e * vol

def piano(freq, dur=2.5, vol=0.25):
    """piano finto: parziali con decay esponenziale"""
    t = t_axis(dur)
    x = np.zeros_like(t)
    for k, amp in [(1, 1.0), (2, 0.5), (3, 0.25), (4, 0.12), (5, 0.06)]:
        x += amp * np.sin(2 * np.pi * freq * k * t) * np.exp(-t * (1.2 + k * 0.5))
    # hammer noise
    noise = np.random.randn(len(t)) * np.exp(-t * 60) * 0.15
    return (x + noise) * vol

def taiko(vol=0.5, dur=1.2):
    t = t_axis(dur)
    f = 90 * np.exp(-t * 8) + 45
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5)
    noise = np.random.randn(len(t)) * np.exp(-t * 40) * 0.4
    return (x + noise) * vol

def sub(freq, dur, vol=0.3):
    t = t_axis(dur)
    return np.sin(2 * np.pi * freq * t) * env_ad(len(t), 0.05, dur, s=0.6, r=dur*0.4) * vol

def heartbeat(vol=0.35):
    return taiko(vol=vol, dur=0.5)

def drone(freq, dur, vol=0.12):
    n = int(SR * dur)
    x = saw(freq, dur, -4) + saw(freq, dur, 4)
    from scipy.signal import lfilter
    a = (1.0 / SR) / (1.0 / (2 * np.pi * 220) + 1.0 / SR)
    x = lfilter([a], [1, a - 1], x)
    lfo = 0.5 + 0.5 * np.sin(2 * np.pi * 0.13 * t_axis(dur))
    return x * (0.6 + 0.4 * lfo) * vol

def reverb(x, mix=0.25):
    from scipy.signal import fftconvolve
    ir_len = int(SR * 1.8)
    ir = np.random.randn(ir_len) * np.exp(-np.linspace(0, 9, ir_len))
    ir[:int(SR*0.02)] *= np.linspace(0, 1, int(SR*0.02))
    wet = fftconvolve(x, ir)[:len(x)]
    return x * (1 - mix) + wet * mix

def place(buf, x, start):
    i = int(start * SR)
    j = min(i + len(x), len(buf))
    if i < len(buf):
        buf[i:j] += x[:j - i]

# ---------- composizione parametrizzata ----------
D, F, G, A, Bb = 146.83, 174.61, 196.00, 220.00, 233.08  # D3 F3 G3 A3 Bb3
D4, F4, A4, D5 = 293.66, 349.23, 440.00, 587.33

def componi(total, k=1.0):
    """Struttura in 4 sezioni, scalata sulla durata totale.
    k = fattore di trasposizione (moltiplica ogni frequenza di drone/strings/piano/sub)."""
    S = total / 62.0
    def T(x): return x * S  # scala i tempi della partitura originale
    mix = np.zeros(int(SR * total))

    # SEZIONE 1: mistero — drone + piano sparse
    place(mix, drone(D / 2 * k, T(16) + 2), 0)
    for (bt, f) in [(T(1.2), D4), (T(4.5), A4), (T(7.0), F4), (T(10.5), D4), (T(12.5), Bb)]:
        place(mix, piano(f * k, 3.5, 0.22), bt)

    # SEZIONE 2: tensione — corda low + heartbeat
    place(mix, drone(D / 2 * k, T(20) + 2), T(12))
    place(mix, strings(D / 2 * k, T(14), 0.16), T(14))
    place(mix, strings(D * k, T(14), 0.10), T(16))
    t = T(14.0)
    while t < T(30):
        place(mix, heartbeat(0.3), t); place(mix, heartbeat(0.22), t + 0.28)
        t += 1.66
    for (bt, f) in [(T(16.0), F4), (T(19.5), D4), (T(23.0), A4), (T(26.5), G)]:
        place(mix, piano(f * k, 3, 0.18), bt)

    # SEZIONE 3: climax — taiko + archi pieni
    place(mix, sub(D / 4 * k, T(46) - T(30) + 2, 0.25), T(30))
    bt = T(30)
    while bt < T(46):
        place(mix, taiko(0.45), bt)
        if (bt - T(30)) % 3.32 < 0.1:
            place(mix, taiko(0.6), bt + 0.15)
        bt += 1.66
    place(mix, strings(D * k, T(15), 0.20), T(30))
    place(mix, strings(A * k, T(15), 0.14), T(30))
    place(mix, strings(D4 / 2 * k, T(15), 0.12), T(31))
    for (pbt, f) in [(30.0, D5), (32.5, A4), (35.0, F4), (37.5, D5), (40.0, A4), (42.5, D4)]:
        place(mix, piano(f * k, 3, 0.25), T(pbt))

    # SEZIONE 4: finale — drone che sfuma + ultimo colpo
    place(mix, drone(D / 2 * k, T(18) + 2), T(45))
    place(mix, strings(D / 2 * k, T(14), 0.12), T(46))
    for (pbt, f) in [(47.0, D4), (51.0, A4), (55.0, D4)]:
        place(mix, piano(f * k, 4, 0.2), T(pbt))
    place(mix, taiko(0.7, 2.5), T(58.5))
    place(mix, sub(D / 4 * k, 3, 0.3), T(58.5))

    mix = reverb(mix, 0.3)
    ta = t_axis(total)
    fade_in = np.minimum(ta / 1.5, 1.0)
    fade_out = np.minimum((total - ta) / 4.0, 1.0)
    mix *= fade_in * fade_out
    return mix / np.max(np.abs(mix)) * 0.9

def main():
    import argparse, json
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", required=True)
    args = ap.parse_args()
    import citta_lib
    _c = citta_lib.citta_di(args.slug)
    p = f"{citta_lib.outdir(_c, args.slug)}/sceneggiatura.json"
    n = len(json.load(open(p, encoding="utf-8"))["tavole"])
    # usa la durata della voce se disponibile (montaggio adattivo)
    voice = f"{citta_lib.outdir(_c, args.slug)}/voce.wav"
    if os.path.exists(voice):
        import wave
        with wave.open(voice, "rb") as w:
            total = w.getnframes() / w.getframerate() + 1.0
    else:
        total = n * 5 + 2
    # trasposizione deterministica per slug: ogni storia ha la sua "chiave"
    # (-2..+2 semitoni) ma la stessa storia suona sempre uguale.
    h = int(hashlib.md5(args.slug.encode()).hexdigest(), 16)
    k = 2 ** ((h % 5 - 2) / 12)
    # il synth usa np.random (rumore taiko/heartbeat, impulso riverbero):
    # semino il RNG dallo slug cosi' la stessa storia rigenera SEMPRE lo stesso audio.
    np.random.seed(h % (2 ** 32))
    print(f"{args.slug}: {n} tavole -> {total:.0f}s di musica (k={k:.4f})")
    mix = componi(total, k=k)
    stereo = np.stack([mix, mix], axis=1)
    pcm = (stereo * 32767).astype(np.int16)
    out = f"{citta_lib.outdir(_c, args.slug)}/musica.wav"
    with wave.open(out, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    print("Scritta:", out)

if __name__ == "__main__":
    main()
