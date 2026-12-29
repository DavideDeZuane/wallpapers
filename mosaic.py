#!/usr/bin/env python3
"""Genera le anteprime a mosaico e aggiorna i README.

Uso (dalla radice della repo):
    pip install pillow
    python3 mosaic.py                  # tutta la repo
    python3 mosaic.py berserk/manga    # solo questa cartella (e sottocartelle)

- README principale: una tessera-mosaico per collezione, 3 per riga
- README di ogni cartella: sfondi a dimensione intera, uno sotto l'altro
- Cartelle in GRID: griglia di miniature, ognuna linka all'originale

Riscrive solo la parte tra i marker <!-- mosaic:start/end -->: il resto
dei README lo puoi modificare a mano.
"""
import hashlib
import html
import re
import sys
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageOps

# --- Impostazioni -----------------------------------------------------------
GRID = {               # cartelle (e sottocartelle) da mostrare a griglia
    "berserk/manga",
    "mobile",
}
SPACING = 5            # spazio tra gli sfondi, in % della larghezza (0 = attaccati)
TILES_PER_ROW = 3      # collezioni per riga nel README principale
COLS = 4               # sfondi per riga nelle cartelle
COLS_PORTRAIT = 6      # come sopra, per le cartelle di sfondi verticali
ROWS_VISIBLE = 30      # oltre queste righe, il resto va in blocchi richiudibili
TITLES = {             # nomi da mostrare (default: nome cartella)
    "fma": "Fullmetal Alchemist",
    "hxh": "Hunter x Hunter",
    "jujutsu": "Jujutsu Kaisen",
    "lotr": "Lord of the Rings",
    "onepiece": "One Piece",
}
# ----------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent
OUT = ROOT / ".previews"
EXTS = {".jpg", ".jpeg", ".png", ".webp"}
START, END = "<!-- mosaic:start -->", "<!-- mosaic:end -->"
TILE, GAP = (640, 360), 14
used = set()


def natural(p):
    return [(0, int(s), "") if s.isdigit() else (1, 0, s.lower())
            for s in re.split(r"(\d+)", p.name) if s]


def images(d):
    return sorted((p for p in d.iterdir()
                   if p.is_file() and p.suffix.lower() in EXTS), key=natural)


def subdirs(d):
    """Sottocartelle che contengono immagini, a qualsiasi livello."""
    return sorted((p for p in d.iterdir()
                   if p.is_dir() and not p.name.startswith(".") and count(p)),
                  key=natural)


def count(d):
    return len(images(d)) + sum(count(s) for s in d.iterdir()
                                if s.is_dir() and not s.name.startswith("."))


def title(d):
    return TITLES.get(d.name) or d.name[:1].upper() + d.name[1:]


def digest(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else str(p).encode())
    return h.hexdigest()[:10]


def load(path, size):
    """Apre l'immagine e la ritaglia al centro alla dimensione richiesta."""
    with Image.open(path) as im:
        im.draft("RGB", (size[0] * 2, size[1] * 2))
        im = ImageOps.exif_transpose(im).convert("RGBA")
        bg = Image.new("RGBA", im.size, "black")
        return ImageOps.fit(Image.alpha_composite(bg, im).convert("RGB"),
                            size, Image.Resampling.LANCZOS)


def save(im, out):
    # GitHub ignora il CSS nei README: lo spazio è un bordo trasparente
    # dentro la miniatura, uguale su tutti i lati.
    pad = round(im.width * SPACING / 200)
    if pad:
        framed = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad))
        framed.paste(im, (pad, pad))
        im = framed
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "WEBP", quality=78, method=6)


def thumb(path, size):
    # L'hash nel nome rigenera la miniatura solo se lo sfondo cambia.
    out = (OUT / path.parent.relative_to(ROOT)
           / f"{path.stem}-{digest(path.read_bytes(), size, SPACING)}.webp")
    used.add(out)
    if not out.exists():
        save(load(path, size), out)
    return out


def boxes(n):
    """Riquadri della tessera per 1, 2, 3 o 4 sfondi."""
    w, h = TILE
    l, t = (w - GAP) // 2, (h - GAP) // 2
    r, b = l + GAP, t + GAP
    return {1: [(0, 0, w, h)],
            2: [(0, 0, l, h), (r, 0, w - r, h)],
            3: [(0, 0, l, h), (r, 0, w - r, t), (r, b, w - r, h - b)],
            4: [(0, 0, l, t), (r, 0, w - r, t),
                (0, b, l, h - b), (r, b, w - r, h - b)]}[n]


def cover(d):
    """Tessera unica con i primi 4 sfondi della collezione."""
    first = images(d)
    for s in subdirs(d):
        if len(first) >= 4:
            break
        first += images(s)
    first = first[:4]
    if not first:  # sfondi solo a livelli più profondi
        return cover(subdirs(d)[0])
    key = digest(*(p.read_bytes() for p in first), TILE, GAP, SPACING)
    rel = "-".join(d.relative_to(ROOT).parts)
    out = OUT / "_covers" / f"{rel}-{key}.webp"
    used.add(out)
    if not out.exists():
        canvas = Image.new("RGBA", TILE, (0, 0, 0, 0))
        for p, (x, y, w, h) in zip(first, boxes(len(first))):
            canvas.paste(load(p, (w, h)), (x, y))
        save(canvas, out)
    return out


def url(target, base):
    up = len(base.relative_to(ROOT).parts)
    return quote("../" * up + target.relative_to(ROOT).as_posix())


def tiles(dirs, base):
    rows = []
    # Con una riga incompleta la tabella si allargherebbe: larghezza fissa.
    fixed = ' width="260"' if len(dirs) < TILES_PER_ROW else ""
    for i in range(0, len(dirs), TILES_PER_ROW):
        cells = []
        for d in dirs[i:i + TILES_PER_ROW]:
            name = html.escape(title(d))
            link = quote(d.relative_to(base).as_posix())
            cells.append(
                f'<td align="center" width="{100 // TILES_PER_ROW}%">'
                f'<a href="{link}"><img src="{url(cover(d), base)}" alt="{name}"{fixed}>'
                f'<br><b>{name}</b></a></td>')
        rows.append("<tr>\n" + "\n".join(cells) + "\n</tr>")
    return "<table>\n" + "\n".join(rows) + "\n</table>"


def grid(imgs, base):
    ratios = []
    for p in imgs:
        with Image.open(p) as im:
            ratios.append(im.width / im.height)
    portrait = sorted(ratios)[len(ratios) // 2] < 1
    cols, size = (COLS_PORTRAIT, (270, 480)) if portrait else (COLS, (480, 270))
    width = int(100 / cols - 0.6)

    def block(chunk):
        # Un solo paragrafo: le miniature vanno a capo da sole ogni `cols`.
        return "<p>\n" + "\n".join(
            f'<a href="{quote(p.name)}"><img src="{url(thumb(p, size), base)}" '
            f'width="{width}%" alt="{html.escape(p.stem)}"></a>'
            for p in chunk) + "\n</p>"

    step = cols * ROWS_VISIBLE
    out = [block(imgs[:step])]
    for i in range(step, len(imgs), step):
        chunk = imgs[i:i + step]
        out.append(f"<details>\n<summary>{i + 1}–{i + len(chunk)}</summary>\n"
                   f"{block(chunk)}\n</details>")
    return "\n\n".join(out)


def full(imgs):
    return "\n\n".join(
        f'<a href="{quote(p.name)}"><img alt="{html.escape(p.name)}" '
        f'src="{quote(p.name)}"></a>' for p in imgs)


def is_grid(d):
    rel = d.relative_to(ROOT)
    return any(rel.is_relative_to(g) for g in GRID)


def write(d, body):
    f = d / "README.md"
    text = f.read_text(encoding="utf-8") if f.exists() else f"# {title(d)}\n"
    new = f"{START}\n{body}\n{END}"
    if START in text and END in text:
        text = text[:text.index(START)] + new + text[text.index(END) + len(END):]
    else:
        # Prima esecuzione: via le vecchie immagini a tutta larghezza,
        # mosaico subito sotto il titolo.
        text = re.sub(r"(?m)^<a href=[^>]*><img [^>]*></a>\s*$\n?", "", text)
        head, _, rest = text.partition("\n")
        text = f"{head}\n\n{new}\n\n{rest.strip()}".rstrip() + "\n"
    f.write_text(text, encoding="utf-8")


def build(d):
    subs, imgs = subdirs(d), images(d)
    parts = []
    if subs:
        parts.append(tiles(subs, d))
    if imgs:
        parts.append(grid(imgs, d) if is_grid(d) else full(imgs))
    write(d, "\n\n".join(parts))
    print(f"{d.relative_to(ROOT)}: {count(d)}")
    for s in subs:
        build(s)


def main():
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    if not target.is_dir() or not target.is_relative_to(ROOT):
        sys.exit(f"Cartella non trovata nella repo: {sys.argv[1]}")
    if not count(target):
        sys.exit(f"Nessuno sfondo in: {target}")
    build(target)
    # Elimina le anteprime di sfondi rimossi, solo nella parte rigenerata.
    # Le tessere (_covers) si puliscono solo con la repo intera.
    for f in (OUT / target.relative_to(ROOT)).rglob("*.webp"):
        if f not in used:
            f.unlink()


if __name__ == "__main__":
    main()
