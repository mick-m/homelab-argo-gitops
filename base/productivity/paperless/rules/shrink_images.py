# Pre-consume step (pre_consume.sh): shrink images drawn at more than MAX_DPI down to
# TARGET_DPI, in place, before OCR. OCRmyPDF (PAPERLESS_OCR_MODE=redo) renders each
# page at the resolution of its sharpest image, so a small logo stored at 960 px but
# drawn half an inch wide (~1,700 dpi; Stripe receipts) makes a 275-megapixel page:
# DecompressionBombError at the default limit, OOMKilled above it (2026-11-30).
# Shrunk to 300 dpi the page renders at ~8 Mpx. Text is untouched; images drawn at
# normal resolution (scans, photos) are left alone. Idempotent; never fails a file.
import os
import sys

MAX_DPI, TARGET_DPI = 600, 300


def _resample(stream, f, mode):
    import pikepdf
    from PIL import Image
    pil = pikepdf.PdfImage(stream).as_pil_image().convert(mode)
    w, h = max(1, round(pil.width * f)), max(1, round(pil.height * f))
    small = pil.resize((w, h), Image.LANCZOS)
    stream.write(small.tobytes())  # raw samples; pikepdf compresses on save
    stream.Width, stream.Height, stream.BitsPerComponent = w, h, 8
    stream.ColorSpace = pikepdf.Name.DeviceRGB if mode == "RGB" else pikepdf.Name.DeviceGray
    for k in ("/Filter", "/DecodeParms", "/Decode", "/Mask"):
        if k in stream:
            del stream[k]


def shrink(path):
    import pikepdf
    from ocrmypdf.pdfinfo import PdfInfo
    over = {}
    for i, page in enumerate(PdfInfo(path)):
        for im in page.images:
            dpi = float(max(im.dpi.x, im.dpi.y)) if im.dpi else 0.0
            if dpi > MAX_DPI:
                over.setdefault(i, {})[str(im.name)] = TARGET_DPI / dpi
    if not over:
        return 0
    n = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for i, scales in over.items():
            xobjs = pdf.pages[i].Resources.get("/XObject", {})
            for name, f in scales.items():
                key = name if name.startswith("/") else "/" + name
                if key not in xobjs:
                    continue
                raw = xobjs[key]
                if "/SMask" in raw:  # transparency: shrink with the image
                    _resample(raw.SMask, f, "L")
                _resample(raw, f, "RGB")
                n += 1
        pdf.save(path, compress_streams=True)
    return n


if __name__ == "__main__":
    path = os.environ.get("DOCUMENT_WORKING_PATH") or (sys.argv[1] if len(sys.argv) > 1 else "")
    if path.lower().endswith(".pdf"):
        try:
            n = shrink(path)
            if n:
                print(f"pre_consume: {os.path.basename(path)}: shrank {n} over-resolved image(s) to {TARGET_DPI} dpi")
        except Exception as e:  # noqa: BLE001 - never block an import
            print(f"pre_consume: {os.path.basename(path)}: left as is ({e})")
