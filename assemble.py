# -*- coding: utf-8 -*-
"""Assembla finale: carousel 4:5 con overlay, frame Reel 9:16, video con musica."""
import json, os, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import look as look_mod

import argparse
BASE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("--slug", required=True)
args = ap.parse_args()
SLUG = args.slug
import citta_lib
_C = citta_lib.citta_di(SLUG)
FDIR = f"{citta_lib.outdir(_C, SLUG)}/images"
OUT = f"{citta_lib.outdir(_C, SLUG)}"
os.makedirs(f"{OUT}/carousel", exist_ok=True)
os.makedirs(f"{OUT}/reel_frames", exist_ok=True)

FONT_TITLE = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_BADGE = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

script = json.load(open(f"{OUT}/sceneggiatura.json", encoding="utf-8"))
tavole = script["tavole"]
# storie scritte prima della v2.8.8 possono avere " / " al posto dell'a capo:
# sul video deve andare l'a capo, mai la barra
import re as _re
for _t in tavole:
    _t["overlay"] = _re.sub(r"[ \t]*\s/\s[ \t]*", "\n", str(_t.get("overlay") or "")).strip()
N = len(tavole)

def draw_text(draw, xy, text, font, fill=(245,240,230), shadow=True, align="left", spacing=6):
    x, y = xy
    for line in text.split("\n"):
        if shadow:
            for dx, dy in [(3,3),(2,2),(-1,1),(1,-1)]:
                draw.text((x+dx, y+dy), line, font=font, fill=(0,0,0,200), anchor=None)
        draw.text((x, y), line, font=font, fill=fill)
        y += font.size + spacing

def scrim_bottom(img, alpha=200, height_ratio=0.55):
    """gradient scuro dal basso per leggibilità testo"""
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0,0,0,0))
    d = ImageDraw.Draw(overlay)
    top = int(h * (1 - height_ratio))
    for i in range(h - top):
        a = int(alpha * (i / (h - top)) ** 1.4)
        d.line([(0, top + i), (w, top + i)], fill=(5, 5, 10, a))
    return Image.alpha_composite(img.convert("RGBA"), overlay)

def wrap_lines(lines, font, max_w, d):
    """wrappa ogni riga perche' nulla venga tagliato in orizzontale"""
    out = []
    for ln in lines:
        words = ln.split(" ")
        cur = ""
        for w_ in words:
            test = (cur + " " + w_).strip()
            if d.textbbox((0,0), test, font=font)[2] <= max_w or not cur:
                cur = test
            else:
                out.append(cur)
                cur = w_
        if cur:
            out.append(cur)
    return out

def make_carousel():
    paths = []
    # copertina come prima slide
    cover = f"{FDIR}/cover.png"
    if os.path.exists(cover):
        src = fill_crop(Image.open(cover).convert("RGB"), 1080, 1350)
        p = f"{OUT}/carousel/cover.png"
        src.save(p, quality=92)
        paths.append(p)
        print("carousel:", p)
    for t in tavole:
        src = Image.open(f"{FDIR}/tavola_{t['n']:02d}.png").convert("RGBA")
        # crop bordi (artefatti SD) mantenendo il ratio 4:5
        w0, h0 = src.size
        cw, ch = int(w0 * 0.92), int(w0 * 0.92 / 0.8)
        src = src.crop(((w0 - cw) // 2, (h0 - ch) // 2, (w0 + cw) // 2, (h0 + ch) // 2))
        src = src.resize((1080, 1350), Image.LANCZOS)
        # look gia' incorporato al salvataggio (generate/regen): niente doppio grading
        img = scrim_bottom(src)
        d = ImageDraw.Draw(img)
        # testo: auto-fit con wrap — grande per hook/CTA, medio per le altre,
        # mai tagliato: le righe lunghe vanno a capo, il font si riduce se serve
        lines = t["overlay"].split("\n")
        size0 = 64 if t["ruolo"] in ("hook", "CTA") else 52
        f, lines = fit_text_block(d, lines, 1080, 1080 - 200, 560, size0)
        size = f.size
        block_h = len(lines) * (size + 12)
        y = max(140, 1350 - block_h - 120)  # mai sopra il bordo, 120px dal basso
        top_y = y
        for line in lines:
            bb = d.textbbox((0,0), line, font=f)
            lw = bb[2]-bb[0]
            x = (1080 - lw) // 2
            for dx, dy in [(3,3),(2,2),(-1,-1),(1,1)]:
                d.text((x+dx, y+dy), line, font=f, fill=(0,0,0))
            d.text((x, y), line, font=f, fill=(245,240,228))
            y += size + 12
        # linea decorativa dorata sopra il testo
        d.line([(430, top_y - 34), (650, top_y - 34)], fill=(200,170,90), width=3)
        p = f"{OUT}/carousel/tavola_{t['n']:02d}.png"
        img.convert("RGB").save(p, quality=92)
        paths.append(p)
        print("carousel:", p)
    # schermata finale come ultima slide
    fine = f"{FDIR}/chiusura.png"
    if os.path.exists(fine):
        p = f"{OUT}/carousel/chiusura.png"
        fill_crop(Image.open(fine).convert("RGB"), 1080, 1350).save(p, quality=92)
        paths.append(p)
        print("carousel:", p)
    return paths

def fill_crop(img, W, H):
    """scale-to-fill + crop centrato: l'immagine riempie sempre il frame 9:16,
    nessuna barra sopra o sotto, nessuna distorsione"""
    w, h = img.size
    scale = max(W / w, H / h)
    img = img.resize((int(w * scale + 0.5), int(h * scale + 0.5)), Image.LANCZOS)
    w2, h2 = img.size
    return img.crop(((w2 - W) // 2, (h2 - H) // 2, (w2 - W) // 2 + W, (h2 - H) // 2 + H))

def fit_text_block(d, lines, W, max_w, max_block, size0):
    """riduce il font finche' il blocco di testo sta ENTRO max_w x max_block.
    Ritorna (font, righe wrappate)."""
    size = size0
    while size > 28:
        f = ImageFont.truetype(FONT_TITLE, size)
        wrapped = wrap_lines(lines, f, max_w, d)
        widest = max(d.textbbox((0, 0), ln, font=f)[2] for ln in wrapped)
        block_h = len(wrapped) * (size + 12)
        if widest <= max_w and block_h <= max_block:
            return f, wrapped
        size -= 2
    return ImageFont.truetype(FONT_TITLE, size), wrapped

# --- safe-zone per piattaforma (px su 1080x1920) -------------------------
# IG Reels: in basso didascalia + ticker audio + barra; in alto niente.
# TikTok: UI piu' densa — tab in alto, descrizione a sinistra, music ticker
# e nav in basso, colonna icone a destra: testo piu' in alto e piu' stretto.
PIATTAFORME = {
    "ig": {"side": 100, "bottom": 420, "scrim": 210, "hook": 72, "altro": 60,
           "wm_y": 165, "wm_size": 42, "wm_alpha": 175},
    "tt": {"side": 140, "bottom": 560, "scrim": 220, "hook": 68, "altro": 56,
           "wm_y": 200, "wm_size": 38, "wm_alpha": 150},
}

def watermark(img, cfg):
    """brand discreto in alto a sinistra: zona libera su entrambe le
    piattaforme (IG ha icone in alto a destra, TikTok le tab al centro)"""
    nome = citta_lib.REG.get(_C, {}).get("nome", _C).upper()
    txt = f"{nome} \u00b7 STORIE"
    f = ImageFont.truetype(FONT_TITLE, cfg["wm_size"])
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    x, y, a = 60, cfg["wm_y"], cfg["wm_alpha"]
    for dx, dy in [(2, 2), (1, 1), (-1, 1), (1, -1)]:
        d.text((x + dx, y + dy), txt, font=f, fill=(0, 0, 0, a // 2))
    d.text((x, y), txt, font=f, fill=(200, 170, 90, a))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")

def make_reel_frames(platform="ig"):
    """frame 1080x1920 full-bleed per la piattaforma indicata: immagine a
    tutta altezza, testo dentro la safe-zone della piattaforma, brand in alto"""
    cfg = PIATTAFORME[platform]
    fdir = f"{OUT}/reel_frames_{platform}"
    os.makedirs(fdir, exist_ok=True)
    paths = []
    cover = f"{FDIR}/cover.png"
    if os.path.exists(cover):
        p = f"{fdir}/frame_00.png"
        # niente filigrana sulla copertina: il nome della citta' e' gia' scritto in grande
        fill_crop(Image.open(cover).convert("RGB"), 1080, 1920).save(p)
        paths.append(p)
    for t in tavole:
        src = Image.open(f"{FDIR}/tavola_{t['n']:02d}.png").convert("RGB")
        # immagini gia' fatte possono avere una cornice chiara disegnata dal modello:
        # il carousel la tagliava (crop 8%), il reel no -> bordi bianchi a lato
        img = fill_crop(look_mod.togli_bordi(src), 1080, 1920)  # look gia' incorporato, niente doppio grading
        img = scrim_bottom(img, alpha=cfg["scrim"], height_ratio=0.5)
        d = ImageDraw.Draw(img)
        max_w = 1080 - 2 * cfg["side"]
        max_block = 520
        size0 = cfg["hook"] if t["ruolo"] in ("hook", "CTA") else cfg["altro"]
        f, lines = fit_text_block(d, t["overlay"].split("\n"), 1080, max_w, max_block, size0)
        size = f.size
        block_h = len(lines) * (size + 12)
        y = 1920 - cfg["bottom"] - block_h  # sopra la zona UI della piattaforma
        top_y = y
        for line in lines:
            bb = d.textbbox((0, 0), line, font=f)
            x = (1080 - (bb[2] - bb[0])) // 2
            for dx, dy in [(3, 3), (2, 2), (-1, -1), (1, 1)]:
                d.text((x + dx, y + dy), line, font=f, fill=(0, 0, 0))
            d.text((x, y), line, font=f, fill=(245, 240, 228))
            y += size + 12
        d.line([(430, top_y - 34), (650, top_y - 34)], fill=(200, 170, 90), width=3)
        img = watermark(img, cfg)
        p = f"{fdir}/frame_{t['n']:02d}.png"
        img.save(p)
        paths.append(p)
    # schermata finale (invito a seguire): senza filigrana, come la copertina
    fine = f"{FDIR}/chiusura.png"
    if os.path.exists(fine):
        p = f"{fdir}/frame_99.png"
        fill_crop(Image.open(fine).convert("RGB"), 1080, 1920).save(p)
        paths.append(p)
    return paths

def make_reel(frames, music, out_mp4, voice=None, durate=None, tag=""):
    """Sincrono: ogni tavola dura ESATTamente la voce che la legge.
    Montaggio in due passate (segmenti separati + concat demuxer) per
   consumare poca RAM."""
    import wave as _wave
    n = len(frames)
    sec_list = None
    if durate and os.path.exists(durate):
        sec_list = [float(x) for x in open(durate).read().split()][:n]
        while len(sec_list) < n:
            sec_list.append(5.0)
    if sec_list is None and voice and os.path.exists(voice):
        with _wave.open(voice, "rb") as w:
            dur_tot = w.getnframes() / w.getframerate()
        sec_list = [max(5.0, dur_tot / n)] * n
    if sec_list is None:
        sec_list = [5.0] * n

    tot = sum(sec_list)
    segdir = f"{OUT}/seg{('_' + tag) if tag else ''}"
    os.makedirs(segdir, exist_ok=True)
    pref = (f"[{tag}] " if tag else "")

    # PASSATA 1: un mp4 per tavola, durata esatta in frame.
    # Ogni pezzo e' un ffmpeg a se' e usa in pratica un core solo (lo zoom non si divide):
    # quindi se ne fanno piu' insieme, quanti ne indica il controllo del sistema.
    def _un_pezzo(i, f, s):
        ns = int(round(s * 25))
        f0 = min(0.35, s / 3.0)
        fade_in = f0 if i > 0 else 0.6
        vf = (f"scale=2160:3840,"
              f"zoompan=z='1+0.06*on/{ns}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={ns}:s=1080x1920:fps=25,"
              f"fade=t=in:st=0:d={fade_in:.2f},fade=t=out:st={s - f0:.2f}:d={f0:.2f}")
        seg = f"{segdir}/seg_{i:02d}.mp4"
        cmd = ["ffmpeg", "-y", "-framerate", "25", "-loop", "1", "-i", f,
               "-vf", vf, "-frames:v", str(ns),
               "-c:v", "libx264", "-preset", "fast", "-crf", "23",
               "-pix_fmt", "yuv420p", seg]
        subprocess.run(cmd, check=True, capture_output=True)
        return i, s
    from concurrent.futures import ThreadPoolExecutor, as_completed
    insieme = max(1, min(n, int(os.environ.get("STUDIO_PARALLELO") or 0) or max(1, (os.cpu_count() or 2) // 2)))
    print(f"  {pref}{n} pezzi di video, {insieme} alla volta", flush=True)
    fatti = 0
    with ThreadPoolExecutor(max_workers=insieme) as ex:
        lavori = [ex.submit(_un_pezzo, i, f, s) for i, (f, s) in enumerate(zip(frames, sec_list))]
        for fu in as_completed(lavori):
            i, s = fu.result()          # se un pezzo fallisce, l'errore esce qui come prima
            fatti += 1
            print(f"  {pref}seg {fatti}/{n} (tavola {i+1}, {s:.1f}s)", flush=True)

    # lista concat
    lst = f"{segdir}/list.txt"
    with open(lst, "w") as fh:
        for i in range(n):
            fh.write(f"file 'seg_{i:02d}.mp4'\n")

    # PASSATA 2: concat video (stream copy) + audio finale
    if voice and os.path.exists(voice):
        if not os.path.exists(music):
            print("ATT: musica.wav assente, monto solo con la voce", flush=True)
            # la voce non sfuma MAI: l'ultima frase (l'invito a seguire) si deve sentire piena
            fc = f"[1:a]aresample=44100,asetpts=PTS-STARTPTS,apad,atrim=0:{tot:.2f}[mixf]"
            inputs = ["-f", "concat", "-safe", "0", "-i", lst, "-i", voice]
            cmd = ["ffmpeg", "-y"] + inputs + [
                "-filter_complex", fc, "-map", "0:v", "-map", "[mixf]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", out_mp4]
            subprocess.run(cmd, check=True, capture_output=True)
            print(f"Reel{pref[:-1]} (senza musica):", out_mp4, f"({tot:.0f}s)")
            return
        fc = (f"[2:a]aresample=44100,asetpts=PTS-STARTPTS,apad[vce];"
              f"[1:a]apad,afade=t=in:st=0:d=1.5[mus];"
              "[vce]asplit=2[vce1][vce2];"
              # sidechaincompress scarica i sample buffering quando un input
              # arriva a EOF: se la catena finisce in meta' si perdono fino a
              # ~1s di audio in modo non deterministico. Tenendo tutti i flussi
              # infiniti (apad) e con un unico atrim finale si e' stabili al ms.
              "[mus][vce1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400:makeup=1[duck];"
              # sfumatura finale SOLO sulla musica: prima era sul miscuglio e spegneva
              # anche la voce negli ultimi 3 secondi (proprio sull'invito a seguire)
              f"[duck]volume=0.5,afade=t=out:st={max(0, tot - 3.5):.1f}:d=3[musq];"
              "[musq][vce2]amix=inputs=2:duration=longest:normalize=0[mix];"
              f"[mix]atrim=0:{tot:.2f}[mixf]")
        inputs = ["-f", "concat", "-safe", "0", "-i", lst, "-i", music, "-i", voice]
        cmd = ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", fc, "-map", "0:v", "-map", "[mixf]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", out_mp4]
    elif music and os.path.exists(music):
        fc = (f"[1:a]atrim=0:{tot:.2f},afade=t=in:st=0:d=1.5,"
              f"afade=t=out:st={max(0, tot - 3.5):.1f}:d=3[aout]")
        inputs = ["-f", "concat", "-safe", "0", "-i", lst, "-i", music]
        cmd = ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", out_mp4]
    else:
        cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
               "-c:v", "copy", "-an", "-movflags", "+faststart", out_mp4]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"Reel{pref[:-1]}:", out_mp4, f"({tot:.0f}s)")

if __name__ == "__main__":
    import shutil
    # la schermata finale si ridisegna a ogni montaggio: cosi' c'e' sempre (anche
    # nelle storie vecchie) e ha sempre i testi aggiornati
    import cover as _cover
    _cover.make_chiusura(SLUG, _C)
    make_carousel()
    voice = f"{OUT}/voce.wav" if os.path.exists(f"{OUT}/voce.wav") else None
    durate = f"{OUT}/durate_tavole.txt" if os.path.exists(f"{OUT}/durate_tavole.txt") else None
    out_files = {}
    for plat, tag in (("ig", "IG"), ("tt", "TikTok")):
        frames = make_reel_frames(plat)
        out_mp4 = f"{OUT}/reel_{SLUG}_{tag}.mp4"
        print(f"--- export {tag} ---", flush=True)
        # monto su un file provvisorio e lo scambio alla fine: finche' il montaggio
        # non e' finito, nello studio resta visibile il video vecchio (prima il
        # riquadro restava nero per tutta la durata del montaggio)
        tmp_mp4 = f"{OUT}/.inlavorazione_{tag}.mp4"
        make_reel(frames, f"{OUT}/musica.wav", tmp_mp4, voice=voice, durate=durate, tag=tag)
        os.replace(tmp_mp4, out_mp4)
        out_files[tag] = out_mp4
    # compatibilita': il nome storico resta il versione Instagram
    shutil.copy(out_files["IG"], f"{OUT}/reel_{SLUG}.mp4")
    # pulizia frame intermedi della vecchia cartella a nome unico
    old = f"{OUT}/reel_frames"
    if os.path.isdir(old):
        shutil.rmtree(old, ignore_errors=True)
    # didascalie: un file per piattaforma. caption.txt resta (= quella di Instagram)
    # per i programmi che lo leggevano gia'.
    _ig = (script.get("caption_ig") or script.get("caption") or "").strip()
    _tt = (script.get("caption_tt") or "").strip()
    for _nome, _testo in (("caption.txt", _ig), ("caption_instagram.txt", _ig), ("caption_tiktok.txt", _tt)):
        if _testo:
            with open(f"{OUT}/{_nome}", "w", encoding="utf-8") as f:
                f.write(_testo + "\n")
    print("Didascalie salvate: caption_instagram.txt, caption_tiktok.txt")
    print("Export:", out_files["IG"], "|", out_files["TikTok"])
