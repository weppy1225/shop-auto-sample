"""올리는 곳별 초안 만들기: info.md + 틀 → products/<상품>/review/<올리는곳>/

사용법:
  python .claude/skills/make/build.py <상품> <올리는곳> [<올리는곳> ...]
  python .claude/skills/make/build.py <상품> --all        # info.md '올리는 곳:' 줄에 적힌 곳 전부

rules.md '## 결과물' 표의 종류:
  상세 : template/<틀>/ 안의 번호 조각(01-*.html …)을 _page.html 에 이어 붙여 HTML 하나로
  글   : template/<틀> 텍스트 파일을 채워 .txt
  그림 : 합친사진 <틀> (images/<틀>.jpg)을 복사. 먼저 compose.py
  엑셀 : template/<틀> 엑셀 양식을 채움 (fill_excel.py)
결과 파일 이름에도 {{상품번호}} 같은 자리표시를 쓸 수 있다.
"""
import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fill_excel  # noqa: E402
from shop_common import (Channel, Info, context_for, fail, image_path, leftover, log,  # noqa: E402
                         md_table, product_dir, rel, render)


def build_channel(product, info, name):
    ch = Channel(name)
    out = product / "review" / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    ctx, tables = context_for(info)
    ctx["@너비"] = str(ch.num("상세너비", 860))
    ctx["@올리는곳"] = ch.basic.get("이름", name)
    made, problems = [], []

    def image(name_):
        src = image_path(name_, product)
        if not src:
            problems.append(f"그림 '{name_}' 이 없습니다 (compose.py 를 먼저 실행하거나 경로 확인)")
            return f"없음/{name_}"
        dst = out / "img" / src.name
        dst.parent.mkdir(exist_ok=True)
        shutil.copy2(src, dst)
        return f"img/{src.name}"

    for row in ch.outputs:
        kind, tpl = row.get("종류", ""), row.get("틀", "")
        fname = render(row.get("결과 파일", ""), ctx, tables)
        dst = out / fname
        if kind == "상세":
            tdir = ch.template / tpl
            page = (tdir / "_page.html").read_text(encoding="utf-8")
            parts = []
            for f in sorted(p for p in tdir.glob("[0-9][0-9]-*.html")):
                body = render(f.read_text(encoding="utf-8"), ctx, tables, "html", image)
                parts.append(f'<section class="sec" data-sec="{f.stem}">\n{body}\n</section>')
            ctx_page = dict(ctx, 본문="\n".join(parts))
            text = render(page.replace("{{본문}}", "\x00본문\x00"), ctx_page, tables, "html", image)
            text = text.replace("\x00본문\x00", ctx_page["본문"])
            dst.write_text(text, encoding="utf-8")
        elif kind == "글":
            text = render((ch.template / tpl).read_text(encoding="utf-8"), ctx, tables, "text").strip() + "\n"
            dst.write_text(text, encoding="utf-8")
        elif kind == "그림":
            src = image_path(tpl, product)
            if not src:
                problems.append(f"합친사진 '{tpl}' 이 없습니다. compose.py 를 먼저 실행하세요")
                continue
            shutil.copy2(src, dst)
        elif kind == "엑셀":
            for w in fill_excel.fill(ch.template / tpl, product, dst):
                problems.append(w)
        else:
            problems.append(f"rules.md 결과물 종류 '{kind}' 를 모릅니다 (상세, 글, 그림, 엑셀)")
            continue
        if dst.suffix in (".html", ".txt") and leftover(dst.read_text(encoding="utf-8")):
            problems.append(f"{fname}: 채워지지 않은 칸 {', '.join(leftover(dst.read_text(encoding='utf-8')))}")
        made.append([name, kind, rel(dst)])
    return ch, made, problems


def main():
    ap = argparse.ArgumentParser(description="올리는 곳별 초안 만들기")
    ap.add_argument("product")
    ap.add_argument("channels", nargs="*")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()

    product = product_dir(a.product)
    info = Info(product)
    names = a.channels
    if a.all or not names:
        names = [n.strip().split(" ")[0] for n in info.header.get("올리는 곳", "").split(",") if n.strip()]
        names = [n for n in names if n and not n.startswith("(")]
    if not names:
        fail("올리는 곳을 적어 주세요. 예: build.py 2026-001 쿠팡_상세 스레드_쿠파스")

    all_made, all_problems, versions = [], [], []
    for n in names:
        ch, made, problems = build_channel(product, info, n)
        versions.append(f"{n} {ch.version}")
        all_made += made
        all_problems += [f"{n}: {p}" for p in problems]
    print(md_table(["올리는 곳", "종류", "초안"], all_made))
    if all_problems:
        print("\n문제:")
        for p in all_problems:
            print(" -", p)
    # 기존 목록은 그대로 두고, 이번에 만든 곳의 버전만 바꾸거나 더한다
    current = {}
    for part in info.header.get("올리는 곳", "").split(","):
        part = part.strip()
        if part and not part.startswith("("):
            current[part.split(" ")[0]] = part
    for v in versions:
        current[v.split(" ")[0]] = v
    info.set_header("올리는 곳", ", ".join(current.values()))
    info.set_header("상태", "확인 대기")
    log(product, f"build.py: 초안 {len(all_made)}개 ({', '.join(versions)})" + (f", 문제 {len(all_problems)}개" if all_problems else ""))
    sys.exit(1 if all_problems else 0)


if __name__ == "__main__":
    main()
