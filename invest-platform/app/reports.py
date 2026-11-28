"""Exportable reports: Markdown (source of truth) and a self-contained accessible HTML render."""
from __future__ import annotations

import html
import re

from . import db
from .data import providers as P
from .research import evidence_brief, save_run
from .sourced import utcnow


def _fmt(v, unit=None):
    if isinstance(v, float):
        v = f"{v:,.2f}"
    elif isinstance(v, int) and abs(v) >= 10_000:
        v = f"{v:,}"
    if unit == "%":
        return f"{v}%"
    if unit and unit not in ("price",):
        return f"{v} {unit}"
    return str(v)


def _src(s: dict) -> str:
    parts = [s.get("name", "")]
    if s.get("kind") == "demo":
        parts.append("DEMO, synthetic")
    elif s.get("kind"):
        parts.append(s["kind"])
    if s.get("as_of"):
        parts.append(f"as of {s['as_of']}")
    parts.append(f"retrieved {s.get('retrieved_at', '')}")
    out = ", ".join(p for p in parts if p)
    if s.get("note"):
        out += f". {s['note']}"
    if s.get("url"):
        out += f" <{s['url']}>"
    return out


def research_markdown(r: dict) -> str:
    ev = r if r["mode"] == "evidence" else r["evidence"]
    lines = [f"# Research report: {r['ticker']}", "",
             f"Data as of {r.get('as_of')}. Generated {r.get('generated_at')}.", ""]
    if ev.get("data_kind") == "demo":
        lines += ["> **DEMO DATA.** Prices in this report are synthetic and say nothing about the real security.", ""]
    lines += [f"> {r['disclaimer']}", ""]
    if r["mode"] == "agents":
        lines += ["## AI research committee (AI-generated interpretation)", "", f"_{r['label']}_", "",
                  f"Rating: **{r.get('rating')}** (models: {r['models']['deep']} / {r['models']['quick']})", ""]
        for k, v in r["sections"].items():
            if v:
                lines += [f"### {k.replace('_', ' ').title()}", "", v.strip(), ""]
        if r.get("bull_case"):
            lines += ["### Bull researcher", "", r["bull_case"].strip(), ""]
        if r.get("bear_case"):
            lines += ["### Bear researcher", "", r["bear_case"].strip(), ""]
    lines += ["## Method", "", ev["method"], "", "## Bull case (rules-based)", ""]
    lines += [f"- {p['point']} [{', '.join(str(c) for c in p['cites'] if c)}]" for p in ev["bull"]] or ["- No bullish signals under the rules."]
    lines += ["", "## Bear case (rules-based)", ""]
    lines += [f"- {p['point']} [{', '.join(str(c) for c in p['cites'] if c)}]" for p in ev["bear"]] or ["- No bearish signals under the rules."]
    lines += ["", "## Technical readings", ""] + [f"- {x}" for x in ev["technicals"]["readings"]]
    if ev.get("gaps"):
        lines += ["", "## Data gaps", ""] + [f"- {g}" for g in ev["gaps"]]
    lines += ["", "## Verified facts and sources", "", "| # | Fact | Value | Source |", "|---|---|---|---|"]
    for f in ev["facts"]:
        lines.append(f"| {f['id']} | {f['label']} | {_fmt(f['value'], f.get('unit'))} | {_src(f['source']).replace('|', '/')} |")
    if ev.get("news") and ev["news"].get("items"):
        lines += ["", "## Recent headlines", ""]
        for n in ev["news"]["items"]:
            tone = {1: "positive words", -1: "negative words", 0: "neutral"}[n["sentiment"]]
            lines.append(f"- {n['published'][:10]}: [{n['title']}]({n['url']}) ({n.get('publisher')}; tone: {tone})")
    lines += ["", "---", "Attribution: research engine design from TradingAgents (Tauric Research, Apache-2.0), "
              "arXiv:2412.20138.", ""]
    return "\n".join(lines)


def markdown_to_html(md: str, title: str) -> str:
    """Small, safe Markdown subset -> HTML (headings, lists, tables, quotes, bold, links). Escapes everything first."""
    out, in_list, in_table = [], False, False
    for raw in md.split("\n"):
        line = html.escape(raw)
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"<em>\1</em>", line)
        line = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', line)
        line = re.sub(r"&lt;(https?://[^&\s]+)&gt;", r'<a href="\1">\1</a>', line)
        if in_list and not raw.startswith("- "):
            out.append("</ul>")
            in_list = False
        if in_table and not raw.startswith("|"):
            out.append("</tbody></table>")
            in_table = False
        if raw.startswith("### "):
            out.append(f"<h3>{line[4:]}</h3>")
        elif raw.startswith("## "):
            out.append(f"<h2>{line[3:]}</h2>")
        elif raw.startswith("# "):
            out.append(f"<h1>{line[2:]}</h1>")
        elif raw.startswith("&gt; ") or raw.startswith("> "):
            out.append(f"<blockquote><p>{line[5:] if line.startswith('&gt; ') else line[2:]}</p></blockquote>")
        elif raw.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
        elif raw.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if set("".join(cells)) <= {"-"}:
                continue
            if not in_table:
                out.append('<table><caption>Verified facts and their sources</caption><thead><tr>'
                           + "".join(f'<th scope="col">{c}</th>' for c in cells) + "</tr></thead><tbody>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
        elif raw == "---":
            out.append("<hr>")
        elif raw.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</tbody></table>")
    body = "\n".join(out)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>
body{{font-family:Verdana,Geneva,sans-serif;font-size:1.125rem;line-height:1.6;max-width:60rem;margin:0 auto;padding:1rem;background:#fff;color:#111}}
@media (prefers-color-scheme:dark){{body{{background:#000;color:#fff}}a{{color:#9cf}}th,td{{border-color:#888}}}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #555;padding:.4rem;text-align:left;vertical-align:top}}
blockquote{{border-left:.3rem solid currentColor;margin:1rem 0;padding:.2rem 1rem}}a{{color:#0645ad}}
</style></head><body><main>{body}</main></body></html>"""


def scheduled_watchlist_report(watchlist: str = "Default") -> dict:
    """Evidence brief for every ticker in a watchlist, combined into one stored report."""
    wl = db.one("SELECT * FROM watchlists WHERE name=?", (watchlist,))
    if not wl:
        raise ValueError(f"no watchlist named {watchlist}")
    import json
    tickers = json.loads(wl["tickers"])
    parts = [f"# Market intelligence: {watchlist}", "", f"Generated {utcnow()}.", ""]
    for t in tickers:
        try:
            brief = evidence_brief(t)
            save_run(brief)
            q = brief["facts"][0]
            parts += [f"## {t}", "", f"- {q['label']}: {_fmt(q['value'])} ({_src(q['source'])})",
                      f"- Bull signals: {len(brief['bull'])}; bear signals: {len(brief['bear'])}"]
            parts += [f"- Bull: {p['point']}" for p in brief["bull"][:3]]
            parts += [f"- Bear: {p['point']}" for p in brief["bear"][:3]]
            parts.append("")
        except (P.DataError, ValueError) as e:
            parts += [f"## {t}", "", f"- Could not build a brief: {e}", ""]
    try:
        m = P.macro_snapshot()
        if m["series"]:
            parts += ["## Macro", ""] + [f"- {s['label']}: {s['value']} on {s['date']} (FRED {s['series']})" for s in m["series"]] + [""]
    except P.DataError:
        pass
    parts += ["> Research aid, not investment advice.", ""]
    md = "\n".join(parts)
    rid = db.execute("INSERT INTO reports(title,kind,markdown,created_at) VALUES(?,?,?,?)",
                     (f"Market intelligence: {watchlist}", "scheduled", md, utcnow()))
    return {"id": rid, "markdown": md}
