"""초안(또는 완료본) 점검: 빈 칸, 필수 항목, 글자 수, 금지어, 첫 줄, 그림 크기, 사이즈표, 다른 상품 흔적.

사용법:
  python .claude/skills/make/check.py <상품> [<올리는곳> ...]          # review/ 점검
  python .claude/skills/make/check.py <상품> --final                  # final/ 점검
  (올리는 곳을 비우면 info.md '올리는 곳:' 줄의 곳 전부)

결과: 점검 표를 보여 주고, 문제가 있으면 종료 코드 1.
"""
import argparse
import html as htmllib
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shop_common import (PRODUCTS, Channel, Info, context_for, leftover, md_table,  # noqa: E402
                         product_dir, render)

OK, BAD, SKIP = "통과", "문제", "건너뜀"


def text_of(path):
    if path.suffix in (".txt", ".html", ".md"):
        return path.read_text(encoding="utf-8")
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path)
        return "\n".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row
                         if c.value is not None)
    return ""


def visible(text):
    """HTML이면 글자만."""
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S)
    return htmllib.unescape(re.sub(r"<[^>]+>", " ", t))


def check_channel(product, info, name, final=False):
    ch = Channel(name)
    ctx, tables = context_for(info)
    folder = product / ("final" if final else "review") / name
    res = []

    def add(target, what, ok, detail=""):
        res.append([name, target, what, OK if ok is True else (SKIP if ok is None else BAD), detail])

    if not folder.is_dir() or not any(folder.iterdir()):
        add("-", "결과물", False, f"{'final' if final else 'review'}/{name} 이 비어 있습니다")
        return res

    # 1. 필요한 항목
    for r in ch.required:
        item, need = r.get("항목", ""), r.get("필수", "") == "O"
        if item.startswith("표:"):
            have = bool(tables.get(item[2:]))
        elif item.startswith("그림:"):
            n = item[3:]
            have = any(x.get("이름", "").startswith(n) for x in tables.get("합친사진", []))
        elif item.startswith("글:"):
            have = bool(info.texts.get(item[2:], "").strip())
        else:
            have = bool(str(ctx.get(item, "")).strip())
        if need or not have:
            add("info.md", f"필요한 항목 {item}", True if have else (False if need else None),
                "" if have else ("비어 있음" if need else "없음 (필수 아님)"))

    # 2. 모든 결과물: 빈 자리표시, 다른 상품 흔적
    others = []
    for d in PRODUCTS.iterdir():
        if d.is_dir() and d != product and (d / "info.md").exists():
            nm = Info(d).items.get("상품명", "")
            if nm and nm != info.items.get("상품명"):
                others.append(nm)
    files = [f for f in folder.rglob("*") if f.is_file() and f.suffix in (".txt", ".html", ".xlsx")]
    for f in sorted(files):
        t = text_of(f)
        lo = leftover(t)
        add(f.name, "빈 자리표시", not lo, ", ".join(lo))
        trace = [o for o in others if o in t]
        add(f.name, "다른 상품 흔적", not trace, ", ".join(trace))

    # 3. rules.md 점검 표
    for r in ch.checks:
        target = render(r.get("대상", ""), ctx, tables)
        kind, val = r.get("점검", ""), render(r.get("값", ""), ctx, tables, "text")
        if final and target.endswith(".html"):
            continue
        if not final and target.endswith(".png"):
            continue
        paths = sorted(folder.glob(target))
        if target.endswith(".png") and not paths:
            paths = sorted(folder.glob(target[:-4] + "_*.png"))
        if not paths:
            add(target, kind, False, "파일이 없습니다")
            continue
        for p in paths:
            add(p.name, kind, *run_check(kind, val, p, tables))
    return res


def run_check(kind, val, p, tables):
    if kind == "최대글자":
        n = len(p.read_text(encoding="utf-8").rstrip("\n"))
        return n <= int(val), f"{n}자 / {val}자"
    if kind == "최대개수":
        n = len([x for x in p.read_text(encoding="utf-8").split(",") if x.strip()])
        return n <= int(val), f"{n}개 / {val}개"
    if kind == "금지어":
        t = p.read_text(encoding="utf-8")
        words = [w.strip() for w in val.split(",") if w.strip()]
        tokens = set(re.split(r"[\s,/()]+", t))
        hit = [w for w in words if (w in tokens if re.fullmatch(r"[A-Za-z0-9]+", w) else w in t)]
        return not hit, ", ".join(hit)
    if kind == "첫줄":
        first = p.read_text(encoding="utf-8").splitlines()[0].strip() if p.stat().st_size else ""
        return first == val.strip(), "" if first == val.strip() else f"첫 줄: {first[:40]}"
    if kind == "크기":
        w, h = Image.open(p).size
        return f"{w}x{h}" == val.replace("×", "x"), f"{w}x{h} / {val}"
    if kind == "너비":
        w = Image.open(p).size[0]
        return w == int(val), f"{w}px / {val}px"
    if kind == "사이즈표":
        rows = tables.get(val, [])
        t = p.read_text(encoding="utf-8")
        bad = []
        for row in rows:
            m = re.search(r'<tr data-size-row="%s">(.*?)</tr>' % re.escape(row.get("사이즈", "")), t, re.S)
            if not m:
                bad.append(f"{row.get('사이즈')} 줄 없음")
                continue
            cells = [visible(c).strip() for c in re.findall(r"<td>(.*?)</td>", m.group(1), re.S)]
            want = [row[k] for k in row]
            if cells != want:
                bad.append(f"{row.get('사이즈')}: {cells} ≠ {want}")
        extra = len(re.findall(r"data-size-row=", t)) - len(rows)
        if extra > 0:
            bad.append(f"info.md 보다 {extra}줄 많음")
        return not bad, "; ".join(bad) if bad else f"{len(rows)}줄 일치"
    if kind == "엑셀행수":
        from openpyxl import load_workbook
        sheet, tname = val.split(":")
        ws = load_workbook(p)[sheet]
        rows = tables.get(tname, [])
        if not rows:
            return False, f"info.md 에 표 {tname} 이 없습니다"
        first = next(iter(rows[0]))
        keys = {r[first] for r in rows}
        n = sum(1 for row in ws.iter_rows() if any(str(c.value) in keys for c in row if c.value is not None))
        return n == len(rows), f"{n}줄 / {len(rows)}줄"
    return None, f"모르는 점검 '{kind}'"


def check(product, names, final=False):
    info = Info(product)
    if not names:
        names = [n.strip().split(" ")[0] for n in info.header.get("올리는 곳", "").split(",") if n.strip()]
        names = [n for n in names if n and not n.startswith("(")]
    rows = []
    for n in names:
        rows += check_channel(product, info, n, final)
    return rows


def main():
    ap = argparse.ArgumentParser(description="초안 점검")
    ap.add_argument("product")
    ap.add_argument("channels", nargs="*")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--all-rows", action="store_true", help="통과한 줄도 모두 보기")
    a = ap.parse_args()
    rows = check(product_dir(a.product), a.channels, a.final)
    bad = [r for r in rows if r[3] == BAD]
    shown = rows if a.all_rows else [r for r in rows if r[3] != OK] or []
    print(f"점검 {len(rows)}개: 통과 {sum(r[3] == OK for r in rows)}, 문제 {len(bad)}, 건너뜀 {sum(r[3] == SKIP for r in rows)}")
    if shown:
        print(md_table(["올리는 곳", "대상", "점검", "결과", "내용"], shown))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
