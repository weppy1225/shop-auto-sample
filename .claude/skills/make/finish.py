"""완료: 점검을 통과한 초안을 final/로. 상세 HTML은 통이미지(PNG)로 바꾸고, 1분 올리기 화면을 만든다.

사용법:
  python .claude/skills/make/finish.py <상품> [<올리는곳> ...]   # 비우면 info.md '올리는 곳:' 전부
  python .claude/skills/make/finish.py <상품> --force           # 점검 문제가 있어도 진행 (사용자가 알고 허락했을 때만)

상세 HTML → PNG:
  - rules.md '상세너비' 가로로 찍는다 (Playwright, 설치: pip install playwright → python -m playwright install chromium)
  - '상세조각높이' 보다 길면 조각(섹션) 경계에서 나눠 상세_01.png, 상세_02.png … 로 저장한다
"""
import argparse
import io
import shutil
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check as checker  # noqa: E402
import upload_page  # noqa: E402
from shop_common import Channel, Info, fail, log, md_table, product_dir, rel  # noqa: E402


def html_to_png(html_path, out_dir, stem, width, max_height):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        fail("playwright가 없습니다: pip install playwright  그리고  python -m playwright install chromium")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 1000}, device_scale_factor=1)
        page.goto(html_path.resolve().as_uri())
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        page.evaluate("Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => i.onload = i.onerror = r)))")
        broken = page.evaluate("[...document.images].filter(i => !i.naturalWidth).map(i => i.getAttribute('src'))")
        if broken:
            fail(f"{rel(html_path)}: 그림을 못 불러왔습니다 {broken}")
        el = page.locator(".page")
        top = el.bounding_box()["y"]
        secs = page.evaluate("[...document.querySelectorAll('.sec')].map(s => [s.getBoundingClientRect().top + scrollY, s.offsetHeight])")
        png = Image.open(io.BytesIO(el.screenshot()))
        browser.close()
    # 조각 경계에서 나누기
    cuts, start = [], 0
    for y, h in secs:
        y = int(y - top)
        if y + h - start > max_height and y > start:
            cuts.append((start, y))
            start = y
    cuts.append((start, png.height))
    files = []
    for i, (a, b) in enumerate(cuts, 1):
        name = f"{stem}.png" if len(cuts) == 1 else f"{stem}_{i:02d}.png"
        png.crop((0, a, png.width, b)).convert("RGB").save(out_dir / name, optimize=True)
        files.append((name, png.width, b - a))
    return files


def finish_channel(product, name):
    ch = Channel(name)
    src = product / "review" / name
    dst = product / "final" / name
    if not src.is_dir():
        fail(f"review/{name} 이 없습니다. build.py 로 초안부터 만드세요")
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    made = []
    for f in sorted(src.iterdir()):
        if f.is_dir():
            continue
        if f.suffix == ".html":
            for fn, w, h in html_to_png(f, dst, f.stem, ch.num("상세너비", 860), ch.num("상세조각높이", 3000)):
                made.append([name, fn, f"{w}x{h}"])
        else:
            shutil.copy2(f, dst / f.name)
            made.append([name, f.name, ""])
    return ch, made


def main():
    ap = argparse.ArgumentParser(description="완료: final/ 과 1분 올리기 화면")
    ap.add_argument("product")
    ap.add_argument("channels", nargs="*")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    product = product_dir(a.product)
    info = Info(product)
    names = a.channels or [n.strip().split(" ")[0] for n in info.header.get("올리는 곳", "").split(",")
                           if n.strip() and not n.strip().startswith("(")]
    if not names:
        fail("올리는 곳을 적어 주세요")

    rows = checker.check(product, names)
    bad = [r for r in rows if r[3] == checker.BAD]
    if bad and not a.force:
        print(md_table(["올리는 곳", "대상", "점검", "결과", "내용"], bad))
        fail(f"점검 문제 {len(bad)}개가 있어 완료하지 않았습니다. 고친 뒤 다시 하거나, 알고 넘어가려면 --force")

    made, versions = [], []
    for n in names:
        ch, m = finish_channel(product, n)
        made += m
        versions.append(f"{n} {ch.version}")
    final_rows = checker.check(product, names, final=True)
    fbad = [r for r in final_rows if r[3] == checker.BAD]
    page = upload_page.write(product)
    print(md_table(["올리는 곳", "완료 파일", "크기"], made))
    print(f"\n1분 올리기 화면: {rel(page)}")
    if fbad:
        print("\n완료본 점검 문제:")
        print(md_table(["올리는 곳", "대상", "점검", "결과", "내용"], fbad))
    all_names = [n.strip().split(" ")[0] for n in info.header.get("올리는 곳", "").split(",") if n.strip()]
    done_all = all((product / "final" / n).is_dir() for n in all_names)
    info.set_header("상태", "완료" if done_all else "일부 완료")
    log(product, f"finish.py: 완료 {', '.join(versions)}" + (" (점검 문제 무시 --force)" if bad else ""))
    sys.exit(1 if fbad else 0)


if __name__ == "__main__":
    main()
