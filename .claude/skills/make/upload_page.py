"""1분 올리기 화면 만들기: products/<상품>/올리기.html

사용법 (보통은 finish.py가 부른다. 올린 기록을 고친 뒤에도 다시 실행):
  python .claude/skills/make/upload_page.py <상품>

final/<올리는곳>/ 마다 한 칸:
  - 올릴 파일 (눌러서 열림, 그림은 미리보기)
  - 복사 버튼 (rules.md 결과물 표에서 '복사'가 O인 글)
  - 폴더 경로 복사 (파일 고르기 창 주소 칸에 붙여 넣으면 그 폴더가 열림)
  - 업로드 화면 열기 (rules.md 기본 표의 업로드주소)
  - 올림 표시: info.md '## 표: 올린기록' (| 올리는곳 | 날짜 | 주소 |) 에 적힌 곳
"""
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shop_common import Channel, Info, context_for, now, product_dir, rel, render  # noqa: E402

IMG = {".png", ".jpg", ".jpeg", ".webp"}

CSS = """
* { box-sizing: border-box; }
body { font-family: 'Pretendard', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif; max-width: 860px; margin: 28px auto; padding: 0 16px; background: #f3f1ec; color: #1d1d1b; }
h1 { font-size: 26px; margin: 0 0 6px; }
.sub { color: #666; margin: 0 0 18px; }
.steps { background: #fff8e6; border: 1px solid #f0dca8; border-radius: 10px; padding: 12px 16px; font-size: 15px; }
section { background: #fff; border: 1px solid #e3ddd2; border-radius: 12px; padding: 18px 20px; margin: 16px 0; }
section.done { opacity: .6; }
h2 { font-size: 21px; margin: 0 0 12px; display: flex; align-items: center; gap: 10px; }
.badge { font-size: 13px; padding: 3px 10px; border-radius: 20px; background: #eee; color: #555; font-weight: 500; }
.badge.ok { background: #d9f2e0; color: #1d6b35; }
.files { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
.file { display: block; width: 130px; text-decoration: none; color: #333; font-size: 13px; text-align: center; word-break: break-all; }
.file img { width: 130px; height: 130px; object-fit: cover; object-position: top; border-radius: 8px; border: 1px solid #ddd; display: block; margin-bottom: 4px; }
.file .doc { width: 130px; height: 130px; border-radius: 8px; border: 1px solid #ddd; display: flex; align-items: center; justify-content: center; font-size: 34px; background: #fafafa; margin-bottom: 4px; }
label { font-weight: 700; font-size: 14px; display: block; margin: 10px 0 4px; }
textarea { width: 100%; font: inherit; font-size: 14px; padding: 8px; border: 1px solid #ccc; border-radius: 8px; resize: vertical; }
.row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
button, a.btn { display: inline-block; padding: 9px 14px; border-radius: 8px; border: 0; background: #e8693a; color: #fff; font: inherit; font-size: 15px; text-decoration: none; cursor: pointer; }
a.btn { background: #1d1d1b; }
button.path { background: #6b6b6b; }
.count { color: #888; font-size: 13px; margin-left: 6px; font-weight: 400; }
"""

JS = r"""
function copyText(btn, text) {
  const done = () => { const t = btn.dataset.label || btn.textContent; btn.dataset.label = t; btn.textContent = '복사됨'; setTimeout(() => btn.textContent = t, 1500); };
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done, () => fallback(text, done)); }
  else { fallback(text, done); }
}
function folderPath(rel) {
  // 이 화면을 연 위치 기준으로 폴더 경로를 만든다 (내려받은 PC마다 다름)
  let p = decodeURIComponent(new URL(rel, location.href).pathname);
  if (/^\/[A-Za-z]:\//.test(p)) p = p.slice(1).replace(/\//g, '\\');
  return p.replace(/[\\/]$/, '');
}
function fallback(text, done) {
  const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta); ta.select();
  document.execCommand('copy'); ta.remove(); done();
}
"""


def write(product):
    product = Path(product)
    info = Info(product)
    ctx, tables = context_for(info)
    uploaded = {r.get("올리는곳", ""): r for r in tables.get("올린기록", [])}
    final = product / "final"
    chans = sorted(d.name for d in final.iterdir() if d.is_dir() and any(d.iterdir())) if final.is_dir() else []
    order = [n.strip().split(" ")[0] for n in info.header.get("올리는 곳", "").split(",") if n.strip()]
    chans.sort(key=lambda n: order.index(n) if n in order else 99)

    parts = [f"<h1>{html.escape(info.title)} 1분 올리기</h1>",
             f'<p class="sub">상품 폴더 <code>{html.escape(rel(product))}</code></p>',
             '<div class="steps">순서: ① 글 <b>복사</b> → ② <b>업로드 화면 열기</b> → ③ 파일 끌어다 놓고 붙여넣기 → ④ 다 올리면 Claude에게 <b>"쿠팡에 올렸어"</b>처럼 알려 주기 (주소가 있으면 같이)</div>']
    if not chans:
        parts.append("<section><p>아직 완료된 올리는 곳이 없습니다. /make 로 만들고 OK하면 여기에 나옵니다.</p></section>")
    for n in chans:
        ch = Channel(n)
        title = ch.basic.get("이름", n)
        up = uploaded.get(n)
        badge = (f'<span class="badge ok">올림 {html.escape(up.get("날짜", ""))}</span>' if up
                 else '<span class="badge">아직 안 올림</span>')
        sec = [f'<section class="{"done" if up else ""}"><h2>{html.escape(title)} {badge}</h2>']
        files = sorted(f for f in (final / n).iterdir() if f.is_file())
        sec.append('<div class="files">')
        for f in files:
            href = html.escape(f"final/{n}/{f.name}")
            if f.suffix.lower() in IMG:
                sec.append(f'<a class="file" href="{href}" target="_blank"><img src="{href}" alt="">{html.escape(f.name)}</a>')
            else:
                icon = {".xlsx": "📊", ".txt": "📝"}.get(f.suffix, "📄")
                sec.append(f'<a class="file" href="{href}" target="_blank"><div class="doc">{icon}</div>{html.escape(f.name)}</a>')
        sec.append("</div>")
        copy_order = [render(r.get("결과 파일", ""), ctx, tables) for r in ch.outputs if r.get("복사") == "O"]
        for fname in copy_order:
            f = final / n / fname
            if f.is_file():
                text = f.read_text(encoding="utf-8").rstrip("\n")
                rows = min(20, text.count("\n") + 2)
                tid = f"t{len(parts) + len(sec)}"
                sec.append(f'<label>{html.escape(f.stem)}<span class="count">{len(text)}자</span></label>'
                           f'<textarea id="{tid}" rows="{rows}">{html.escape(text)}</textarea>'
                           f'<div class="row"><button onclick="copyText(this, document.getElementById(\'{tid}\').value)">{html.escape(f.stem)} 복사</button></div>')
        sec.append('<div class="row">')
        sec.append(f'<button class="path" onclick="copyText(this, folderPath(\'final/{html.escape(n)}/\'))">폴더 경로 복사</button>')
        url = ch.basic.get("업로드주소", "").strip()
        if url:
            sec.append(f'<a class="btn" href="{html.escape(url)}" target="_blank">업로드 화면 열기</a>')
        if up and up.get("주소"):
            sec.append(f'<a class="btn" href="{html.escape(up["주소"])}" target="_blank">올린 글 보기</a>')
        sec.append("</div></section>")
        parts += sec

    page = product / "올리기.html"
    page.write_text("<!DOCTYPE html>\n<html lang=\"ko\"><head><meta charset=\"utf-8\">"
                    f"<title>{html.escape(info.title)} 1분 올리기</title><style>{CSS}</style>"
                    f"<script>{JS}</script></head><body>\n" + "\n".join(parts) + "\n</body></html>\n",
                    encoding="utf-8")
    return page


def main():
    if len(sys.argv) != 2:
        print("사용법: python upload_page.py <상품>")
        sys.exit(2)
    print("완료:", rel(write(product_dir(sys.argv[1]))))


if __name__ == "__main__":
    main()
