"""charts.yaml을 HTML/SVG 차트로 그린다 (빌드할 때 한 번).

- 막대·점·아령 차트는 HTML(div) 막대로 그린다. 글자가 진짜 글자라 휴대폰에서도 작아지지 않는다.
- 기울기 차트만 SVG.
- JS가 없어도 값·축·출처가 모두 보인다. JS는 툴팁과 나타나는 효과만 더한다.
- 같은 마크업을 웹(site.css + charts.css)과 PDF(print 템플릿 + charts.css)가 함께 쓴다.
"""
import pathlib

import yaml
from markupsafe import Markup, escape

SRC = pathlib.Path(__file__).resolve().parent


def load_charts():
    return yaml.safe_load((SRC / "content" / "charts.yaml").read_text(encoding="utf-8"))


def fmt(v, unit):
    s = f"{v:g}" if isinstance(v, (int, float)) else str(v)
    if isinstance(v, float) and v < 1 and unit == "" and len(s) < 4:
        s = f"{v:.2f}"
    return s + (unit if unit in ("%",) else (f" {unit}" if unit else ""))


def pct(v, lo, hi):
    return max(0.0, min(100.0, (v - lo) / (hi - lo) * 100))


def _head(cid, c):
    sim = '<span class="ch-sim">모의실험</span>' if c.get("sim") else ""
    return (f'<figure class="chart ch-{c["kind"]}" id="chart-{cid}" aria-labelledby="chart-{cid}-t">'
            f'<figcaption><p class="ch-title" id="chart-{cid}-t">{sim}{escape(c["title"])}</p>'
            f'<p class="ch-sub">{escape(c["sub"])}</p></figcaption>')


def _foot(c, table):
    note = f'<p class="ch-note">{escape(c["note"])}</p>' if c.get("note") else ""
    src = f'<p class="ch-src">자료: {escape(c["source"])}</p>' if c.get("source") else ""
    return f'{note}{src}<details class="ch-table"><summary>표로 보기</summary>{table}</details></figure>'


def _axis(ticks, lo, hi, unit):
    t = "".join(f'<span style="--x:{pct(v, lo, hi):.2f}%">{escape(fmt(v, unit if v == ticks[-1] else ""))}</span>' for v in ticks)
    g = "".join(f'<i style="--x:{pct(v, lo, hi):.2f}%"></i>' for v in ticks)
    return f'<div class="ch-axis" aria-hidden="true">{t}</div>', f'<div class="ch-grid" aria-hidden="true">{g}</div>'


def _table(head, rows):
    h = "".join(f'<th scope="col">{escape(x)}</th>' for x in head)
    b = "".join("<tr>" + "".join((f'<th scope="row">{escape(x)}</th>' if i == 0 else f"<td>{escape(x)}</td>") for i, x in enumerate(r)) + "</tr>" for r in rows)
    return f'<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def bars(cid, c):
    out = [_head(cid, c)]
    trows = []
    for p in c["panels"]:
        lo, hi, unit = 0, p["max"], p["unit"]
        axis, grid = _axis(p["ticks"], lo, hi, unit)
        med = p.get("median")
        items = []
        for i, (lab, v, role) in enumerate(p["rows"]):
            tip = f'{lab} · {fmt(v, unit)}'
            mdot = ""
            if med:
                tip += f' (중앙값 {fmt(med[i], unit)})'
                mdot = f'<span class="ch-med" style="--m:{pct(med[i], lo, hi):.2f}%"></span>'
            items.append(
                f'<li class="ch-row is-{role}" tabindex="0" data-tip="{escape(tip)}" aria-label="{escape(tip)}">'
                f'<span class="ch-lab">{escape(lab)}</span>'
                f'<span class="ch-track"><span class="ch-bar" style="--v:{pct(v, lo, hi):.2f}%"></span>{mdot}'
                f'<span class="ch-val" style="--v:{pct(v, lo, hi):.2f}%">{escape(fmt(v, unit))}</span></span></li>')
            trows.append([lab, p["label"], fmt(v, unit)] + ([fmt(med[i], unit)] if med else []))
        legend = ('<p class="ch-legend"><span><i class="sw bar"></i>평균</span><span><i class="sw med"></i>중앙값</span></p>' if med else "")
        out.append(f'<div class="ch-panel"><p class="ch-plabel">{escape(p["label"])}</p>{legend}'
                   f'<div class="ch-plot">{grid}<ul class="ch-rows">{"".join(items)}</ul>{axis}</div></div>')
    head = ["항목", "지표", "값"] + (["중앙값"] if c["panels"][0].get("median") else [])
    out.append(_foot(c, _table(head, trows)))
    return Markup("".join(out))


def dots(cid, c):
    lo, hi = c["min"], c["max"]
    axis, grid = _axis(c["ticks"], lo, hi, "")
    items, trows = [], []
    for lab, v, role in c["rows"]:
        tip = f"{lab} · AUC {v:.3f}"
        items.append(f'<li class="ch-row is-{role}" tabindex="0" data-tip="{escape(tip)}" aria-label="{escape(tip)}">'
                     f'<span class="ch-lab">{escape(lab)}</span><span class="ch-track">'
                     f'<span class="ch-dot" style="--v:{pct(v, lo, hi):.2f}%"></span>'
                     f'<span class="ch-val" style="--v:{pct(v, lo, hi):.2f}%">{v:.3f}</span></span></li>')
        trows.append([lab, f"{v:.3f}"])
    body = f'<div class="ch-panel"><div class="ch-plot">{grid}<ul class="ch-rows">{"".join(items)}</ul>{axis}</div></div>'
    return Markup(_head(cid, c) + body + _foot(c, _table(["입력 변수", "AUC"], trows)))


def dumbbell(cid, c):
    lo, hi = c["min"], c["max"]
    axis, grid = _axis(c["ticks"], lo, hi, "")
    (na, ra), (nb, rb) = c["series"]
    legend = (f'<p class="ch-legend"><span><i class="sw dot is-{ra}"></i>{escape(na)}</span>'
              f'<span><i class="sw dot is-{rb}"></i>{escape(nb)}</span></p>')
    items, trows = [], []
    for lab, a, b in c["rows"]:
        pa, pb = pct(a, lo, hi), pct(b, lo, hi)
        tip = f"{lab} · {na} {a:g} · {nb} {b:g}"
        items.append(f'<li class="ch-row" tabindex="0" data-tip="{escape(tip)}" aria-label="{escape(tip)}">'
                     f'<span class="ch-lab">{escape(lab)}</span><span class="ch-track">'
                     f'<span class="ch-link" style="--a:{min(pa, pb):.2f}%;--b:{max(pa, pb):.2f}%"></span>'
                     f'<span class="ch-dot is-{ra}" style="--v:{pa:.2f}%"></span><span class="ch-dot is-{rb}" style="--v:{pb:.2f}%"></span></span>'
                     f'<span class="ch-pair"><span><i class="sw dot is-{ra}"></i>{a:g}</span><span><i class="sw dot is-{rb}"></i>{b:g}</span></span></li>')
        trows.append([lab, f"{a:g}", f"{b:g}"])
    body = (f'<div class="ch-panel">{legend}<div class="ch-plot">{grid}<ul class="ch-rows">{"".join(items)}</ul>{axis}</div></div>')
    return Markup(_head(cid, c) + body + _foot(c, _table(["지표", na, nb], trows)))


def slope(cid, c):
    W, H, top, bot = 360, 230, 26, 196
    x0, x1 = 96, 264
    hi = c["max"]

    def y(v):
        return bot - v / hi * (bot - top)

    unit = c["unit"]
    g = []
    for t in c["ticks"]:
        g.append(f'<line class="gl" x1="40" x2="{W - 8}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>'
                 f'<text class="tk" x="34" y="{y(t) + 4:.1f}" text-anchor="end">{t}{unit if t == c["ticks"][-1] else ""}</text>')
    for i, (lab, x) in enumerate(zip(c["cols"], (x0, x1))):
        g.append(f'<text class="cl" x="{x}" y="{H - 8}" text-anchor="middle">{escape(lab)}</text>')
    # 오른쪽 이름표가 겹치지 않게 최소 간격 15px
    ends = sorted(((y(s[3]), k) for k, s in enumerate(c["series"])))
    ry = {}
    last = -99
    for yy, k in ends:
        yy = max(yy, last + 15)
        ry[k] = yy
        last = yy
    trows = []
    for k, (name, role, a, b) in enumerate(c["series"]):
        tip_a = f"{name} · {c['cols'][0]} · {a:g}{unit}"
        tip_b = f"{name} · {c['cols'][1]} · {b:g}{unit}"
        g.append(f'<g class="sr is-{role}">'
                 f'<line class="seg r" x1="{x0}" y1="{y(a):.1f}" x2="{x1}" y2="{y(b):.1f}"/>'
                 f'<g class="mk l" tabindex="0" role="img" aria-label="{escape(tip_a)}" data-tip="{escape(tip_a)}"><circle cx="{x0}" cy="{y(a):.1f}" r="5.5"/><circle class="hit" cx="{x0}" cy="{y(a):.1f}" r="14"/></g>'
                 f'<text class="vl l" x="{x0 - 12}" y="{y(a) + 4:.1f}" text-anchor="end">{a:g}{unit}</text>'
                 f'<g class="mk r" tabindex="0" role="img" aria-label="{escape(tip_b)}" data-tip="{escape(tip_b)}"><circle cx="{x1}" cy="{y(b):.1f}" r="5.5"/><circle class="hit" cx="{x1}" cy="{y(b):.1f}" r="14"/></g>'
                 f'<text class="vl r" x="{x1 + 12}" y="{ry[k] + 4:.1f}">{b:g}{unit} <tspan class="nm">{escape(name)}</tspan></text>'
                 f'</g>')
        trows.append([name, f"{a:g}{unit}", f"{b:g}{unit}"])
    svg = (f'<svg class="ch-svg" viewBox="0 0 {W} {H}" role="group" aria-label="{escape(c["title"])}">'
           + "".join(g) + "</svg>")
    return Markup(_head(cid, c) + f'<div class="ch-panel">{svg}</div>' + _foot(c, _table(["모델"] + c["cols"], trows)))


KINDS = {"bars": bars, "dots": dots, "dumbbell": dumbbell, "slope": slope}


def render_all():
    data = load_charts()
    return {cid: KINDS[c["kind"]](cid, c) for cid, c in data.items()}, data
