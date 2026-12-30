# Workflow permanente - Storie e Leggende di Milano

> AGGIORNAMENTO 26/12: regole ora dentro generate_images.py (ERA_FIX + FIGURE_FIX,
> applicate automaticamente a ogni prompt; NEG usati da SDXL). Ultime 7 tavole
> critiche rigenerate su CPU con SDXL-Turbo e verify OK: cranio_ospedale 2/3/4/11,
> ultima_cena 7, moise 5/9. Vedi anche rigenera_fix2.py per la procedura.

## Problemi risolti definitivamente

### 1. Anacronismi (palazzi moderni, giacchette gialle, cantieri contemporary)
**Fix permanente:** `ERA_FIX` in `generate_images.py` viene applicato automaticamente a OGNI prompt.

```python
ERA_FIX = ("fifteenth century Milan, period accurate, medieval renaissance stone city, "
           "antique, no modern elements, no modern buildings, no contemporary clothes, "
           "no safety vests, no industrial equipment")
```

**Risultato:** anche se lo script sceneggiatura dice "cantiere" o "costruzione", 
SDXL riceve sempre "fifteenth century... no modern elements" → mai più palazzi moderni.

### 2. Figure fuse, braccia doppie, occhi doppi
**Fix permanente:** `FIGURE_FIX` si applica automaticamente quando il prompt contiene 
parole chiave (man, figure, knight, monk, etc).

```python
FIGURE_FIX = ("wide shot, human figures small in frame, seen from behind as dark silhouettes, "
              "faces hidden in shadow, no visible hands, EXACTLY ONE HEAD per figure, "
              "two arms only, no extra limbs, grounded on the ground, no floating figures, "
              "single clean silhouette, anatomically correct")
```

### 3. Prompt per le tavole critiche
Quando una tavola ha due figure o è un soggetto difficile, lo script sceneggiatura 
deve essere scritto così:
- **UNA figura sola** per tavola, oppure **due figure distanti** con "single figure only"
- **Mani**: evitare close-up di mani, usare "antique lantern" o "stone relief" invece
- **Figure grandi**: usare "seen from behind" o "silhouette" per evitare volti deformati

## Comando di verifica dopo ogni generazione

```bash
# Rigenera QA sheet
python3 <<'EOF'
from PIL import Image, ImageDraw
import glob
for slug in ['re_magi','biscione','oca_ambrose','dragagna','cranio_ospedale','ultima_cena','moise']:
    files = sorted(glob.glob(f'output/{slug}/images/tavola_*.png'))
    tw, th = 240, 300
    sheet = Image.new('RGB', (tw*4, th*3), 'black')
    d = ImageDraw.Draw(sheet)
    for i, f in enumerate(files[:12]):
        im = Image.open(f).resize((tw, th))
        sheet.paste(im, ((i%4)*tw, (i//4)*th))
        d.text(((i%4)*tw+5, (i//4)*th+5), f"{i+1}", fill='yellow')
    sheet.save(f'output/qa/{slug}.jpg', quality=82)
