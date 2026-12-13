"""SessionStart 훅: 폴더 상태를 보고 사용 순서와 다음 할 일을 안내한다."""
import json
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
inbox, channels, products, library = root / "inbox", root / "channels", root / "products", root / "library"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def subdirs(p):
    return sorted(d for d in p.iterdir() if d.is_dir()) if p.is_dir() else []


def files(p):
    return sorted(f.name for f in p.iterdir() if f.is_file() and not f.name.startswith(".")) if p.is_dir() else []


inbox_files = files(inbox)

channel_lines = []
for c in subdirs(channels):
    vers = [v.name for v in subdirs(c)]
    channel_lines.append(f"{c.name} ({', '.join(vers) or '버전 없음'})")

library_count = sum(
    1 for f in library.rglob("*") if f.is_file() and f.suffix.lower() in IMAGE_EXT
) if library.is_dir() else 0

product_lines = []
for p in subdirs(products):
    if p.name.startswith("_"):
        continue
    state = "정보 정리 중"
    info = p / "info.md"
    if info.exists():
        for ln in info.read_text(encoding="utf-8").splitlines()[:8]:
            if ln.startswith("상태:"):
                state = ln.split(":", 1)[1].strip() or state
    product_lines.append(f"{p.name} - {state}")

lines = [
    "[쇼핑몰 자동화] 사용 순서",
    "  1. inbox/ 에 파일 넣기, 또는 파일을 이 창에 끌어다 놓기 (상품 사진, 기존 상세페이지, 일괄 등록 양식)",
    "  2. 처음 쓰는 올리는 곳이면 틀로 등록  -> channels/<올리는곳>/v1/",
    "  3. 상품 정보 모으기                    -> products/<상품번호>_<이름>/info.md",
    "  4. 올리는 곳별 결과물 만들기 -> 확인 -> OK -> 올리기.html 로 직접 올리기",
    "  명령: /collect (상품 모으기), /make (결과물 만들기), /new-channel (올리는 곳 등록)",
    "  자세한 설명: README.md",
    "",
    "[지금 상태]",
    f"  inbox     : {', '.join(inbox_files) if inbox_files else '비어 있음'}",
    f"  올리는 곳 : {', '.join(channel_lines) if channel_lines else '등록된 곳 없음'}",
    f"  이미지 모음: {library_count}장",
    f"  상품      : {len(product_lines)}개"
    + (" (" + "; ".join(product_lines[:5]) + (" ..." if len(product_lines) > 5 else "") + ")" if product_lines else ""),
    "",
    "[다음 할 일]",
]
if inbox_files:
    lines.append("  inbox 에 파일이 있어요. \"inbox 파일 봐줘\" 라고 말하면 상품 자료인지, 올리는 곳 원본인지 보고 진행해요.")
elif not channel_lines:
    lines.append("  등록된 올리는 곳이 없어요. 기존 상세페이지나 일괄 등록 양식을 inbox/ 에 넣거나 이 창에 끌어다 놓아 주세요.")
elif not product_lines:
    lines.append("  상품이 없어요. 상품 사진과 정보를 inbox/ 에 넣거나 \"새 상품 등록해줘\" 라고 말해 주세요.")
else:
    waiting = [l.split(" - ")[0] for l in product_lines if "확인 대기" in l]
    if waiting:
        lines.append(f"  {waiting[0]} 초안이 확인을 기다려요. review/ 의 상세.html 을 열어 보고 고칠 곳을 말하거나 \"OK\" 라고 해 주세요.")
    else:
        lines.append("  \"2026-001 쿠팡 상세페이지 만들어줘\" 처럼 말하거나, 새 상품 사진을 inbox/ 에 넣어 주세요.")
    lines.append("  완료된 상품은 products/<상품>/올리기.html 을 더블클릭해 1분 안에 올려요.")

msg = "\n".join(lines)
context = (
    "세션 시작 안내가 사용자에게 이미 표시되었다. 아래는 같은 내용이다. "
    "사용자가 무엇을 할지 모르는 듯하면 이 순서와 다음 할 일을 기준으로 안내한다. "
    "올리는 곳 이름과 상품 이름은 inbox 파일을 읽어 본 뒤 제안하고, 파일을 보기 전에 이름부터 정하지 않는다.\n\n" + msg
)
print(json.dumps({
    "systemMessage": msg,
    "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context},
}, ensure_ascii=False))
