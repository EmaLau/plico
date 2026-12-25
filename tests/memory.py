"""Memory test: a 150-page scan at 300 dpi goes through every tool of a server with little memory.

The server runs in a container with a hard limit (1.5 GB in CI); this client runs in another container, so its own
memory does not count:

    docker network create plico-mem
    docker run -d --name plico-mem --network plico-mem --memory 1536m --memory-swap 1536m plico:ci
    docker run --rm --network plico-mem -e MEMTEST_HOST=plico-mem -v "$PWD/tests:/tests:ro" \\
        --entrypoint python3 plico:ci /tests/memory.py

A tool fails the test if it does not answer 200, if the server stops answering (killed for memory) or if it takes more
than MEMTEST_TIMEOUT seconds: near the limit the kernel keeps dropping and re-reading files, and nothing moves.
Arguments: names of the tools to try (default: all). MEMTEST_PAGES changes the number of pages.
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import fitz
import numpy as np

HOST, PORT = os.environ.get("MEMTEST_HOST", "127.0.0.1"), int(os.environ.get("MEMTEST_PORT", "8080"))
PAGES = int(os.environ.get("MEMTEST_PAGES", "150"))
TIMEOUT = int(os.environ.get("MEMTEST_TIMEOUT", "1200"))  # seconds without an answer, for each tool
W, H = 2480, 3508  # A4 at 300 dpi
TMP = Path(tempfile.mkdtemp())


def scan_page(base: bytes, word: str, n: int) -> bytes:
    with fitz.open() as one:
        p = one.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=base)
        for k in range(6):
            p.insert_text((60, 90 + 40 * k), f"{word} {n + 1}.{k + 1} scanned paper", fontsize=20)
        return p.get_pixmap(dpi=300).tobytes("jpeg", jpg_quality=70)


def make_scan(path: Path, pages: int, word: str) -> list[Path]:
    """Colour scan: every page is one different JPEG at 300 dpi, with an invisible text layer as after OCR."""
    rng = np.random.default_rng(1)
    paper = (235 + rng.normal(0, 4, (H, W, 1))).clip(0, 255).astype(np.uint8).repeat(3, axis=2).tobytes()
    base = fitz.Pixmap(fitz.csRGB, W, H, paper, False).tobytes("jpeg", jpg_quality=70)
    doc, images = fitz.open(), []
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        jpgs = list(pool.map(scan_page, [base] * pages, [word] * pages, range(pages)))
    for n, jpg in enumerate(jpgs):
        img = path.with_name(f"{path.stem}-{n:03d}.jpg")
        img.write_bytes(jpg)
        images.append(img)
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=jpg)
        page.insert_text((60, 90), f"{word} {n + 1}", fontsize=20, render_mode=3)
    doc.save(path)
    doc.close()
    return images


def post(path: str, fields: dict, files: list[tuple[str, Path]]) -> tuple[int, int, bytes]:
    """Multipart request written piece by piece: (status, size of the answer, first bytes)."""
    b = uuid.uuid4().hex
    parts: list[bytes | Path] = [
        f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    for k, f in files:
        parts += [f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{f.name}"\r\n\r\n'.encode(), f, b"\r\n"]
    parts.append(f"--{b}--\r\n".encode())
    size = sum(p.stat().st_size if isinstance(p, Path) else len(p) for p in parts)
    c = http.client.HTTPConnection(HOST, PORT, timeout=TIMEOUT)
    try:
        c.putrequest("POST", path)
        c.putheader("Content-Type", f"multipart/form-data; boundary={b}")
        c.putheader("Content-Length", str(size))
        c.endheaders()
        for p in parts:
            if isinstance(p, bytes):
                c.send(p)
            else:
                with p.open("rb") as fh:
                    while chunk := fh.read(1 << 20):
                        c.send(chunk)
        r = c.getresponse()
        head, total = r.read(300), 0
        while chunk := r.read(1 << 20):
            total += len(chunk)
        return r.status, total + len(head), head
    finally:
        c.close()


def alive() -> bool:
    try:
        c = http.client.HTTPConnection(HOST, PORT, timeout=60)
        c.request("GET", "/healthz")
        return c.getresponse().status == 200
    except OSError:
        return False


def main() -> int:
    scan, other = TMP / "scan.pdf", TMP / "other.pdf"
    images = make_scan(scan, PAGES, "Alpha")
    make_scan(other, PAGES, "Beta")
    png = TMP / "sign.png"
    png.write_bytes(fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 400, 150), False).tobytes("png"))
    protected = TMP / "protected.pdf"
    with fitz.open(scan) as d:
        d.save(protected, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    print(f"scan of {PAGES} pages, {scan.stat().st_size >> 20} MB", flush=True)

    one = [("file", scan)]
    photos = [("files", p) for p in images]
    boxes = [{"page": n, "type": "highlight", "box": [0.1, 0.1, 0.5, 0.2]} for n in range(PAGES)]
    order = [[n, 90] for n in reversed(range(PAGES))]
    steps = [{"op": "redact", "terms": "Alpha"}, {"op": "stamp", "numbers": True}, {"op": "compress"}]
    cases = [  # name, path, fields, files
        ("info", "info", {}, one), ("thumbs", "thumbs", {"width": 400}, one),
        ("merge", "merge", {}, [("files", scan), ("files", other)]),
        ("split", "split", {"mode": "every", "every": 10}, one), ("organize", "organize", {"pages": json.dumps(order)}, one),
        ("rotate", "rotate", {}, one), ("compress", "compress", {}, one),
        ("img2pdf", "img2pdf", {"page": "a4"}, photos), ("pdf2img", "pdf2img", {"dpi": 300, "format": "jpg"}, one),
        ("pdf2xopp", "pdf2xopp", {}, one), ("pdf2xopp-images", "pdf2xopp", {"mode": "images", "dpi": 150}, one),
        ("protect", "protect", {"password": "x"}, one), ("unlock", "unlock", {"password": "x"}, [("file", protected)]),
        ("stamp", "stamp", {"numbers": "true", "watermark": "DRAFT"}, one + [("wm_image", png)]),
        ("ocr", "ocr", {"force": "true", "lang": "eng"}, one), ("pdfa", "pdfa", {}, one), ("repair", "repair", {}, one),
        ("metadata", "metadata", {"clean": "true"}, one), ("extract-images", "extract", {"kind": "images"}, one),
        ("extract-text", "extract", {"kind": "text"}, one), ("resize", "pages", {"mode": "resize", "paper": "a5"}, one),
        ("trim", "pages", {"mode": "trim"}, one), ("nup", "nup", {"n": 4}, one), ("booklet", "nup", {"mode": "booklet"}, one),
        ("sign", "sign", {}, one + [("image", png)]), ("annotate", "annotate", {"items": json.dumps(boxes), "flatten": "true"}, one),
        ("forms", "forms", {}, one), ("fill", "fill", {"values": "{}", "flatten": "true"}, one),
        ("redact", "redact", {"terms": "Alpha"}, one), ("compare", "compare", {}, [("file_a", scan), ("file_b", other)]),
        ("scan", "scan", {"mode": "color"}, photos), ("chain", "chain", {"steps": json.dumps(steps)}, [("files", scan)]),
    ]
    wanted, failed = set(sys.argv[1:]), []
    if unknown := wanted - {c[0] for c in cases}:
        sys.exit(f"unknown tools: {', '.join(sorted(unknown))}")
    for name, path, fields, files in cases:
        if wanted and name not in wanted:
            continue
        t = time.time()
        try:
            status, size, head = post(f"/api/{path}", fields, files)
            err = "" if status == 200 else f"HTTP {status} {head[:200]!r}"
        except (OSError, http.client.HTTPException) as e:
            size, err = 0, f"no answer: {e!r}"
        ok = not err and alive()
        print(f"{'OK ' if ok else 'ERR'} {name:16} {time.time() - t:6.1f} s  {size >> 20:5} MB  {err}", flush=True)
        if not ok:
            failed.append(name)
            for _ in range(60):  # with --restart the server comes back: the other tools are still worth a try
                if alive():
                    break
                time.sleep(1)
            else:
                print("the server does not come back: test stopped")
                break
    print("ALL OK" if not failed else f"FAILED: {', '.join(failed)}")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
