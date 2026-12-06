"""언론 보도 카드용 링크 메타데이터를 빌드 때 확인해 press_meta.json에 적어 둔다.

- 기사 HTML의 og:title, og:site_name, article:published_time, og:image, 아이콘 주소만 읽는다.
- 그림 파일은 받지 않는다(공유용 그림은 주소만 기록). 카드에 썸네일을 쓸지는 site.yaml의 thumb 값으로만 정한다.
- 공유용 그림: 언론사가 링크 공유에 쓰라고 지정한 og:image. 작은 판(twitter:image)이 따로 있으면 그쪽을 쓴다.
- 네트워크가 안 되거나 시간이 넘으면 이전 기록을 그대로 두고 last_error만 남긴다(빌드는 멈추지 않음).
"""
import datetime
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

CACHE = Path(__file__).resolve().parent / "content" / "press_meta.json"
UA = "Mozilla/5.0 (compatible; portfolio-link-preview-check)"
TIMEOUT = 12


def _meta(page, key):
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        if re.search(r'(?:property|name)\s*=\s*["\']%s["\']' % re.escape(key), tag, re.I):
            m = re.search(r'content\s*=\s*"([^"]*)"', tag) or re.search(r"content\s*=\s*'([^']*)'", tag)
            if m:
                return html.unescape(m.group(1)).strip()
    return None


def _icon(page, base):
    for tag in re.findall(r"<link\b[^>]*>", page, re.I):
        if re.search(r'rel\s*=\s*["\'](?:shortcut )?icon["\']', tag, re.I):
            m = re.search(r'href\s*=\s*["\']([^"\']+)', tag)
            if m:
                href = m.group(1).split(";jsessionid")[0]
                return urllib.parse.urljoin(base, href)
    return urllib.parse.urljoin(base, "/favicon.ico")


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read(1_000_000)
        m = re.search(r"charset=([\w-]+)", r.headers.get("content-type", ""))
        if not m:
            m2 = re.search(rb'charset=["\']?([\w-]+)', raw[:4000])
            enc = m2.group(1).decode() if m2 else "utf-8"
        else:
            enc = m.group(1)
        return r.status, r.geturl(), raw.decode(enc, "replace")


def load_cache():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {}


def refresh(urls):
    """주소마다 메타데이터를 다시 읽어 캐시에 쓴다. 결과 요약 줄 목록을 돌려준다."""
    cache = load_cache()
    today = datetime.date.today().isoformat()
    lines = []
    for url in urls:
        old = cache.get(url, {})
        try:
            status, final, page = _fetch(url)
            title_tag = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
            rec = {
                "checked": today,
                "status": status,
                "final_url": final,
                "og_title": _meta(page, "og:title"),
                "title_tag": re.sub(r"\s+", " ", html.unescape(title_tag.group(1))).strip() if title_tag else None,
                "site_name": _meta(page, "og:site_name"),
                "published": _meta(page, "article:published_time"),
                "og_image": _meta(page, "og:image"),
                "share_image_small": _meta(page, "twitter:image:src") or _meta(page, "twitter:image"),
                "icon": _icon(page, final),
                "last_error": None,
            }
            cache[url] = rec
            lines.append(f"  {status} {url}")
        except Exception as e:  # 네트워크 실패: 이전 기록 유지
            old = dict(old)
            old["last_error"] = f"{today} {type(e).__name__}: {e}"[:200]
            cache[url] = old
            lines.append(f"  실패(이전 기록 사용) {url} · {type(e).__name__}")
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return lines


def _clean_title(rec):
    t = rec.get("og_title") or ""
    site = rec.get("site_name") or ""
    # og:title이 기관 이름뿐이면(기관 누리집) <title>의 첫 토막을 쓴다
    if not t or (site and t == site) or len(t) <= 6:
        t = (rec.get("title_tag") or "").split(" | ")[0]
    if site:
        t = re.sub(r"\s*[-|<]\s*%s\s*$" % re.escape(site), "", t)
    return re.sub(r"\s+", " ", t).strip() or None


def resolve(site):
    """site.yaml의 press 항목에 캐시 값을 합친다. YAML에 적은 값이 먼저다."""
    cache = load_cache()
    for g in site.get("press", []):
        g.setdefault("note", None)
        g.setdefault("activity", None)
        g.setdefault("award", None)
        for it in g["items"]:
            rec = cache.get(it["url"], {})
            for k in ("title", "date", "kind", "thumb", "thumb_note", "mark"):
                it.setdefault(k, None)
            it["title"] = it["title"] or _clean_title(rec) or it["outlet"]
            if not it["date"] and rec.get("published"):
                it["date"] = rec["published"][:10].replace("-", ".")
            it["datetime"] = (it["date"] or "").replace(".", "-") or None
            it["icon"] = rec.get("icon")
            it["host"] = urllib.parse.urlparse(it["url"]).netloc.removeprefix("www.")
            # 썸네일: thumb: share 로 적은 항목만, 언론사 서버의 공유용 그림 주소를 그대로 쓴다(복제·저장 안 함)
            it["thumb_url"] = (rec.get("share_image_small") or rec.get("og_image")) if it["thumb"] == "share" else None
            it["mark"] = it["mark"] or it["outlet"][:1]
            it["checked"] = rec.get("checked")
    # 기사 묶음을 해당 활동·수상 항목 안에 붙인다(따로 구역을 두지 않음)
    for a in site.get("activities", []):
        a["press"] = next((g for g in site.get("press", []) if g["activity"] == a["id"]), None)
    for a in site.get("awards", []):
        a["press"] = next((g for g in site.get("press", []) if g["award"] == a["what"]), None)
    return site
