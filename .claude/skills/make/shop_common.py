"""쇼핑몰 자동화 공통 함수: info.md·rules.md·가게정보 읽기, 틀 채우기, 경로.

다른 도구(compose.py, build.py, check.py, finish.py, upload_page.py, fill_excel.py)가 함께 쓴다.
"""
import datetime as dt
import html
import re
import sys
from pathlib import Path

for s in (sys.stdout, sys.stderr):
    try:
        s.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[3]
SHOP_INFO = ROOT / "shop" / "가게정보.md"
LIBRARY = ROOT / "library"
CHANNELS = ROOT / "channels"
PRODUCTS = ROOT / "products"

KST = dt.timezone(dt.timedelta(hours=9))


def now(fmt="%Y-%m-%d %H:%M"):
    return dt.datetime.now(KST).strftime(fmt)


def fail(msg):
    print(f"오류: {msg}", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------- 마크다운 표

def split_row(line):
    """'| a | b\\|c |' → ['a', 'b|c']"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip().replace("\\|", "|") for c in cells]


def is_sep(line):
    return bool(re.match(r"^\s*\|?\s*:?-{3,}", line))


def read_tables(text):
    """문서의 모든 표를 [(제목, [행 dict…])]로. 제목은 표 바로 위의 가장 가까운 '## ' 제목."""
    lines = text.splitlines()
    out, heading, i = [], "", 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## "):
            heading = ln[3:].strip()
        if ln.strip().startswith("|") and i + 1 < len(lines) and is_sep(lines[i + 1]):
            head = split_row(ln)
            rows, j = [], i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = split_row(lines[j])
                cells += [""] * (len(head) - len(cells))
                rows.append(dict(zip(head, cells)))
                j += 1
            out.append((heading, rows))
            i = j
            continue
        i += 1
    return out


# ---------------------------------------------------------------- info.md

class Info:
    """상품 info.md. items(항목→값), sources(항목→출처), tables(표 이름→행), texts(글 이름→본문)."""

    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.path = self.folder / "info.md"
        if not self.path.exists():
            fail(f"{rel(self.path)} 이 없습니다")
        self.text = self.path.read_text(encoding="utf-8")
        self.title = ""
        self.header = {}
        self.items, self.sources, self.tables, self.texts = {}, {}, {}, {}
        self._parse()

    def _parse(self):
        lines = self.text.splitlines()
        for ln in lines:
            if ln.startswith("# ") and not self.title:
                self.title = ln[2:].strip()
            elif ln.startswith("|") or ln.startswith("## "):
                break
            elif ":" in ln:
                k, v = ln.split(":", 1)
                self.header[k.strip()] = v.strip()
        for heading, rows in read_tables(self.text):
            if heading.startswith("표:"):
                # '표: 사이즈 (단위: cm)' → 사이즈 (괄호는 설명)
                self.tables[re.sub(r"\s*\(.*\)\s*$", "", heading[2:].strip())] = rows
            elif rows and "항목" in rows[0] and "값" in rows[0] and not heading:
                for r in rows:
                    self.items[r["항목"]] = r["값"]
                    self.sources[r["항목"]] = r.get("출처", "")
        # ## 글: 이름  → 다음 '## ' 전까지 본문
        for m in re.finditer(r"^## 글:\s*(.+?)\s*$\n(.*?)(?=^## |\Z)", self.text, re.M | re.S):
            self.texts[m.group(1)] = m.group(2).strip("\n").rstrip()

    def set_header(self, key, value):
        pat = re.compile(rf"^{re.escape(key)}:.*$", re.M)
        if pat.search(self.text):
            self.text = pat.sub(f"{key}: {value}", self.text, count=1)
        else:
            self.text = self.text.replace("\n", f"\n{key}: {value}\n", 1)
        self.header[key] = value
        self.path.write_text(self.text, encoding="utf-8")

    @property
    def number(self):
        return self.items.get("상품번호") or self.folder.name.split("_")[0]


def log(folder, message):
    p = Path(folder) / "log.md"
    if not p.exists():
        p.write_text(f"# {Path(folder).name} 이력\n\n| 날짜 | 내용 |\n|---|---|\n", encoding="utf-8")
    with p.open("a", encoding="utf-8") as f:
        f.write(f"| {now()} | {message} |\n")


def shop_info():
    if not SHOP_INFO.exists():
        return {}
    for heading, rows in read_tables(SHOP_INFO.read_text(encoding="utf-8")):
        if rows and "항목" in rows[0]:
            return {r["항목"]: r["값"] for r in rows}
    return {}


# ---------------------------------------------------------------- 올리는 곳 rules.md

class Channel:
    """channels/<이름>/<버전>/rules.md"""

    def __init__(self, name, version=None):
        self.name = name
        base = CHANNELS / name
        if not base.is_dir():
            fail(f"channels/{name} 올리는 곳이 없습니다")
        vers = sorted((d for d in base.iterdir() if d.is_dir() and re.fullmatch(r"v\d+", d.name)),
                      key=lambda d: int(d.name[1:]))
        if not vers:
            fail(f"channels/{name} 안에 버전 폴더(v1 등)가 없습니다")
        self.dir = base / version if version else vers[-1]
        if not self.dir.is_dir():
            fail(f"{rel(self.dir)} 이 없습니다")
        self.version = self.dir.name
        self.template = self.dir / "template"
        self.checklist = base / "checklist.md"
        text = (self.dir / "rules.md").read_text(encoding="utf-8")
        self.basic, self.outputs, self.checks, self.required = {}, [], [], []
        for heading, rows in read_tables(text):
            if heading == "기본":
                self.basic = {r["항목"]: r["값"] for r in rows}
            elif heading == "결과물":
                self.outputs = rows
            elif heading == "점검":
                self.checks = rows
            elif heading == "필요한 항목":
                self.required = rows

    def num(self, key, default=0):
        v = re.sub(r"[^\d]", "", self.basic.get(key, "") or "")
        return int(v) if v else default


def channel_names():
    return sorted(d.name for d in CHANNELS.iterdir() if d.is_dir()) if CHANNELS.is_dir() else []


# ---------------------------------------------------------------- 틀 채우기

PH = re.compile(r"\{\{\s*([^{}#/][^{}]*?)\s*\}\}")
LOOP = re.compile(r"\{\{#\s*(\S+?)\s*\}\}(.*?)\{\{/\s*\1\s*\}\}", re.S)


def comma(v):
    try:
        return f"{int(float(str(v).replace(',', ''))):,}"
    except ValueError:
        return v


def context_for(info):
    """틀에 넣을 값 모음: 가게정보 < info 항목 < 자동 값."""
    ctx = dict(shop_info())
    ctx.update({k: v for k, v in info.items.items() if v != ""})
    if "할인율" not in info.items and ctx.get("정가") and ctx.get("판매가"):
        try:
            a, b = float(ctx["정가"]), float(ctx["판매가"])
            ctx["할인율"] = str(int((a - b) / a * 100))
        except ValueError:
            pass
    ctx["오늘"] = now("%Y-%m-%d")
    for k, v in info.texts.items():
        ctx[f"글.{k}"] = v
    tables = dict(info.tables)
    tables["상세사진"] = [r for r in info.tables.get("합친사진", []) if r.get("이름", "").startswith("상세")]
    if "색상" in tables:
        ctx["색상목록"] = ",".join(r.get("색상", "") for r in tables["색상"])
    if "사이즈" in tables:
        ctx["사이즈목록"] = ",".join(r.get("사이즈", "") for r in tables["사이즈"])
    return ctx, tables


def render(template, ctx, tables, mode="text", image=None):
    """{{항목}}, {{항목|콤마}}, {{항목|원}}, {{이름|그림}}, {{#표}}…{{/표}} 채우기.
    mode: html(값을 HTML로 안전하게, <br> 유지) 또는 text(<br>을 줄바꿈으로).
    값이 없는 자리표시는 그대로 남겨 점검에서 잡는다."""

    def value(key, scope):
        key, _, flt = key.partition("|")
        key, flt = key.strip(), flt.strip()
        if key in scope:
            v = scope[key]
        elif key in ctx:
            v = ctx[key]
        elif flt == "그림":
            v = key  # {{대표|그림}} 처럼 그림 이름을 바로 쓴 경우
        else:
            return None
        v = "" if v is None else str(v)
        if flt == "콤마":
            v = comma(v)
        elif flt == "원":
            v = comma(v) + "원"
        elif flt == "그림":
            return image(v) if image else v
        if mode == "html":
            v = html.escape(v, quote=True).replace("&lt;br&gt;", "<br>").replace("\n", "<br>")
        else:
            v = v.replace("<br>", "\n")
        return v

    def fill(text, scope):
        def sub(m):
            v = value(m.group(1), scope)
            return m.group(0) if v is None else v
        return PH.sub(sub, text)

    def loop(m):
        name, body = m.group(1), m.group(2)
        rows = tables.get(name)
        if rows is None:
            return m.group(0)
        parts = []
        for i, row in enumerate(rows, 1):
            scope = dict(row)
            scope["@번호"] = str(i)
            parts.append(fill(body, scope))
        return "".join(parts)

    return fill(LOOP.sub(loop, template), {})


def leftover(text):
    """채워지지 않은 자리표시 목록."""
    return sorted(set(re.findall(r"\{\{[^{}]*\}\}", text)))


# ---------------------------------------------------------------- 경로

def product_dir(arg):
    p = Path(arg)
    if not p.is_absolute():
        cand = [ROOT / p, PRODUCTS / p]
        cand += [d for d in PRODUCTS.iterdir() if d.is_dir() and d.name.startswith(str(arg))] if PRODUCTS.is_dir() else []
        p = next((c for c in cand if (c / "info.md").exists()), ROOT / p)
    if not (p / "info.md").exists():
        fail(f"상품 폴더를 찾지 못했습니다: {arg} (products/<상품번호>_<이름> 또는 상품번호)")
    return p.resolve()


def rel(p):
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def image_path(name, product):
    """그림 이름 → 실제 파일. 합친사진 이름이면 images/<이름>.jpg, 아니면 상품 폴더나 library 기준 경로."""
    product = Path(product)
    for c in (product / "images" / f"{name}.jpg", product / "images" / f"{name}.png",
              product / name, LIBRARY / name, ROOT / name):
        if c.is_file():
            return c
    return None


def md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |" for r in rows]
    return "\n".join(out)
