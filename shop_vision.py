"""Local CLIP worker. Only --setup downloads files, never uploads product photos."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent / ".shop-model"
BASE = "https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/"
FILES = {
    "tokenizer.json": "f7f3b7af117d467b58374797691a6438d3e6b9e9cef800dfd5dced7f697a90cd",
    "onnx/text_model_quantized.onnx": "73baab855d406190da9faa498cfedf65f15cf309f4cc7385b7b032e6d08e5c3a",
    "onnx/vision_model_quantized.onnx": "583fd1110a514667812fee7d684952aaf82a99b959760c8d7dca7e0ab9839299",
}
TYPES = {
    "Sneakers":"sneakers or athletic shoes", "Boots":"ankle or tall boots",
    "Loafers":"leather loafers", "Sandals":"sandals with straps", "Slides":"slide slippers",
    "T-Shirt":"a short sleeve t-shirt", "Long Sleeve":"a long sleeve t-shirt without a hood",
    "Hoodie":"a sweatshirt with a hood", "Shirt":"a button up collared shirt",
    "Sweatshirt":"a crewneck sweatshirt", "Sweater":"a knitted sweater", "Jacket":"a jacket or coat",
    "Jeans":"denim jeans", "Pants":"trousers or sweatpants", "Shorts":"a pair of shorts",
    "Socks":"a pair of socks", "Cap":"a baseball cap", "Bag":"a handbag or backpack",
    "Watch":"a wristwatch", "Belt":"a belt with buckle", "":"a label, a box, a logo or a size chart",
}
BRANDS = ("Nike|Adidas|Air Jordan|New Balance|Puma|Asics|Salomon|Vans|Converse|Reebok|UGG|Yeezy|"
          "Supreme|Off-White|Chrome Hearts|Stussy|BAPE|The North Face|Stone Island|Moncler|Gucci|Dior|"
          "Prada|Balenciaga|Louis Vuitton|Burberry|Ralph Lauren|Maison Margiela|Rick Owens|Carhartt|"
          "Fear of God|Essentials|Vetements|Corteiz|Trapstar|Represent|Palm Angels|Gallery Dept|Patagonia|"
          "Diesel|Kenzo|Hellstar|Sp5der|Jacquemus|Miu Miu|Loro Piana|Canada Goose|Under Armour|Saint Laurent|"
          "Vlone|Denim Tears|Broken Planet|Celine|Fendi|Arc'teryx|Amiri|Lacoste|Givenchy|Versace|Balmain|"
          "Chanel|Loewe|Hermes|Tom Ford|Eric Emanuel|CP Company|").split("|")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(262144), b""):
            h.update(block)
    return h.hexdigest()


def download():
    ROOT.mkdir(exist_ok=True)
    for name, expected in FILES.items():
        dest = ROOT / Path(name).name
        if dest.exists() and digest(dest) == expected:
            continue
        print("Загрузка", name, flush=True)
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(BASE + name, timeout=90) as stream, tmp.open("wb") as out:
            shutil.copyfileobj(stream, out)
        if digest(tmp) != expected:
            tmp.unlink()
            raise ValueError(f"Контрольная сумма не совпала: {name}")
        tmp.replace(dest)


def session(name):
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = opt.inter_op_num_threads = 1
    opt.enable_cpu_mem_arena = False
    opt.enable_mem_pattern = False
    return ort.InferenceSession(str(ROOT / (name + "_model_quantized.onnx")), opt,
                                providers=["CPUExecutionProvider"])


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-9)


def setup():
    from tokenizers import Tokenizer
    download()
    tok = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    model = session("text")
    def vector(prompts):
        rows = []
        for p in prompts:
            ids = np.asarray([tok.encode(p).ids], dtype=np.int64)
            rows.append(model.run(["text_embeds"], {"input_ids": ids})[0][0])
        return unit(unit(np.stack(rows)).mean(axis=0))
    types = [vector([f"a product photo of {x}", f"a photo of {x} laid flat"]) for x in TYPES.values()]
    brands = [vector([f"a product photo of {x} clothing", f"{x} brand logo on a product", f"{x} shoes"])
              if x else vector(["generic unbranded fashion item", "plain clothing without logos"]) for x in BRANDS]
    del model
    vision = session("vision")
    assert embedding(vision, Image.new("RGB", (224,224))).shape == (512,)
    np.savez(ROOT / "vectors.npz", types=types, brands=brands)
    print("Модель готова", flush=True)


def embedding(model, img):
    resized = ImageOps.fit(img, (224,224), method=Image.Resampling.BICUBIC)
    a = np.asarray(resized, dtype=np.float32) / 255.0
    a = (a - [0.48145466,0.4578275,0.40821073]) / [0.26862954,0.26130258,0.27577711]
    a = np.ascontiguousarray(a.transpose(2,0,1)[None], dtype=np.float32)
    return unit(model.run(["image_embeds"], {"pixel_values": a})[0][0])


def visible_text(img, mode="11"):
    if not shutil.which("tesseract"):
        return "", False
    if mode == "6":
        # Look for small lettering on the garment or tag, away from photo borders.
        w, h = img.size
        img = img.crop((w//8,h//8,w-w//8,h-h//8))
        scale = min(3.0, 1400 / max(img.size))
        img = img.resize(tuple(max(1, round(d*scale)) for d in img.size), Image.Resampling.LANCZOS)
    else:
        img.thumbnail((1100,1100))
    data = io.BytesIO()
    ImageOps.autocontrast(img.convert("L")).save(data, format="PNG")
    try:
        result = subprocess.run(["tesseract","stdin","stdout","-l","eng","--psm",mode],
                                input=data.getvalue(), capture_output=True, timeout=10,
                                env=dict(os.environ, OMP_THREAD_LIMIT="1"), check=True)
        return result.stdout.decode(errors="ignore")[:1200], True
    except (OSError, subprocess.TimeoutExpired):
        return "", False
    except subprocess.CalledProcessError:
        return "", False


def rank(labels, scores):
    best, second = np.argsort(scores)[-2:][::-1]
    return [labels[best], round(float(scores[best]), 4), round(float(scores[best] - scores[second]), 4)]


def predict(model, vectors, data, deep=False):
    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > 16000000:
            raise ValueError("image too large")
        source.draft("RGB", (1024,1024))
        img = ImageOps.exif_transpose(source).convert("RGB")
    v = embedding(model, img)
    extra, extra_ok = visible_text(img, "6") if deep else ("", False)
    text, ok = visible_text(img)
    # One vote per original photo, even when both passes found the same label.
    return dict(kind=rank(list(TYPES), vectors["types"] @ v),
                brand=rank(BRANDS, vectors["brands"] @ v), text=text + "\n" + extra,
                ocr_ok=ok or extra_ok)


def run():
    if hasattr(os, "nice"):
        os.nice(8)
    with np.load(ROOT / "vectors.npz", allow_pickle=False) as f:
        vectors = dict(f)
    model = session("vision")
    for line in sys.stdin:
        try:
            answer = predict(model, vectors, base64.b64decode(line, validate=False), "--deep" in sys.argv)
        except Exception as exc:
            answer = {"error": type(exc).__name__}
        print(json.dumps(answer), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--setup"]:
        setup()
    else:
        run()
