"""상품 사진의 배경을 지우고 library/의 배경·모델·소품과 합친다.

사용법:
  python .claude/skills/make/compose.py <상품>               # info.md '## 표: 합친사진' 전부
  python .claude/skills/make/compose.py <상품> --only 대표 스레드
  python .claude/skills/make/compose.py <상품> --remover rembg  # 배경 지우기 방식 고르기

<상품>: products/2026-001_샘플_면티셔츠 또는 2026-001
결과: products/<상품>/images/<이름>.jpg, 배경 지운 사진은 images/누끼/<원본이름>.png

합친사진 표의 열:
  이름 | 원본 | 배경 | 모델 | 소품 | 소품위치 | 크기 | 상품크기 | 위치 | 배경지우기(선택)
  - 원본: photos/ 안의 상품 사진 (상품 폴더 기준 경로)
  - 배경·모델·소품: library/ 기준 경로 (예: 배경/베이지벽.jpg). 비우면 쓰지 않음
  - 소품위치: 왼쪽아래, 오른쪽아래, 상품위 (옷걸이처럼 상품 위에 걸리는 것)
  - 크기: 1080x1350 처럼 가로x세로
  - 상품크기: 그림 높이에 대한 상품 높이 비율 (0.7 = 70%)
  - 위치: 가운데, 왼쪽, 오른쪽 (모델이 있으면 기본은 오른쪽)
  - 배경지우기: auto, simple, rembg, none 중 하나. 비우면 --remover 값 (기본 auto)

배경 지우기 방식 (--remover):
  auto   : 이미 투명한 PNG면 그대로, rembg가 설치돼 있으면 rembg, 아니면 simple
  simple : 촬영 배경(흰색·회색처럼 무채색 단색이나 그라데이션)을 색으로 지움. 설치 필요 없음.
           상품이 배경과 같은 무채색(회색·흰색 옷)이면 잘 안 됨 → rembg를 쓰거나 배경 지운 PNG를 넣는다
  rembg  : AI 배경 지우기 (pip install "rembg[cpu]"). 처음 실행 때 u2net 모델(약 170MB)을 내려받는다.
           흰 뚜껑처럼 배경과 비슷한 색도 잘 지운다. 모델은 상업적 사용이 가능한 u2net 으로 고정
  none   : 배경을 지우지 않음 (이미 배경을 지운 PNG)
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shop_common import LIBRARY, Info, fail, log, md_table, product_dir, rel  # noqa: E402

try:
    import numpy as np
except ImportError:  # simple 방식에만 필요
    np = None


# ---------------------------------------------------------------- 배경 지우기

def has_alpha(img):
    return img.mode in ("RGBA", "LA") and img.getchannel("A").getextrema()[0] < 250


def remove_simple(img):
    """테두리 색으로 촬영 배경을 추정해 지운다 (무채색 그림자도 배경으로 본다)."""
    if np is None:
        fail("simple 배경 지우기에는 numpy가 필요합니다: pip install numpy")
    rgb = img.convert("RGB")
    w, h = rgb.size
    small = rgb.resize((max(1, w // 4), max(1, h // 4)), Image.BILINEAR)
    a = np.asarray(small, dtype=np.float32)
    sh, sw = a.shape[:2]
    yy, xx = np.mgrid[0:sh, 0:sw]
    x, y = xx / sw - 0.5, yy / sh - 0.5
    band = max(2, int(min(sh, sw) * 0.04))
    edge = np.zeros((sh, sw), bool)
    edge[:band, :] = edge[-band:, :] = edge[:, :band] = edge[:, -band:] = True
    feats = np.stack([np.ones_like(x), x, y, x * x, y * y, x * y], -1)
    coef, *_ = np.linalg.lstsq(feats[edge], a[edge], rcond=None)
    bg = feats @ coef
    diff = np.sqrt(((a - bg) ** 2).sum(-1))
    s_a = a.sum(-1, keepdims=True) + 1
    s_b = bg.sum(-1, keepdims=True) + 1
    chroma = np.abs(a / s_a - bg / s_b).sum(-1)
    ratio = s_a[..., 0] / s_b[..., 0]
    shadow = (chroma < 0.03) & (ratio < 1.02) & (ratio > 0.3)
    fg = (diff > 24) & ~shadow
    mask = Image.fromarray((fg * 255).astype("uint8"), "L").resize((w, h), Image.BILINEAR)
    mask = mask.point(lambda v: 255 if v > 127 else 0).filter(ImageFilter.MedianFilter(5))
    # 구멍 메우기: 테두리에서 이어진 배경만 배경으로 본다
    filled = mask.copy()
    pad = Image.new("L", (w + 2, h + 2), 0)
    pad.paste(filled, (1, 1))
    ImageDraw.floodfill(pad, (0, 0), 128)
    outside = pad.crop((1, 1, w + 1, h + 1)).point(lambda v: 0 if v == 128 else 255)
    alpha = outside.filter(ImageFilter.GaussianBlur(1.2))
    out = rgb.convert("RGBA")
    out.putalpha(alpha)
    return out


REMBG_MODEL = "u2net"  # Apache-2.0 라이선스. 기본 모델(bria-rmbg 등)은 비상업용일 수 있어 직접 지정한다
_session = None


def remove_rembg(img):
    global _session
    try:
        from rembg import new_session, remove
    except ImportError:
        fail('rembg가 설치돼 있지 않습니다: pip install "rembg[cpu]"  (또는 --remover simple)')
    if _session is None:
        _session = new_session(REMBG_MODEL)
    out = remove(img.convert("RGBA"), session=_session)
    # 테두리에 남는 옅은 배경 띠를 줄이려고 경계를 조금 안쪽으로
    a = out.getchannel("A").point(lambda v: 255 if v > 150 else (0 if v < 40 else v))  # 흰 부분이 반투명해지는 것 막기
    a = a.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1))
    out.putalpha(a)
    return out


def cutout(src, product, remover):
    img = ImageOps.exif_transpose(Image.open(src))
    if has_alpha(img) and remover in ("auto", "none"):
        method = "none"
    elif remover == "auto":
        method = "rembg" if rembg_installed() else "simple"
    else:
        method = remover
    cache = product / "images" / "누끼" / f"{src.stem}.{method}.png"
    if cache.exists() and cache.stat().st_mtime >= src.stat().st_mtime:
        return Image.open(cache).convert("RGBA")
    if method == "none":
        out = img.convert("RGBA")
    elif method == "rembg":
        out = remove_rembg(img)
    else:
        out = remove_simple(img)
    bbox = out.getchannel("A").point(lambda v: 255 if v > 20 else 0).getbbox()
    if not bbox:
        fail(f"{rel(src)}: 배경을 지웠더니 아무것도 남지 않았습니다. 상품이 배경과 색이 같을 수 있어요 (--remover rembg)")
    out = out.crop(bbox)
    cache.parent.mkdir(parents=True, exist_ok=True)
    out.save(cache)
    return out


def rembg_installed():
    try:
        import rembg  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------- 합치기

def cover(img, w, h):
    """비율을 맞춰 가운데를 잘라 꽉 채운다 (여백을 단색으로 채우지 않음)."""
    return ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.5))


def fit_height(img, height, max_width):
    r = min(height / img.height, max_width / img.width)
    return img.resize((max(1, int(img.width * r)), max(1, int(img.height * r))), Image.LANCZOS)


def drop_shadow(canvas, item, x, y, strength=0.35):
    w, h = canvas.size
    a = item.getchannel("A").point(lambda v: int(v * strength))
    layer = Image.new("L", (w, h), 0)
    layer.paste(a, (x, y + int(h * 0.015)))
    layer = layer.filter(ImageFilter.GaussianBlur(max(2, h * 0.02)))
    canvas.paste(Image.new("RGB", (w, h), (40, 40, 40)), (0, 0), layer)


def lib(path_text):
    if not path_text:
        return None
    p = LIBRARY / path_text
    if not p.is_file():
        fail(f"library/{path_text} 이 없습니다 (library/목록.md 확인)")
    return p


def parse_size(text):
    try:
        w, h = (int(v) for v in text.lower().replace("×", "x").split("x"))
        return w, h
    except Exception:
        fail(f"크기는 1080x1350 처럼 적어 주세요: '{text}'")


def compose(row, product, remover):
    name = row.get("이름", "").strip()
    if not name:
        fail("합친사진 표에 이름이 빈 줄이 있습니다")
    src = product / row.get("원본", "")
    if not src.is_file():
        fail(f"{name}: 원본 {rel(src)} 이 없습니다")
    w, h = parse_size(row.get("크기") or "1080x1350")
    scale = float(row.get("상품크기") or 0.72)
    bg_path, model_path, prop_path = lib(row.get("배경")), lib(row.get("모델")), lib(row.get("소품"))
    prop_pos = row.get("소품위치") or "왼쪽아래"
    pos = row.get("위치") or ("오른쪽" if model_path else "가운데")

    canvas = cover(Image.open(bg_path), w, h) if bg_path else Image.new("RGB", (w, h), (245, 245, 245))
    item = cutout(src, product, row.get("배경지우기") or remover)
    item = fit_height(item, int(h * scale), int(w * (0.55 if model_path else 0.9)))
    cx = {"왼쪽": 0.34, "오른쪽": 0.66}.get(pos, 0.5)
    x = int(w * cx - item.width / 2)
    y = int(h * 0.53 - item.height / 2)

    if model_path:
        m = fit_height(Image.open(model_path).convert("RGBA"), int(h * 0.86), int(w * 0.5))
        mx = int(w * (0.3 if pos != "왼쪽" else 0.7) - m.width / 2)
        my = int(h * 0.97 - m.height)
        drop_shadow(canvas, m, mx, my, 0.25)
        canvas.paste(m, (mx, my), m)

    prop = Image.open(prop_path).convert("RGBA") if prop_path else None
    if prop and prop_pos == "상품위":
        prop = fit_height(prop, int(item.height * 0.6), int(item.width * 0.62))
        px, py = x + (item.width - prop.width) // 2, y - int(prop.height * 0.55)
        canvas.paste(prop, (px, py), prop)

    drop_shadow(canvas, item, x, y)
    canvas.paste(item, (x, y), item)

    if prop and prop_pos != "상품위":
        prop = fit_height(prop, int(h * 0.32), int(w * 0.3))
        px = int(w * 0.04) if prop_pos == "왼쪽아래" else int(w * 0.96 - prop.width)
        py = int(h * 0.97 - prop.height)
        drop_shadow(canvas, prop, px, py, 0.25)
        canvas.paste(prop, (px, py), prop)

    out = product / "images" / f"{name}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=92)
    return out, (w, h)


def main():
    ap = argparse.ArgumentParser(description="상품 사진 + 배경·모델·소품 합치기")
    ap.add_argument("product")
    ap.add_argument("--only", nargs="*", help="합친사진 이름 일부만")
    ap.add_argument("--remover", choices=["auto", "simple", "rembg", "none"], default="auto",
                    help="배경 지우기 방식 (합친사진 표의 '배경지우기' 열이 있으면 그 값이 먼저)")
    a = ap.parse_args()

    product = product_dir(a.product)
    info = Info(product)
    rows = info.tables.get("합친사진")
    if not rows:
        fail("info.md 에 '## 표: 합친사진' 이 없습니다. 어떤 사진을 어떤 배경과 합칠지 먼저 적어 주세요")
    if a.only:
        rows = [r for r in rows if r.get("이름") in a.only]
        missing = set(a.only) - {r.get("이름") for r in rows}
        if missing:
            fail(f"합친사진 표에 없는 이름: {', '.join(sorted(missing))}")
    done = []
    for r in rows:
        out, (w, h) = compose(r, product, a.remover)
        done.append([r["이름"], rel(out), f"{w}x{h}", r.get("배경") or "-"])
    print(md_table(["이름", "파일", "크기", "배경"], done))
    log(product, f"compose.py: 합친 사진 {len(done)}장 ({', '.join(d[0] for d in done)})")


if __name__ == "__main__":
    main()
