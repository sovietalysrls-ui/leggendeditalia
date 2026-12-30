# Come aggiungere una nuova citta'

## 1. Registra la citta'

```bash
python nuova_citta.py bergamo --nome Bergamo
python nuova_citta.py roma --nome Roma
```

Crea `archivio_storie/<citta>.json` (vuoto) e aggiunge la voce in `citta.json`.

## 2. Scrivi le storie (con controllo anti-duplicato)

Ogni storia nuova passa dal **DB globale** `db_storie.json`: prima di creare
qualsiasi file, `nuova_storia.py` controlla che titolo/keyword non siano gia'
usati nella stessa citta':

```bash
# solo controllo (exit 0 = nuova, exit 1 = duplicato)
python nuova_storia.py --citta bergamo --titolo "La Befana della Cavana" \
    --keywords "befana,strega,cavana" --check

# crea la storia: archivio + registro globale
python nuova_storia.py --citta bergamo --titolo "La Befana della Cavana" \
    --keywords "befana,strega,cavana"

# oppure con sceneggiatura completa gia' scritta in un JSON
python nuova_storia.py --citta bergamo --titolo "..." --keywords "..." --stories stories.json
```

Regole di deduplica: stesso titolo nella stessa citta', titolo quasi
identico (>70% parole in comune) o almeno 2 keyword in comune => BLOCCATO.
Storie di citta' diverse NON si escludono (una stessa leggenda puo' vivere
in piu' citta' con versioni diverse). Usa `--force` solo se vuoi rifarla.

Formato (vedi `archivio_storie/_template.json` e l'esempio completo in
`archivio_storie/milano.json`):

```json
{
  "slug_storia": {
    "titolo": "Il titolo",
    "slug": "slug_storia",
    "caption": "testo del post Instagram",
    "tavole": [
      { "n": 1, "ruolo": "hook", "overlay": "testo su schermo",
        "prompt": "dark cinematic illustration, ...", "umore": "mistero" }
    ]
  }
}
```

- `overlay` = testo grande sulla tavola (poco testo, va a capo con \n)
- `prompt` = descrizione dell'immagine (stile dark cinematic, poi il
  pipeline aggiunge automaticamente le regole di epoca e anatomia)
- ogni storia può avere quante tavole vuoi (il pannello ora pagina a 12)

Puoi anche importare tutto in un colpo (senza controllo duplicati):
```bash
python nuova_citta.py trento --nome Trento --stories stories_trento.json
```
Per avere comunque il controllo, registra ogni storia nel DB:
```bash
python db_storie.py --citta trento --titolo "..." --keywords "a,b" --check
```

## 3. Lancia il pipeline

```bash
python pipeline.py --citta bergamo            # tutte le storie della citta'
python pipeline.py --storia biscione oca_ambrose   # storie singole
```

Output in `output/<citta>/<storia>/`, export Desktop + zip aggiornato.

## 4. Pannello di revisione

`python studio.py` → http://localhost:8777
Le citta' appaiono come gruppi di tab nel pannello; le storie con più di
12 tavole vengono paginate automaticamente.

## Struttura del progetto

```
citta.json                  registro citta' (slug -> nome, titolo, archivio)
citta_lib.py                API unica per i path (non toccare gli script a mano)
db_storie.db                DB SQLite globale (storie: id, slug, citta, titolo, keywords, created_at)
db_storie.py                utilita' DB (crea_storia, controllo_duplicato, lista)
nuova_citta.py              registra una nuova citta'
nuova_storia.py             aggiunge una storia con controllo duplicati
look.py                     UNICA definizione del look (grana+vignettatura)
applica_look.py             applica/verifica il look su immagini esistenti (idempotente)
archivio_storie/
  milano.json               storie di milano (7 storie, formato sopra)
  bergamo.json, roma.json, ...
output/<citta>/<storia>/    sceneggiatura, images, history, carousel, reel
```

## Look finale uniforme

Grana + vignettatura sono definite solo in `look.py` e vengono
INCORPORATE nell'immagine al salvataggio (batch e rigenerazioni).
Dopo ogni rigenerazione lo studio rilancia `assemble.py`: carousel, frame
reel e video con MOVIMENTO vengono aggiornati alla nuova tavola.
Niente piu' tavole rigenerate "piu' lisce" delle altre.
