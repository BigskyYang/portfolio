"""포트폴리오 정적 생성기.

src/content/*.yaml 하나를 읽어 다음을 만든다.
  /index.html                     첫 화면
  /projects/<slug>/index.html     프로젝트 상세
  /portfolio.pdf                  인쇄용 템플릿을 Edge 헤드리스로 PDF 변환 (--pdf)
  ../BigskyYang/README.md         GitHub 프로필 README (--readme)

사용법 (portfolio-web 폴더에서):
  python src/build.py             웹만
  python src/build.py --all       웹 + PDF + README (+ 언론 보도 메타데이터 확인)
  python src/build.py --press     언론 보도 카드의 기사 메타데이터만 다시 확인한 뒤 웹 빌드
  python src/build.py --draft     사진 자리 표시가 보이는 비공개 미리보기 (_draft/ 에 생성, 커밋하지 않음)
"""
import base64
import re
import urllib.parse
import argparse
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape
from PIL import Image, ImageEnhance, ImageOps, ImageStat

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import charts as chartlib  # noqa: E402
import press  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE_REPO = ROOT.parent / "BigskyYang"

# 예전 한 페이지 시절 앵커를 목록 행 id로 유지한다 (#olflow 등 외부 링크 보호)
TAGS = [("data", "데이터 분석"), ("llm", "LLM 활용"), ("web", "웹·앱 개발"), ("plan", "AI·AX 기획")]
CHART_DATA = chartlib.load_charts()

LEGACY_IDS = {"olflow": "olflow", "jeongcheck": "jeongcheck", "chaeum": "chaeum", "nbti": "nbti", "oneteam": "oneteam"}


def load():
    site = yaml.safe_load((SRC / "content" / "site.yaml").read_text(encoding="utf-8"))
    site.setdefault("tools", None)
    site.setdefault("design", "a")
    site.setdefault("algo", None)
    site.setdefault("algo_detail", None)
    site.setdefault("domain", [])
    site.setdefault("press", [])
    projects = yaml.safe_load((SRC / "content" / "projects.yaml").read_text(encoding="utf-8"))
    for p in projects:
        for k, v in {"wide": False, "alias": None, "card_one": None, "links": [], "thumb": None,
                     "thumb_mode": "cover", "tagline": None, "cover": None, "thumb_bg": None, "readme_thumb_mode": None, "readme_sentence": None, "print_cover_row": False, "thumb_flow": [], "featured": None, "print_compact": False, "source": None,
                     "print_thumb": False, "thumb_alt": None, "print_shot": None, "team_stack": [],
                     "tags": [], "point": None, "kind": None}.items():
            p.setdefault(k, v)
        for s in p["sections"]:
            s.setdefault("kind", None)
            s.setdefault("note", None)
            s.setdefault("print_skip", False)
            s.setdefault("intro", None)
            s.setdefault("chart", None)
            if s["type"] in ("chart", "scrolly"):
                assert s["chart"] in CHART_DATA, f"charts.yaml에 없는 차트: {s['chart']}"
            for g in s.get("shots", []):
                g.setdefault("full", False)
                g.setdefault("tab", None)
    for p in projects:
        alts = [g["alt"] for s in p["sections"] for g in s.get("shots", []) if g["src"] == p["thumb"]]
        if not p["thumb_alt"]:
            p["thumb_alt"] = alts[0] if alts else p["name"] + " 화면"
    for a in site["activities"]:
        for k in ("link", "link2", "photo_cap", "photo_fit", "org", "body", "when"):
            a.setdefault(k, None)
        a.setdefault("print", True)
        a.setdefault("snap", False)
    site["acts_main"] = [a for a in site["activities"] if not a["snap"]]
    site["acts_snap"] = [a for a in site["activities"] if a["snap"]]
    for a in site["awards"] + site["certs"]:
        a.setdefault("link", None)
        a.setdefault("note", None)
        # 결과 대기 중인 자격: status 값(pending/passed)에 맞는 문구를 state로 (site.yaml에서 status만 바꾸면 전체 반영)
        a.setdefault("status", None)
        a["state"] = a[a["status"]] if a["status"] else None
    site["tags"] = [(i, n, sum(i in p["tags"] for p in projects)) for i, n in TAGS]
    for p in projects:
        assert set(p["tags"]) <= {i for i, _ in TAGS}, p["slug"]
    # 갤러리 배치: 넓은 PC 화면은 한 줄 전체, 혼자 남는 세로 화면은 가운데
    for p in projects:
        for sec in p["sections"]:
            if sec.get("type") != "gallery":
                continue
            for g in sec["shots"]:
                g.setdefault("full", False)
                g["solo"] = False
                try:
                    w, h = Image.open(ROOT / g["src"]).size
                except OSError:
                    continue
                g["ratio"] = w / h
                if sec.get("kind") != "phones" and w / h > 1.3:
                    g["full"] = True
            rest = [g for g in sec["shots"] if not g["full"]]
            if len(rest) == 1 and rest[0].get("ratio", 1) < 0.9:
                rest[0]["solo"] = True
    load_tech(site, projects)
    press.resolve(site)
    slugs = [p["slug"] for p in projects]
    assert len(slugs) == len(set(slugs)), "slug 중복"
    featured = sorted([p for p in projects if p.get("featured")], key=lambda p: p["featured"])
    others = [p for p in projects if not p.get("featured")]
    return site, projects, featured, others


def load_tech(site, projects):
    """tech.yaml을 읽어 기술별 쓴 프로젝트를 projects.yaml stack에서 찾아 붙인다.

    site["tech_cats"]: 분류별 {name, main: [...], more: [...]} (hide 제외)
    p["stack_items"]: 프로젝트 stack을 기술 항목(로고 포함)으로 바꾼 목록. 목록에 없는 이름은 글자 배지.
    """
    data = yaml.safe_load((SRC / "content" / "tech.yaml").read_text(encoding="utf-8"))
    by_name = {}
    for t in data["tech"]:
        t.setdefault("icon", "")
        t.setdefault("main", False)
        t.setdefault("hide", False)
        t.setdefault("note", None)
        t.setdefault("alias", [])
        t.setdefault("logo_color", None)
        t.setdefault("badge_logo", None)
        t["projects"] = []
        if t["icon"] and not (ROOT / "assets" / "icons" / f"{t['icon']}.svg").exists():
            raise FileNotFoundError(f"로고 없음: {t['icon']}")
        # README 배지 로고: shields.io 내장 아이콘(Simple Icons 이름) 또는 저장소 SVG를 흰색으로 바꾼 data URI
        if t["badge_logo"] == "local":
            svg = (ROOT / "assets" / "icons" / f"{t['icon']}.svg").read_text(encoding="utf-8")
            svg = re.sub(r'(fill|stroke)="#[0-9A-Fa-f]{3,6}"', r'="#ffffff"', svg)
            uri = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
            t["badge_logo_param"] = "&logo=" + urllib.parse.quote(uri, safe=":;,")
        elif t["icon"]:
            t["badge_logo_param"] = f"&logo={t['icon']}&logoColor={t['logo_color'] or 'white'}"
        else:
            t["badge_logo_param"] = ""
        for n in [t["name"], *t["alias"]]:
            assert n not in by_name, f"기술 이름 중복: {n}"
            by_name[n] = t
    order = sorted(projects, key=lambda p: (p.get("featured") or 99))
    unknown = set()
    for p in projects:
        p["stack_items"] = []
        for n in p["stack"]:
            t = by_name.get(n)
            if t is None:
                unknown.add(n)
                p["stack_items"].append({"name": n, "icon": "", "label": n, "main": True})
                continue
            p["stack_items"].append({"name": t["name"], "icon": t["icon"], "label": n, "main": t["main"] and not t["hide"]})
    for p in order:
        for n in p["stack"]:
            t = by_name.get(n)
            if t and p not in t["projects"]:
                t["projects"].append(p)
    if unknown:
        print("tech.yaml에 없는 기술(글자로만 표시):", ", ".join(sorted(unknown)))
    cats = []
    for c in data["categories"]:
        items = [t for t in data["tech"] if t["cat"] == c["id"] and not t["hide"]]
        cats.append({"id": c["id"], "name": c["name"], "group": c.get("group", "skill"), "items": items,
                     "main": [t for t in items if t["main"]], "more": [t for t in items if not t["main"]]})
    site["tech_cats"] = cats


def make_env(out_root, page_root):
    env = Environment(loader=FileSystemLoader(SRC / "templates"), undefined=StrictUndefined,
                      autoescape=lambda name: name is not None and name.endswith(".html.j2"),
                      trim_blocks=False, lstrip_blocks=False)

    def img(src, alt, eager=False):
        path = out_root / src
        if not path.exists():
            raise FileNotFoundError(f"이미지 없음: {src}")
        w, h = Image.open(path).size
        loading = "" if eager else ' loading="lazy" decoding="async"'
        return Markup(f'<img src="{escape(page_root + src)}" alt="{escape(alt)}" width="{w}" height="{h}"{loading}>')

    env.globals["img"] = img
    env.globals["charts"], env.globals["chart_data"] = chartlib.render_all()
    return env


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def build_web(out, draft):
    site, projects, featured, others = load()
    build_id = time.strftime("%Y%m%d%H%M")
    common = dict(site=site, projects=projects, featured=featured, others=others, draft=draft,
                  build_id=build_id, legacy_ids=LEGACY_IDS)

    env = make_env(ROOT, "")
    html = env.get_template("index.html.j2").render(
        **common, root="", path="/", title=site["title"], description=site["description"])
    write(out / "index.html", html)

    env = make_env(ROOT, "../../")
    for i, p in enumerate(projects):
        prev = projects[i - 1] if i > 0 else None
        nxt = projects[i + 1] if i + 1 < len(projects) else None
        html = env.get_template("project.html.j2").render(
            **common, root="../../", path=f"/projects/{p['slug']}/", p=p, prev=prev, next=nxt,
            title=f"{p['name']} | {site['name']} 포트폴리오", description=p["one"])
        write(out / "projects" / p["slug"] / "index.html", html)
    print(f"웹: index + 상세 {len(projects)}개 -> {out}")


def build_pdf():
    site, projects, featured, others = load()
    env = make_env(ROOT, "")

    def absu(u):
        return site["url"] + u if u.startswith("/") else u

    import pymupdf
    pdf = ROOT / "portfolio.pdf"

    def render(pages):
        html = env.get_template("print.html.j2").render(
            site=site, projects=projects, featured=featured, others=others,
            base=ROOT.as_uri() + "/", abs=absu, pages=pages)
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="pf-print-"))
        page = tmp / "print.html"
        page.write_text(html, encoding="utf-8")
        prof = tempfile.mkdtemp(prefix="edge-pdf-")
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--virtual-time-budget=10000", f"--user-data-dir={prof}",
                        f"--print-to-pdf={pdf}", page.as_uri()], check=True, capture_output=True, timeout=120)
        shutil.rmtree(tmp, ignore_errors=True)

    # 1쪽 안내의 쪽 번호: 한 번 찍어 각 페이지 머리말로 시작 쪽을 찾은 뒤 다시 찍는다
    render({})
    found = {}
    with pymupdf.open(pdf) as d:
        for i, pg in enumerate(d):
            head = pg.get_text()[:200]
            for k, p in enumerate(featured, 1):
                if f"대표 프로젝트 {k}" in head and p["slug"] not in found:
                    found[p["slug"]] = i + 1
            if "그 밖의 프로젝트" in head and "others" not in found:
                found["others"] = i + 1
    render(found)
    print("PDF 쪽:", found)
    # Edge는 원본 해상도로 이미지를 넣으므로 150dpi로 다시 압축 (텍스트 레이어는 그대로)
    doc = pymupdf.open(pdf)
    doc.rewrite_images(dpi_threshold=160, dpi_target=150, quality=80)
    doc.set_metadata({"title": f"{site['name']} 포트폴리오", "author": site["name"]})
    # PDF 책갈피: 뷰어 옆 목록에서 바로 이동
    toc = [[1, "소개와 프로젝트 목록", 1], [1, "이력·기술·활동", 2]]
    toc += [[1, f"{k}. {p['name']}", found[p["slug"]]] for k, p in enumerate(featured, 1) if p["slug"] in found]
    if "others" in found:
        toc.append([1, "그 밖의 프로젝트", found["others"]])
    doc.set_toc(toc)
    small = pdf.with_suffix(".tmp.pdf")
    doc.save(small, garbage=4, deflate=True)
    doc.close()
    small.replace(pdf)
    print(f"PDF: {pdf} ({pdf.stat().st_size // 1024} KB)")


def render_flow_thumb(p, dst):
    """설계 흐름 카드(코드·화면 비공개 프로젝트)를 웹과 같은 CSS로 그려 800x500 이미지로 저장."""
    css = (ROOT / "assets" / "css" / "site.css").as_uri()
    items = "".join(f"<li>{escape(x)}</li>" for x in p["thumb_flow"])
    pad, fs = (5, 15) if len(p["thumb_flow"]) <= 5 else (3, 14)
    html = (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            f'<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">'
            f'<link rel="stylesheet" href="{css}"><style>body{{margin:0}}.pcard .thumb.flowthumb{{width:400px;height:250px;aspect-ratio:auto;border:0;padding:20px 40px}}'
            f'.flowthumb li{{font-size:{fs}px;padding:{pad}px 0 {pad}px 34px}}.flowthumb li::before{{top:{pad}px}}.flowthumb li + li::after{{top:-{pad+2}px;height:{pad*2}px}}</style></head>'
            f'<body><div class="pcard"><div class="thumb flowthumb"><ol>{items}</ol></div></div></body></html>')
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="flow-"))
    (tmp / "f.html").write_text(html, encoding="utf-8")
    png = tmp / "f.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=400,250",
                    "--force-device-scale-factor=2", "--virtual-time-budget=6000",
                    f"--user-data-dir={tempfile.mkdtemp(prefix='edge-')}", f"--screenshot={png}",
                    (tmp / "f.html").as_uri()], check=True, capture_output=True, timeout=120)
    Image.open(png).convert("RGB").crop((0, 0, 800, 500)).save(dst, "WEBP", quality=85, method=6)


def build_readme():
    site, projects, featured, others = load()
    env = make_env(ROOT, "")
    for p in featured:
        text = p["card_one"] or p["one"]
        if p["readme_sentence"]:
            parts = [s if s.endswith(".") else s + "." for s in re.split(r"(?<=다\.)\s+", text.strip())]
            text = parts[min(p["readme_sentence"], len(parts)) - 1]
        p["readme_one"] = text
    md = env.get_template("readme.md.j2").render(site=site, projects=projects, featured=featured)
    while "\n\n\n" in md:
        md = md.replace("\n\n\n", "\n\n")
    write(PROFILE_REPO / "README.md", md)
    # 대표 프로젝트 썸네일 (프로필 저장소 assets/projects/)
    dst = PROFILE_REPO / "assets" / "projects"
    dst.mkdir(parents=True, exist_ok=True)
    for p in featured:
        src = ROOT / "assets" / "img" / "readme" / f"{p['slug']}.webp"
        src.parent.mkdir(parents=True, exist_ok=True)
        if p["thumb_mode"] == "flow":
            render_flow_thumb(p, src)
        else:
            im = Image.open(ROOT / p["thumb"]).convert("RGB")
            w, h = im.size
            th = int(w * 10 / 16)
            mode = p["readme_thumb_mode"] or p["thumb_mode"]
            if mode == "fit":  # 16:9 등 넓은 화면: 자르지 않고 위아래를 가장자리 색으로 채움
                fill = im.getpixel((2, h - 2))
                cw, ch = max(w, int(h * 16 / 10)), max(th, h)
                canvas = Image.new("RGB", (cw, ch), fill)
                canvas.paste(im, ((cw - w) // 2, (ch - h) // 2))
                im = canvas
            elif mode == "contain":
                im.thumbnail((w, th))
                canvas = Image.new("RGB", (w, th), (245, 246, 244))
                canvas.paste(im, ((w - im.width) // 2, (th - im.height) // 2))
                im = canvas
            elif h < th:  # 가로로 긴 이미지: 가운데를 16:10으로 자름
                tw = int(h * 16 / 10)
                im = im.crop(((w - tw) // 2, 0, (w - tw) // 2 + tw, h))
            else:  # 세로로 긴 화면: 위쪽 기준으로 자름
                im = im.crop((0, 0, w, th))
            im.thumbnail((800, 500))
            im.save(src, "WEBP", quality=82, method=6)
        im = Image.open(src).convert("RGB")
        # 밝은 테마: 흰 바탕과 구분되는 옅은 테두리 / 어두운 테마: 밝은 그림은 조금 낮추고 어두운 테두리
        ImageOps.expand(im, border=2, fill=(216, 222, 228)).save(dst / f"{p['slug']}.webp", "WEBP", quality=82, method=6)
        mean = ImageStat.Stat(im.convert("L")).mean[0]
        if mean > 150:  # 밝을수록 더 낮춤 (가장 밝은 그림이 약 150 수준이 되게)
            im = ImageEnhance.Brightness(im).enhance(max(0.62, 150 / mean))
        ImageOps.expand(im, border=2, fill=(48, 54, 61)).save(dst / f"{p['slug']}-dark.webp", "WEBP", quality=82, method=6)
    for theme in ("light", "dark"):
        render_banner(site, featured, theme, PROFILE_REPO / "assets" / f"banner-{theme}.png")
        if site.get("algo_detail"):
            write(PROFILE_REPO / "assets" / f"algo-{theme}.svg", algo_svg(site["algo_detail"], theme))
    print(f"README: {PROFILE_REPO / 'README.md'}")


def algo_svg(a, theme):
    """알고리즘 풀이 수 막대 (GitHub README용 정적 SVG, 실제 풀이 수만). 사이트별 한 줄."""
    ink, mu, line, bg, bar, track = (("#f0f6fc", "#9198a1", "#30363d", "#161b22", "#2dd4bf", "#21262d") if theme == "dark"
                                     else ("#15181c", "#59636e", "#d8e2df", "#f4f7f6", "#0f766e", "#e3ebe9"))
    rows = a["platforms"]
    total = sum(n for _, n, _ in rows)
    top = max(n for _, n, _ in rows)
    W, x0, lab, bw, rh = 420, 20, 104, 196, 36
    H = 52 + rh * len(rows) + 8
    parts = []
    for i, (name, n, note) in enumerate(rows):
        y = 52 + i * rh
        w = max(bw * n / top, 3)
        parts.append(f'<text x="{x0}" y="{y + 11}" font-size="13" font-weight="700" fill="{ink}">{escape(name)}</text>'
                     f'<rect x="{x0 + lab}" y="{y}" width="{bw}" height="12" rx="3" fill="{track}"/>'
                     f'<rect x="{x0 + lab}" y="{y}" width="{w:.1f}" height="12" rx="3" fill="{bar}"/>'
                     f'<text x="{W - 20}" y="{y + 11}" font-size="13" font-weight="700" fill="{ink}" text-anchor="end">{n}</text>'
                     f'<text x="{x0 + lab}" y="{y + 25}" font-size="10.5" fill="{mu}">{escape(note)}</text>')
    label = ", ".join(f"{name} {n}문제" for name, n, _ in rows)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="알고리즘 풀이 {total}문제: {escape(label)}">'
            f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{bg}" stroke="{line}"/>'
            f'<g font-family="Pretendard, -apple-system, Segoe UI, Malgun Gothic, sans-serif">'
            f'<text x="{x0}" y="30" font-size="13" fill="{mu}">알고리즘 풀이 · {escape(a["period"])}</text>'
            f'<text x="{W - 20}" y="30" font-size="20" font-weight="800" fill="{ink}" text-anchor="end">{total}문제</text>'
            + "".join(parts) + "</g></svg>" + chr(10))


def render_banner(site, featured, theme, dst):
    env = make_env(ROOT, "")
    html = env.get_template("banner.html.j2").render(site=site, featured=featured, theme=theme, base=ROOT.as_uri() + "/")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="banner-"))
    (tmp / "b.html").write_text(html, encoding="utf-8")
    png = tmp / "b.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=720,210",
                    "--force-device-scale-factor=2", "--virtual-time-budget=6000",
                    f"--user-data-dir={tempfile.mkdtemp(prefix='edge-')}", f"--screenshot={png}", (tmp / "b.html").as_uri()],
                   check=True, capture_output=True, timeout=120)
    im = Image.open(png).convert("RGB")
    im.crop((0, 0, min(im.width, 1440), min(im.height, 420))).save(dst, optimize=True)


def build_og():
    site, projects, featured, others = load()
    env = make_env(ROOT, "")
    html = env.get_template("og.html.j2").render(site=site, featured=featured, base=ROOT.as_uri() + "/")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="og-"))
    (tmp / "og.html").write_text(html, encoding="utf-8")
    png = tmp / "og.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,630",
                    "--virtual-time-budget=6000", f"--user-data-dir={tempfile.mkdtemp(prefix='edge-')}",
                    f"--screenshot={png}", (tmp / "og.html").as_uri()], check=True, capture_output=True, timeout=120)
    Image.open(png).convert("RGB").crop((0, 0, 1200, 630)).save(ROOT / "og.png", optimize=True)
    print("og.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--pdf", action="store_true")
    ap.add_argument("--readme", action="store_true")
    ap.add_argument("--og", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--press", action="store_true", help="언론 보도 카드의 기사 메타데이터를 다시 확인")
    a = ap.parse_args()
    if a.press or a.all:
        site = yaml.safe_load((SRC / "content" / "site.yaml").read_text(encoding="utf-8"))
        print("언론 보도 메타데이터 확인")
        for line in press.refresh([it["url"] for g in site.get("press", []) for it in g["items"]]):
            print(line)
    if a.draft:
        out = ROOT / "_draft"
        build_web(out, draft=True)
        # 상대 경로로 assets를 쓰도록 draft 폴더에 링크 대신 복사
        for name in ["assets", "favicon.svg", "portfolio.pdf", "og.png", "demo"]:
            s = ROOT / name
            d = out / name
            if d.exists():
                shutil.rmtree(d) if d.is_dir() else d.unlink()
            if s.is_dir():
                shutil.copytree(s, d)
            elif s.exists():
                shutil.copyfile(s, d)
        return
    build_web(ROOT, draft=False)
    if a.pdf or a.all:
        build_pdf()
    if a.readme or a.all:
        build_readme()
    if a.og or a.all:
        build_og()


if __name__ == "__main__":
    sys.exit(main())
