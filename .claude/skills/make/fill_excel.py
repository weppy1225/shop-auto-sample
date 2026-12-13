"""엑셀 양식의 {{자리표시}}를 채운다 (일괄 등록 양식 등).

사용법 (보통은 build.py가 부른다):
  python .claude/skills/make/fill_excel.py <양식.xlsx> <상품> <결과.xlsx>

양식 규칙:
  - 칸에 {{항목}} → info.md 값 (숫자만이면 숫자로 넣음)
  - 한 행에 {{표.열}} 이 있으면 그 표의 행 수만큼 행을 복사해 채움 (예: {{사이즈.사이즈}}, {{사이즈.총장}})
  - 수식(=로 시작)은 건드리지 않음
  - openpyxl로 저장한다 (일괄 등록 양식은 도형이 없는 단순 표라서). 도형·그림이 있는 양식이면 알린다
"""
import copy
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shop_common import PH, Info, context_for, fail, product_dir, render  # noqa: E402

NUM = re.compile(r"^-?\d+(\.\d+)?$")


def typed(v):
    """숫자만 있는 글자는 숫자로. 0으로 시작하는 코드(0012)는 글자 그대로."""
    if not isinstance(v, str):
        return v
    s = v.replace(",", "")
    if not NUM.match(s) or (len(s) > 1 and s.startswith("0") and not s.startswith("0.")):
        return v
    f = float(s)
    return int(f) if f.is_integer() else f


REF = re.compile(r"(?<![A-Za-z0-9_.])(\$?[A-Z]{1,3}\$?)(\d+)(?::(\$?[A-Z]{1,3}\$?)(\d+))?(?![\dA-Za-z_(])")


def sub_refs(formula, fix):
    """수식의 셀 주소만 바꾼다 (따옴표 안 글자는 그대로)."""
    return re.sub(r'"[^"]*"|' + REF.pattern, lambda m: m.group(0) if m.group(0).startswith('"') else fix(m), formula)


def move_row(formula, r, rr):
    """견본 행 r의 수식을 rr행으로 복사할 때 r행을 가리키는 상대 주소를 rr로 (=C3*D3 → =C5*D5)."""
    def fix(m):
        c1, r1, c2, r2 = m.group(1), m.group(2), m.group(3), m.group(4)
        def one(c, row):
            return f"{c}{rr if int(row) == r and not c.endswith('$') else row}"
        return one(c1, r1) + (f":{one(c2, r2)}" if c2 else "")
    return sub_refs(formula, fix)


def shift_formulas(ws, r, added):
    """견본 행 r 아래에 행 added개를 넣은 뒤 수식 고치기.
    r에서 끝나는 범위(B3:B3)는 늘리고(B3:B6), r보다 아래를 가리키는 주소는 그만큼 내린다."""
    def fix(m):
        c1, r1, c2, r2 = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        if c2 is None:
            return f"{c1}{r1 + added if r1 > r else r1}"
        r2 = int(r2)
        nr1 = r1 + added if r1 > r else r1
        nr2 = r2 + added if r2 >= r else r2
        return f"{c1}{nr1}:{c2}{nr2}"
    for row in ws.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                c.value = sub_refs(c.value, fix)


def row_table(ws, r):
    """그 행에서 쓰는 표 이름 (없으면 None)."""
    names = set()
    for c in ws[r]:
        if isinstance(c.value, str):
            for m in PH.finditer(c.value):
                key = m.group(1).split("|")[0].strip()
                if "." in key and not key.startswith("글."):
                    names.add(key.split(".", 1)[0])
    if len(names) > 1:
        fail(f"{ws.title} 시트 {r}행에 표가 둘 이상 있습니다 ({', '.join(sorted(names))}). 한 행에는 한 표만 둡니다")
    return names.pop() if names else None


def fill(template, product, out):
    info = Info(product)
    ctx, tables = context_for(info)
    wb = load_workbook(template)
    warn = []
    for ws in wb.worksheets:
        if getattr(ws, "_images", None) or getattr(ws, "_charts", None):
            warn.append(f"{ws.title}: 그림이나 차트가 있어 저장할 때 사라질 수 있습니다")
        r = 1
        while r <= ws.max_row:
            tname = row_table(ws, r)
            if not tname:
                for c in ws[r]:
                    if isinstance(c.value, str) and "{{" in c.value and not c.value.startswith("="):
                        c.value = typed(render(c.value, ctx, tables))
                r += 1
                continue
            rows = tables.get(tname)
            if rows is None:
                fail(f"info.md 에 '## 표: {tname}' 이 없습니다 ({ws.title} 시트 {r}행)")
            cells = [(c.column, c.value, copy.copy(c._style)) for c in ws[r]]
            height = ws.row_dimensions[r].height
            if len(rows) > 1:
                ws.insert_rows(r + 1, len(rows) - 1)
                shift_formulas(ws, r, len(rows) - 1)
            for i, row in enumerate(rows):
                scope = {f"{tname}.{k}": v for k, v in row.items()}
                scope[f"{tname}.@번호"] = str(i + 1)
                rr = r + i
                ws.row_dimensions[rr].height = height
                for col, val, style in cells:
                    cell = ws.cell(rr, col)
                    cell._style = copy.copy(style)
                    if isinstance(val, str) and "{{" in val and not val.startswith("="):
                        cell.value = typed(render(val, {**ctx, **scope}, tables))
                    elif isinstance(val, str) and val.startswith("="):
                        cell.value = move_row(val, r, rr)
                    else:
                        cell.value = val
            r += max(1, len(rows))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return warn


def main():
    if len(sys.argv) != 4:
        fail("사용법: python fill_excel.py <양식.xlsx> <상품> <결과.xlsx>")
    for w in fill(Path(sys.argv[1]), product_dir(sys.argv[2]), Path(sys.argv[3])):
        print("주의:", w)
    print("완료:", sys.argv[3])


if __name__ == "__main__":
    main()
