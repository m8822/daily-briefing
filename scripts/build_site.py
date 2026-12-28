#!/usr/bin/env python3
"""
Builds a complete, zero-dependency GitHub Pages site from generated
daily-briefing-YYYY-MM-DD-0800.html files.

Structure:
  daily-briefing-site/
  ├── index.html                        # Editorial landing page + archive hub
  ├── editions/YYYY-MM-DD/index.html    # Dedicated per-date briefing with site nav
  ├── data/manifest.json                # Structured JSON archive index
  ├── .github/workflows/deploy-pages.yml
  ├── scripts/build_site.py             # This reproducible builder
  ├── .nojekyll
  └── README.md
"""

import glob
import html
import json
import os
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path("/working_dir/c_79f878150174e27c")
SRC_DIR = ROOT / "artifacts/file_generation/ttl=63d/output"
SITE_DIR = ROOT / "artifacts/file_generation/ttl=63d/intermediate/daily-briefing-site"
ZIP_OUT = SRC_DIR / "daily-briefing-github-pages.zip"
HOME_PREVIEW_OUT = SRC_DIR / "daily-briefing-home-preview.html"


def extract_briefing_data(html_text: str) -> dict:
    m = re.search(r"const\s+BRIEFING_DATA\s*=\s*(\{.*?\});\s*\n", html_text, re.S)
    if not m:
        m = re.search(r"const\s+BRIEFING_DATA\s*=\s*(\{.*?\});", html_text, re.S)
    if not m:
        raise ValueError("Could not locate BRIEFING_DATA in HTML file")
    return json.loads(m.group(1))


def format_date_meta(date_str: str) -> dict:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return {
        "iso": date_str,
        "short": dt.strftime("%d %b %Y"),
        "day": dt.strftime("%A"),
        "dayShort": dt.strftime("%a"),
        "monthDay": dt.strftime("%b %d"),
    }


def inject_edition_nav(html_text: str, date_iso: str, prev_iso: str | None, next_iso: str | None, all_dates: list[str]) -> str:
    """Inject a sleek, self-contained site navigation bar at the top of each per-date edition."""
    meta = format_date_meta(date_iso)
    prev_html = (
        f'<a class="gh-nav-btn" href="../{prev_iso}/index.html">← {format_date_meta(prev_iso)["monthDay"]}</a>'
        if prev_iso
        else '<span class="gh-nav-btn disabled">← Oldest</span>'
    )
    next_html = (
        f'<a class="gh-nav-btn" href="../{next_iso}/index.html">{format_date_meta(next_iso)["monthDay"]} →</a>'
        if next_iso
        else '<span class="gh-nav-btn disabled">Latest →</span>'
    )
    options_html = "".join(
        f'<option value="../{d}/index.html"{" selected" if d == date_iso else ""}>{format_date_meta(d)["short"]} ({format_date_meta(d)["dayShort"]})</option>'
        for d in all_dates
    )

    nav_block = f"""
<style>
  .gh-site-bar {{
    position: sticky; top: 0; z-index: 9999;
    background: #0f172a; color: #f8fafc;
    border-bottom: 1px solid rgba(255,255,255,0.12);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13px; line-height: 1.4;
  }}
  .gh-site-bar-inner {{
    max-width: 1180px; margin: 0 auto; padding: 8px 16px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  }}
  .gh-nav-left, .gh-nav-right {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .gh-nav-home {{
    display: inline-flex; align-items: center; gap: 6px;
    color: #fff; text-decoration: none; font-weight: 700;
    padding: 4px 10px; border-radius: 6px; background: rgba(59,130,246,0.22);
    border: 1px solid rgba(96,165,250,0.4);
  }}
  .gh-nav-home:hover {{ background: rgba(59,130,246,0.38); }}
  .gh-nav-btn {{
    color: #e2e8f0; text-decoration: none; font-weight: 500;
    padding: 4px 9px; border-radius: 6px; border: 1px solid rgba(255,255,255,0.16);
    background: rgba(255,255,255,0.05);
  }}
  .gh-nav-btn:hover {{ background: rgba(255,255,255,0.14); color: #fff; }}
  .gh-nav-btn.disabled {{ opacity: 0.42; pointer-events: none; }}
  .gh-nav-select {{
    background: #1e293b; color: #f8fafc; border: 1px solid rgba(255,255,255,0.2);
    border-radius: 6px; padding: 4px 8px; font-size: 12.5px; cursor: pointer;
  }}
  .gh-nav-edition-tag {{ color: #94a3b8; font-size: 12px; }}
</style>
<nav class="gh-site-bar" aria-label="Briefing Archive Navigation">
  <div class="gh-site-bar-inner">
    <div class="gh-nav-left">
      <a class="gh-nav-home" href="../../index.html">← Daily Briefing Home</a>
      <span class="gh-nav-edition-tag">Edition: {meta["day"]}, {meta["short"]}</span>
    </div>
    <div class="gh-nav-right">
      {prev_html}
      <select class="gh-nav-select" aria-label="Jump to date" onchange="if(this.value) window.location.href=this.value;">
        {options_html}
      </select>
      {next_html}
    </div>
  </div>
</nav>
"""
    # Insert right after <body>
    return re.sub(r"(<body[^>]*>)", r"\1\n" + nav_block, html_text, count=1)


def build_home_html(manifest: list[dict]) -> str:
    manifest_json = json.dumps(manifest, ensure_ascii=False)
    latest = manifest[0]
    latest_short = latest["dateMeta"]["short"]
    edition_count = len(manifest)

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Daily Briefing · Abu Dhabi | {html.escape(latest_short)}</title>
<style>
  :root {{
    --bg: #f6f7f9;
    --surface: #ffffff;
    --surface-2: #f1f4f8;
    --border: #e2e8f0;
    --border-strong: #cbd5e1;
    --text: #0f172a;
    --text-muted: #475569;
    --text-soft: #64748b;
    --accent: #1d4ed8;
    --accent-soft: #eff6ff;
    --accent-border: #bfdbfe;
    --up: #047857;
    --up-bg: #ecfdf5;
    --down: #b91c1c;
    --down-bg: #fef2f2;
    --shadow: 0 1px 3px rgba(15,23,42,0.06), 0 1px 2px rgba(15,23,42,0.04);
    --shadow-lg: 0 10px 25px rgba(15,23,42,0.08);
    --serif: Georgia, "Iowan Old Style", "Palatino Linotype", serif;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
  [data-theme="dark"] {{
    --bg: #0b0f17;
    --surface: #121926;
    --surface-2: #1a2333;
    --border: #243045;
    --border-strong: #334155;
    --text: #f1f5f9;
    --text-muted: #cbd5e1;
    --text-soft: #94a3b8;
    --accent: #60a5fa;
    --accent-soft: rgba(59,130,246,0.14);
    --accent-border: rgba(96,165,250,0.35);
    --up: #34d399;
    --up-bg: rgba(16,185,129,0.14);
    --down: #f87171;
    --down-bg: rgba(239,68,68,0.14);
    --shadow: 0 1px 3px rgba(0,0,0,0.35);
    --shadow-lg: 0 14px 32px rgba(0,0,0,0.45);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; background: var(--bg); color: var(--text);
    font-family: var(--sans); font-size: 15px; line-height: 1.55;
    -webkit-font-smoothing: antialiased;
  }}
  a {{ color: var(--accent); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}

  /* Masthead */
  .masthead {{
    position: sticky; top: 0; z-index: 100;
    background: var(--surface); border-bottom: 1px solid var(--border);
    box-shadow: var(--shadow);
  }}
  .masthead-inner {{
    max-width: 1200px; margin: 0 auto; padding: 12px 20px;
    display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  }}
  .brand-wrap {{ display: flex; align-items: center; gap: 12px; }}
  .brand-mark {{
    width: 34px; height: 34px; border-radius: 9px;
    background: linear-gradient(135deg, #1d4ed8, #0f766e);
    color: #fff; font-weight: 800; font-size: 16px; font-family: var(--serif);
    display: flex; align-items: center; justify-content: center; letter-spacing: -0.5px;
  }}
  .brand-title {{ font-family: var(--serif); font-size: 20px; font-weight: 700; margin: 0; line-height: 1.15; }}
  .brand-sub {{ font-size: 12px; color: var(--text-soft); margin-top: 1px; }}
  .masthead-controls {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .search-input {{
    background: var(--surface-2); color: var(--text);
    border: 1px solid var(--border); border-radius: 8px;
    padding: 7px 12px; font-size: 13.5px; width: 240px; outline: none;
  }}
  .search-input:focus {{ border-color: var(--accent); }}
  .pill-btn {{
    background: var(--surface-2); color: var(--text);
    border: 1px solid var(--border); border-radius: 8px;
    padding: 7px 12px; font-size: 13px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 6px;
  }}
  .pill-btn:hover {{ border-color: var(--border-strong); }}
  .cta-btn {{
    background: var(--accent); color: #fff !important;
    border: none; border-radius: 8px; padding: 7px 14px;
    font-size: 13px; font-weight: 600; cursor: pointer; text-decoration: none !important;
    display: inline-flex; align-items: center; gap: 6px;
  }}
  .cta-btn:hover {{ opacity: 0.92; }}

  /* Container */
  .container {{ max-width: 1200px; margin: 0 auto; padding: 24px 20px 64px; }}

  /* Morning Pulse Strip */
  .pulse-strip {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 14px; padding: 14px 16px; margin-bottom: 26px; box-shadow: var(--shadow);
  }}
  .pulse-header {{
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 12px; gap: 10px; flex-wrap: wrap;
  }}
  .section-kicker {{
    font-size: 11.5px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em;
    color: var(--accent);
  }}
  .pulse-meta {{ font-size: 12px; color: var(--text-soft); }}
  .pulse-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(118px, 1fr)); gap: 8px;
  }}
  .pulse-card {{
    background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 10px; padding: 9px 10px; text-decoration: none !important;
    transition: transform 0.12s ease, border-color 0.12s ease; display: block;
  }}
  .pulse-card:hover {{ transform: translateY(-1px); border-color: var(--accent-border); }}
  .pulse-name {{ font-size: 11.5px; color: var(--text-soft); font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .pulse-price {{ font-size: 14.5px; font-weight: 700; color: var(--text); font-family: var(--mono); margin: 2px 0 4px; }}
  .pulse-pct {{
    display: inline-block; font-size: 11.5px; font-weight: 700; font-family: var(--mono);
    padding: 1px 6px; border-radius: 5px;
  }}
  .pulse-pct.up {{ color: var(--up); background: var(--up-bg); }}
  .pulse-pct.down {{ color: var(--down); background: var(--down-bg); }}

  /* Section Headers */
  .sec-head {{
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 12px; flex-wrap: wrap; margin: 30px 0 14px;
    padding-bottom: 8px; border-bottom: 2px solid var(--border);
  }}
  .sec-title {{ font-family: var(--serif); font-size: 22px; font-weight: 700; margin: 0; }}
  .sec-sub {{ font-size: 13px; color: var(--text-soft); }}

  /* Hero + Big Five Grid */
  .hero-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-left: 4px solid var(--accent); border-radius: 14px;
    padding: 22px 24px; margin-bottom: 16px; box-shadow: var(--shadow);
  }}
  .badge-row {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }}
  .badge {{
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em;
    padding: 2px 8px; border-radius: 999px; background: var(--surface-2); color: var(--text-muted);
    border: 1px solid var(--border);
  }}
  .badge.accent {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent-border); }}
  .badge.update {{ background: #fef3c7; color: #92400e; border-color: #fde68a; }}
  [data-theme="dark"] .badge.update {{ background: rgba(245,158,11,0.16); color: #fbbf24; border-color: rgba(245,158,11,0.35); }}
  .hero-headline {{ font-family: var(--serif); font-size: 24px; font-weight: 700; line-height: 1.28; margin: 0 0 10px; }}
  .hero-headline a {{ color: var(--text); }}
  .hero-headline a:hover {{ color: var(--accent); }}
  .hero-summary {{ color: var(--text-muted); font-size: 15px; margin: 0 0 12px; }}
  .why-box {{
    background: var(--accent-soft); border: 1px solid var(--accent-border);
    border-radius: 10px; padding: 10px 14px; font-size: 13.5px; color: var(--text);
  }}
  .why-box strong {{ color: var(--accent); }}

  .big5-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px;
  }}
  .story-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 12px; padding: 16px 18px; box-shadow: var(--shadow);
    display: flex; flex-direction: column; justify-content: space-between; gap: 10px;
  }}
  .story-headline {{ font-family: var(--serif); font-size: 17px; font-weight: 700; line-height: 1.32; margin: 0 0 6px; }}
  .story-headline a {{ color: var(--text); }}
  .story-headline a:hover {{ color: var(--accent); }}
  .story-body {{ font-size: 13.5px; color: var(--text-muted); margin: 0; }}
  .story-foot {{ font-size: 12px; color: var(--text-soft); display: flex; justify-content: space-between; gap: 8px; padding-top: 8px; border-top: 1px solid var(--border); }}

  /* Relevant News Filter Hub */
  .filter-bar {{
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    flex-wrap: wrap; margin-bottom: 14px;
  }}
  .filter-pills {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .filter-pill {{
    background: var(--surface); color: var(--text-muted);
    border: 1px solid var(--border); border-radius: 999px;
    padding: 5px 12px; font-size: 12.5px; font-weight: 600; cursor: pointer;
  }}
  .filter-pill.active {{ background: var(--accent); color: #fff; border-color: var(--accent); }}
  .scope-toggle {{
    display: inline-flex; background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 8px; padding: 2px;
  }}
  .scope-btn {{
    border: none; background: transparent; color: var(--text-muted);
    padding: 5px 10px; font-size: 12px; font-weight: 600; border-radius: 6px; cursor: pointer;
  }}
  .scope-btn.active {{ background: var(--surface); color: var(--text); box-shadow: var(--shadow); }}

  .radar-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px;
  }}
  .radar-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 11px; padding: 14px 16px; box-shadow: var(--shadow);
  }}
  .radar-title {{ font-size: 14.5px; font-weight: 700; margin: 6px 0 5px; line-height: 1.35; }}
  .radar-title a {{ color: var(--text); }}
  .radar-title a:hover {{ color: var(--accent); }}
  .radar-desc {{ font-size: 13px; color: var(--text-muted); margin: 0; }}

  /* Catalyst Strip */
  .catalyst-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px;
  }}
  .catalyst-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3px solid var(--accent); border-radius: 11px; padding: 14px 16px; box-shadow: var(--shadow);
  }}
  .cat-date {{ font-size: 11.5px; font-weight: 700; color: var(--accent); font-family: var(--mono); margin-bottom: 4px; }}
  .cat-title {{ font-size: 14.5px; font-weight: 700; margin: 0 0 6px; }}
  .cat-why {{ font-size: 13px; color: var(--text-muted); margin: 0; }}


  /* Entertainment & Gaming Radar */
  .ent-group {{ margin-bottom: 18px; }}
  .ent-group:last-child {{ margin-bottom: 0; }}
  .ent-group-head {{
    display: flex; align-items: center; justify-content: space-between;
    margin: 0 0 10px; padding-bottom: 6px; border-bottom: 1px dashed var(--border);
  }}
  .ent-group-title {{
    margin: 0; font-size: 14px; font-weight: 800; letter-spacing: 0.03em;
    text-transform: uppercase; color: var(--text); display: flex; align-items: center; gap: 7px;
  }}
  .ent-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 12px;
  }}
  .ent-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 11px; padding: 14px 16px; box-shadow: var(--shadow);
    display: flex; flex-direction: column; justify-content: space-between; gap: 10px;
    transition: border-color 0.14s ease, transform 0.14s ease;
  }}
  .ent-card:hover {{ border-color: var(--accent-border); transform: translateY(-1px); }}
  .ent-top {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }}
  .ent-badge {{
    display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 999px;
    font-size: 10.5px; font-weight: 800; letter-spacing: 0.05em; text-transform: uppercase;
  }}
  .ent-badge-new {{ background: rgba(16, 185, 129, 0.14); color: #047857; }}
  .ent-badge-week {{ background: rgba(14, 165, 233, 0.14); color: #0369a1; }}
  .ent-badge-trending {{ background: rgba(245, 158, 11, 0.16); color: #b45309; }}
  .ent-badge-lookout {{ background: rgba(139, 92, 246, 0.14); color: #6d28d9; }}
  [data-theme="dark"] .ent-badge-new {{ background: rgba(16, 185, 129, 0.22); color: #6ee7b7; }}
  [data-theme="dark"] .ent-badge-week {{ background: rgba(56, 189, 248, 0.22); color: #7dd3fc; }}
  [data-theme="dark"] .ent-badge-trending {{ background: rgba(251, 191, 36, 0.22); color: #fcd34d; }}
  [data-theme="dark"] .ent-badge-lookout {{ background: rgba(167, 139, 250, 0.22); color: #c4b5fd; }}
  .ent-genre {{
    font-size: 10.5px; font-weight: 700; padding: 2px 7px; border-radius: 6px;
    background: var(--accent-soft); color: var(--accent); border: 1px solid var(--accent-border);
  }}
  .ent-when {{ font-size: 11.5px; font-weight: 600; color: var(--text-soft); font-family: var(--mono); }}
  .ent-title {{ font-size: 15px; font-weight: 700; margin: 7px 0 4px; line-height: 1.32; }}
  .ent-title a {{ color: var(--text); }}
  .ent-title a:hover {{ color: var(--accent); }}
  .ent-hook {{ font-size: 13px; color: var(--text-muted); margin: 0; }}
  .ent-foot {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    font-size: 11.5px; color: var(--text-soft); padding-top: 8px; border-top: 1px solid var(--border);
  }}
  .ent-plat {{ font-weight: 600; color: var(--text); }}

  /* Archive Grid */
  .archive-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 14px;
  }}
  .edition-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 13px; padding: 16px 18px; box-shadow: var(--shadow);
    display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
  }}
  .edition-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .edition-date {{ font-family: var(--serif); font-size: 18px; font-weight: 700; }}
  .edition-lead {{ font-size: 14px; font-weight: 600; color: var(--text); margin: 4px 0 0; line-height: 1.38; }}
  .edition-mini-pulse {{
    display: flex; gap: 8px; flex-wrap: wrap; font-size: 11.5px; font-family: var(--mono);
    color: var(--text-soft); background: var(--surface-2); padding: 7px 10px; border-radius: 8px;
  }}
  .edition-actions {{ display: flex; gap: 8px; align-items: center; }}

  /* Quick Preview Modal */
  .modal-backdrop {{
    position: fixed; inset: 0; background: rgba(15,23,42,0.62);
    z-index: 1000; display: none; align-items: center; justify-content: center; padding: 20px;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 16px; max-width: 780px; width: 100%; max-height: 86vh;
    overflow-y: auto; padding: 22px 24px; box-shadow: var(--shadow-lg);
  }}
  .modal-head {{
    display: flex; justify-content: space-between; align-items: center; gap: 12px;
    padding-bottom: 12px; border-bottom: 1px solid var(--border); margin-bottom: 14px;
  }}
  .modal-list {{ display: flex; flex-direction: column; gap: 10px; }}
  .modal-item {{
    padding: 10px 12px; border-radius: 10px; background: var(--surface-2); border: 1px solid var(--border);
  }}
  .empty-state {{
    text-align: center; padding: 30px; color: var(--text-soft);
    background: var(--surface); border: 1px dashed var(--border-strong); border-radius: 12px;
  }}
  footer {{
    margin-top: 48px; padding-top: 18px; border-top: 1px solid var(--border);
    font-size: 12.5px; color: var(--text-soft); display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px;
  }}
</style>
</head>
<body>

<header class="masthead">
  <div class="masthead-inner">
    <div class="brand-wrap">
      <div class="brand-mark">DB</div>
      <div>
        <h1 class="brand-title">Daily Briefing · Abu Dhabi</h1>
        <div class="brand-sub">Latest: {html.escape(latest_short)} · 08:00 UAE · {edition_count} Archived Editions</div>
      </div>
    </div>
    <div class="masthead-controls">
      <input id="searchBox" class="search-input" type="search" placeholder="Search stories, tickers, topics..." aria-label="Search briefings" />
      <button id="themeToggle" class="pill-btn" type="button">🌙 Dark</button>
      <a class="cta-btn" href="editions/{latest['dateIso']}/index.html">Read Latest Edition →</a>
    </div>
  </div>
</header>

<main class="container">
  <section class="pulse-strip" aria-label="Morning Pulse">
    <div class="pulse-header">
      <span class="section-kicker">Morning Pulse · {html.escape(latest_short)}</span>
      <span class="pulse-meta">9 Live Market Markers · Click any card for primary source</span>
    </div>
    <div id="pulseGrid" class="pulse-grid"></div>
  </section>

  <section aria-label="Today's Big Five">
    <div class="sec-head">
      <h2 class="sec-title">Today's Big Five</h2>
      <span class="sec-sub">{html.escape(latest['dateMeta']['day'])}, {html.escape(latest_short)} · Global, UAE/MENA &amp; AI/Tech</span>
    </div>
    <div id="heroSlot"></div>
    <div id="bigFiveGrid" class="big5-grid"></div>
  </section>

  <section aria-label="Relevant News Hub">
    <div class="sec-head">
      <h2 class="sec-title">Relevant News Hub</h2>
      <span class="sec-sub">Filter high-signal stories by beat across today or the past week</span>
    </div>
    <div class="filter-bar">
      <div id="topicPills" class="filter-pills"></div>
      <div class="scope-toggle" role="group" aria-label="Date scope">
        <button class="scope-btn active" data-scope="latest" type="button">Latest ({html.escape(latest['dateMeta']['monthDay'])})</button>
        <button class="scope-btn" data-scope="all" type="button">All {edition_count} Editions</button>
      </div>
    </div>
    <div id="radarGrid" class="radar-grid"></div>
  </section>

  <section aria-label="Catalyst Watch">
    <div class="sec-head">
      <h2 class="sec-title">Catalyst Watch</h2>
      <span class="sec-sub">Next 7 Days · UAE Time (UTC+4)</span>
    </div>
    <div id="catalystGrid" class="catalyst-grid"></div>
  </section>

  <section id="entSection" aria-label="Entertainment & Gaming Radar">
    <div class="sec-head">
      <h2 class="sec-title">Entertainment &amp; Gaming Radar</h2>
      <span class="sec-sub">UAE Cinemas · Streaming · TV Shows · PC &amp; PS5 (New · This Week · Trending · Lookout)</span>
    </div>
    <div class="filter-bar">
      <div id="entCatPills" class="filter-pills"></div>
      <div id="entStatusPills" class="scope-toggle" role="group" aria-label="Release status"></div>
    </div>
    <div id="entGrid"></div>
  </section>

  <section aria-label="Daily Editions Archive">
    <div class="sec-head">
      <h2 class="sec-title">Per-Date Editions Archive</h2>
      <span class="sec-sub">Dedicated full-format interactive page for every morning briefing</span>
    </div>
    <div id="archiveGrid" class="archive-grid"></div>
  </section>

  <footer>
    <span>Daily Interest Briefing · Structured for GitHub Pages (Static HTML · Zero External Dependencies)</span>
    <span>Archive: {html.escape(manifest[-1]['dateMeta']['short'])} – {html.escape(latest_short)}</span>
  </footer>
</main>

<div id="previewModal" class="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
  <div class="modal">
    <div class="modal-head">
      <div>
        <div class="section-kicker" id="modalKicker">Edition Preview</div>
        <h3 id="modalTitle" style="margin:2px 0 0; font-family: var(--serif); font-size: 20px;"></h3>
      </div>
      <div style="display:flex; gap:8px; align-items:center;">
        <a id="modalFullLink" class="cta-btn" href="#">Open Full Page →</a>
        <button id="modalClose" class="pill-btn" type="button">✕</button>
      </div>
    </div>
    <div id="modalBody" class="modal-list"></div>
  </div>
</div>

<script>
const SITE_MANIFEST = {manifest_json};

const state = {{
  topic: "All",
  scope: "latest",
  query: "",
  entCat: "All",
  entStatus: "All"
}};

const TOPICS = [
  "All",
  "UAE & MENA",
  "Global Macro",
  "AI & Tech",
  "EVs & Mobility",
  "Investing",
  "AI Productivity",
  "Leadership",
  "Gaming"
];

function esc(str) {{
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}}

function normalizeTopic(raw) {{
  const s = String(raw || "").replace(/[\\[\\]]/g, "").trim();
  return s || "General";
}}

function renderPulse() {{
  const latest = SITE_MANIFEST[0];
  const grid = document.getElementById("pulseGrid");
  grid.innerHTML = latest.morningPulse.map(m => {{
    const pctNum = parseFloat(String(m.pct).replace(/[^0-9.-]/g, ""));
    const cls = (!isNaN(pctNum) && pctNum >= 0) ? "up" : "down";
    const arrow = cls === "up" ? "▲" : "▼";
    return `<a class="pulse-card" href="${{esc(m.url)}}" target="_blank" rel="noopener">
      <div class="pulse-name">${{esc(m.name)}}</div>
      <div class="pulse-price">${{esc(m.price)}}</div>
      <span class="pulse-pct ${{cls}}">${{arrow}} ${{esc(m.pct)}}</span>
    </a>`;
  }}).join("");
}}

function renderBigFive() {{
  const latest = SITE_MANIFEST[0];
  const items = latest.bigFive || [];
  if (!items.length) return;
  const lead = items[0];
  const rest = items.slice(1);

  document.getElementById("heroSlot").innerHTML = `
    <article class="hero-card">
      <div class="badge-row">
        <span class="badge accent">Lead Story · ${{esc(lead.id)}}</span>
        <span class="badge ${{lead.status === 'UPDATE' ? 'update' : ''}}">${{esc(lead.status || 'NEW')}}</span>
        <span class="badge">${{esc(lead.sourceType || 'Global Wire')}}</span>
        <span class="badge">${{esc(lead.publisher)}} · ${{esc(lead.date)}}</span>
      </div>
      <h3 class="hero-headline"><a href="${{esc(lead.url)}}" target="_blank" rel="noopener">${{esc(lead.headline)}}</a></h3>
      <p class="hero-summary">${{esc(lead.perplexitySummary || (lead.facts || []).join(' '))}}</p>
      <div class="why-box"><strong>Why it matters:</strong> ${{esc(lead.whyItMatters)}}</div>
    </article>
  `;

  document.getElementById("bigFiveGrid").innerHTML = rest.map(item => `
    <article class="story-card">
      <div>
        <div class="badge-row">
          <span class="badge accent">${{esc(item.id)}}</span>
          <span class="badge ${{item.status === 'UPDATE' ? 'update' : ''}}">${{esc(item.status || 'NEW')}}</span>
          <span class="badge">${{esc(item.sourceType || '')}}</span>
        </div>
        <h3 class="story-headline"><a href="${{esc(item.url)}}" target="_blank" rel="noopener">${{esc(item.headline)}}</a></h3>
        <p class="story-body">${{esc(item.perplexitySummary || (item.facts || []).join(' '))}}</p>
      </div>
      <div class="story-foot">
        <span>${{esc(item.publisher)}}</span>
        <span>${{esc(item.date)}}</span>
      </div>
    </article>
  `).join("");
}}

function collectRelevantStories() {{
  const editions = state.scope === "latest" ? [SITE_MANIFEST[0]] : SITE_MANIFEST;
  const out = [];
  for (const ed of editions) {{
    for (const u of (ed.uaeMena || [])) {{
      out.push({{
        topic: "UAE & MENA",
        dateIso: ed.dateIso,
        dateShort: ed.dateMeta.monthDay,
        headline: u.headline,
        url: u.url,
        publisher: u.publisher,
        summary: [u.fact, u.takeaway].filter(Boolean).join(" ")
      }});
    }}
    for (const g of (ed.globalMacro || [])) {{
      out.push({{
        topic: "Global Macro",
        dateIso: ed.dateIso,
        dateShort: ed.dateMeta.monthDay,
        headline: g.headline,
        url: g.url,
        publisher: g.publisher,
        summary: g.summary || [g.fact, g.takeaway].filter(Boolean).join(" ")
      }});
    }}
    for (const r of (ed.interestRadar || [])) {{
      out.push({{
        topic: normalizeTopic(r.topic),
        dateIso: ed.dateIso,
        dateShort: ed.dateMeta.monthDay,
        headline: r.headline,
        url: r.url,
        publisher: r.publisher,
        summary: r.summary || ""
      }});
    }}
  }}
  return out;
}}

function renderTopicPills() {{
  const container = document.getElementById("topicPills");
  container.innerHTML = TOPICS.map(t =>
    `<button class="filter-pill ${{state.topic === t ? 'active' : ''}}" data-topic="${{esc(t)}}" type="button">${{esc(t)}}</button>`
  ).join("");
  container.querySelectorAll(".filter-pill").forEach(btn => {{
    btn.addEventListener("click", () => {{
      state.topic = btn.dataset.topic;
      renderTopicPills();
      renderRadar();
    }});
  }});
}}

function renderRadar() {{
  const q = state.query.trim().toLowerCase();
  let items = collectRelevantStories();
  if (state.topic !== "All") {{
    items = items.filter(i => i.topic.toLowerCase() === state.topic.toLowerCase());
  }}
  if (q) {{
    items = items.filter(i =>
      (i.headline + " " + i.summary + " " + i.publisher + " " + i.topic).toLowerCase().includes(q)
    );
  }}
  const grid = document.getElementById("radarGrid");
  if (!items.length) {{
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">No matching stories for this filter. Try switching to <strong>All Editions</strong> or clearing search.</div>`;
    return;
  }}
  const cap = state.scope === "latest" ? 24 : 36;
  grid.innerHTML = items.slice(0, cap).map(i => `
    <article class="radar-card">
      <div class="badge-row" style="margin-bottom:4px;">
        <span class="badge accent">${{esc(i.topic)}}</span>
        <span class="badge">${{esc(i.dateShort)}}</span>
        <span class="badge">${{esc(i.publisher)}}</span>
      </div>
      <div class="radar-title"><a href="${{esc(i.url)}}" target="_blank" rel="noopener">${{esc(i.headline)}}</a></div>
      <p class="radar-desc">${{esc(i.summary)}}</p>
    </article>
  `).join("");
}}


const ENT_CATS = ["All", "Movies (Cinemas)", "Streaming", "TV Shows", "PC Games", "Console & Digital"];
const ENT_ICONS = {{
  "Movies (Cinemas)": "🎬",
  "Streaming": "📡",
  "TV Shows": "📺",
  "PC Games": "🖥️",
  "Console & Digital": "🎮"
}};
const ENT_STATUSES = ["All", "NEW", "THIS WEEK", "TRENDING", "LOOKOUT"];

function entBadgeClass(s) {{
  const u = String(s || "").toUpperCase();
  if (u === "NEW") return "ent-badge-new";
  if (u === "THIS WEEK") return "ent-badge-week";
  if (u === "TRENDING") return "ent-badge-trending";
  return "ent-badge-lookout";
}}

function renderEntCard(item) {{
  const genreBadge = item.genre ? `<span class="ent-genre">${{esc(item.genre)}}</span>` : "";
  return `<article class="ent-card">
    <div>
      <div class="ent-top">
        <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
          <span class="ent-badge ${{entBadgeClass(item.status)}}">${{esc(item.status || 'NEW')}}</span>
          ${{genreBadge}}
        </div>
        <span class="ent-when">${{esc(item.releaseWindow || '')}}</span>
      </div>
      <h3 class="ent-title"><a href="${{esc(item.url)}}" target="_blank" rel="noopener">${{esc(item.title)}}</a></h3>
      <p class="ent-hook">${{esc(item.hook)}}</p>
    </div>
    <div class="ent-foot">
      <span class="ent-plat">${{esc(item.platform || item.category)}}</span>
      <span>${{esc(item.id || '')}} · ${{esc(item.publisher || '')}}</span>
    </div>
  </article>`;
}}

function renderEntertainment() {{
  const latest = SITE_MANIFEST[0] || {{}};
  const allEnt = latest.entertainmentRadar || [];
  const sec = document.getElementById("entSection");
  if (!allEnt.length) {{
    if (sec) sec.style.display = "none";
    return;
  }}
  if (sec) sec.style.display = "";

  const catContainer = document.getElementById("entCatPills");
  catContainer.innerHTML = ENT_CATS.map(c => {{
    const cnt = c === "All" ? allEnt.length : allEnt.filter(i => i.category === c).length;
    const label = c === "All" ? `All (${{cnt}})` : `${{ENT_ICONS[c] || ""}} ${{c}} (${{cnt}})`;
    return `<button class="filter-pill ${{state.entCat === c ? 'active' : ''}}" data-ent-cat="${{esc(c)}}" type="button">${{label}}</button>`;
  }}).join("");
  catContainer.querySelectorAll(".filter-pill").forEach(btn => {{
    btn.addEventListener("click", () => {{
      state.entCat = btn.dataset.entCat;
      renderEntertainment();
    }});
  }});

  const stContainer = document.getElementById("entStatusPills");
  stContainer.innerHTML = ENT_STATUSES.map(st =>
    `<button class="scope-btn ${{state.entStatus === st ? 'active' : ''}}" data-ent-st="${{esc(st)}}" type="button">${{st === "All" ? "All Status" : st}}</button>`
  ).join("");
  stContainer.querySelectorAll(".scope-btn").forEach(btn => {{
    btn.addEventListener("click", () => {{
      state.entStatus = btn.dataset.entSt;
      renderEntertainment();
    }});
  }});

  const q = state.query.trim().toLowerCase();
  let items = allEnt.slice();
  if (state.entCat !== "All") items = items.filter(i => i.category === state.entCat);
  if (state.entStatus !== "All") items = items.filter(i => String(i.status || "").toUpperCase() === state.entStatus);
  if (q) {{
    items = items.filter(i =>
      (i.title + " " + (i.hook || "") + " " + (i.genre || "") + " " + (i.platform || "") + " " + (i.category || "")).toLowerCase().includes(q)
    );
  }}

  const grid = document.getElementById("entGrid");
  if (!items.length) {{
    grid.innerHTML = `<div class="empty-state">No matching entertainment or gaming picks for this filter.</div>`;
    return;
  }}

  if (state.entCat === "All") {{
    grid.innerHTML = ENT_CATS.slice(1).map(cat => {{
      const grp = items.filter(i => i.category === cat);
      if (!grp.length) return "";
      return `<div class="ent-group">
        <div class="ent-group-head">
          <h3 class="ent-group-title"><span>${{ENT_ICONS[cat] || ""}}</span>${{esc(cat)}}</h3>
          <span class="sec-sub">${{grp.length}} ${{grp.length === 1 ? "pick" : "picks"}}</span>
        </div>
        <div class="ent-grid">${{grp.map(renderEntCard).join("")}}</div>
      </div>`;
    }}).join("");
  }} else {{
    grid.innerHTML = `<div class="ent-grid">${{items.map(renderEntCard).join("")}}</div>`;
  }}
}}

function renderCatalysts() {{
  const latest = SITE_MANIFEST[0];
  document.getElementById("catalystGrid").innerHTML = (latest.catalystWatch || []).map(c => `
    <article class="catalyst-card">
      <div class="cat-date">${{esc(c.date)}}</div>
      <h3 class="cat-title"><a href="${{esc(c.url)}}" target="_blank" rel="noopener">${{esc(c.title)}}</a></h3>
      <p class="cat-why">${{esc(c.why)}}</p>
    </article>
  `).join("");
}}

function pickPulseSnap(pulse, names) {{
  return names.map(n => {{
    const found = (pulse || []).find(p => p.name.toLowerCase().includes(n.toLowerCase()));
    return found ? `${{found.name.split(' ')[0]}} ${{found.price}} (${{found.pct}})` : null;
  }}).filter(Boolean);
}}

function renderArchive() {{
  const grid = document.getElementById("archiveGrid");
  grid.innerHTML = SITE_MANIFEST.map((ed, idx) => {{
    const lead = (ed.bigFive && ed.bigFive[0]) ? ed.bigFive[0].headline : ed.title;
    const snaps = pickPulseSnap(ed.morningPulse, ["Brent", "S&P", "Bitcoin"]);
    return `<article class="edition-card">
      <div>
        <div class="edition-top">
          <div class="edition-date">${{esc(ed.dateMeta.short)}}</div>
          <span class="badge ${{idx === 0 ? 'accent' : ''}}">${{idx === 0 ? 'Latest' : esc(ed.dateMeta.dayShort)}} · ${{ed.storyCount}} items</span>
        </div>
        <div class="edition-lead">${{esc(lead)}}</div>
      </div>
      <div class="edition-mini-pulse">${{snaps.map(s => `<span>${{esc(s)}}</span>`).join(" · ")}}</div>
      <div class="edition-actions">
        <a class="cta-btn" href="editions/${{esc(ed.dateIso)}}/index.html">Open Full Edition →</a>
        <button class="pill-btn preview-btn" data-iso="${{esc(ed.dateIso)}}" type="button">Quick Preview</button>
      </div>
    </article>`;
  }}).join("");

  grid.querySelectorAll(".preview-btn").forEach(btn => {{
    btn.addEventListener("click", () => openPreview(btn.dataset.iso));
  }});
}}

function openPreview(dateIso) {{
  const ed = SITE_MANIFEST.find(e => e.dateIso === dateIso);
  if (!ed) return;
  document.getElementById("modalKicker").textContent = `${{ed.dateMeta.day}}, ${{ed.dateMeta.short}} · 08:00 UAE`;
  document.getElementById("modalTitle").textContent = ed.title;
  document.getElementById("modalFullLink").href = `editions/${{ed.dateIso}}/index.html`;

  const body = document.getElementById("modalBody");
  const big5Html = (ed.bigFive || []).map(b => `
    <div class="modal-item">
      <div class="badge-row" style="margin-bottom:4px;">
        <span class="badge accent">${{esc(b.id)}}</span>
        <span class="badge">${{esc(b.publisher)}}</span>
      </div>
      <div style="font-weight:700; margin-bottom:4px;"><a href="${{esc(b.url)}}" target="_blank" rel="noopener">${{esc(b.headline)}}</a></div>
      <div style="font-size:13px; color:var(--text-muted);">${{esc(b.whyItMatters || b.perplexitySummary || '')}}</div>
    </div>
  `).join("");
  const uaeHtml = (ed.uaeMena || []).map(u => `
    <div class="modal-item">
      <div class="badge-row" style="margin-bottom:4px;"><span class="badge">UAE &amp; MENA</span><span class="badge">${{esc(u.publisher)}}</span></div>
      <div style="font-weight:700;"><a href="${{esc(u.url)}}" target="_blank" rel="noopener">${{esc(u.headline)}}</a></div>
    </div>
  `).join("");
  body.innerHTML = big5Html + uaeHtml;
  document.getElementById("previewModal").classList.add("open");
}}

document.getElementById("modalClose").addEventListener("click", () => {{
  document.getElementById("previewModal").classList.remove("open");
}});
document.getElementById("previewModal").addEventListener("click", e => {{
  if (e.target.id === "previewModal") e.target.classList.remove("open");
}});

document.querySelectorAll(".scope-btn").forEach(btn => {{
  btn.addEventListener("click", () => {{
    state.scope = btn.dataset.scope;
    document.querySelectorAll(".scope-btn").forEach(b => b.classList.toggle("active", b === btn));
    renderRadar();
  }});
}});

document.getElementById("searchBox").addEventListener("input", e => {{
  state.query = e.target.value;
  if (state.query.trim() && state.scope === "latest") {{
    state.scope = "all";
    document.querySelectorAll(".scope-btn").forEach(b => b.classList.toggle("active", b.dataset.scope === "all"));
  }}
  renderRadar();
  renderEntertainment();
}});

document.getElementById("themeToggle").addEventListener("click", () => {{
  const root = document.documentElement;
  const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
  root.setAttribute("data-theme", next);
  document.getElementById("themeToggle").textContent = next === "dark" ? "☀️ Light" : "🌙 Dark";
}});

renderPulse();
renderBigFive();
renderTopicPills();
renderRadar();
renderCatalysts();
renderEntertainment();
renderArchive();
</script>
</body>
</html>
"""


DEPLOY_WORKFLOW = """name: Deploy Daily Briefing to GitHub Pages

on:
  push:
    branches: ["main"]
  workflow_dispatch:

permissions:
  contents: read
  pages: write
  id-token: write

concurrency:
  group: "pages"
  cancel-in-progress: false

jobs:
  deploy:
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    runs-on: ubuntu-latest
    steps:
      - name: Checkout
        uses: actions/checkout@v4
      - name: Setup Pages
        uses: actions/configure-pages@v5
      - name: Upload static site artifact
        uses: actions/upload-pages-artifact@v3
        with:
          path: "."
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v4
"""


README_MD = """# Daily Briefing · Abu Dhabi (GitHub Pages Edition)

A structured, zero-dependency static news hub for your Daily Interest Briefings—featuring an editorial landing page (`index.html`) that surfaces today's top stories, live Morning Pulse markers, and cross-day relevant news filters, plus a dedicated per-date page for every daily edition.

## Repository Structure

```text
.
├── index.html                        # Editorial landing page + live topic filter + archive grid
├── editions/
│   ├── 2026-12-12/index.html         # Dedicated per-date interactive briefing (with Home/Prev/Next nav)
│   ├── 2026-12-11/index.html
│   └── ...
├── data/
│   └── manifest.json                 # Structured JSON index of all editions
├── .github/workflows/
│   └── deploy-pages.yml              # Auto-deploy to GitHub Pages on every push to main
├── scripts/
│   └── build_site.py                 # Reproducible site builder
└── .nojekyll
```

## Quick Setup on GitHub Pages (2 Minutes)

1. Create a new repository on GitHub (e.g., `daily-briefing`).
2. Push this folder to the `main` branch:
   ```bash
   git init -b main
   git add .
   git commit -m "Initial Daily Briefing site (Dec 4–12, 2026)"
   git remote add origin https://github.com/<your-username>/daily-briefing.git
   git push -u origin main
   ```
3. In your repo on GitHub, go to **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**.
4. Your site will deploy automatically to `https://<your-username>.github.io/daily-briefing/`.
"""



def validate_briefing_data(date_iso, data):
    """Fail fast if an edition uses a mismatched schema that would render blank."""
    required_lists = ["morningPulse", "bigFive", "uaeMena", "globalMacro", "interestRadar", "catalystWatch", "favoriteSites"]
    for key in required_lists:
        if key not in data or not isinstance(data[key], list):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: missing or non-list key '{key}'")
    if len(data["morningPulse"]) < 5:
        raise ValueError(f"[{date_iso}] Schema QA FAILED: morningPulse has only {len(data['morningPulse'])} items")
    for m in data["morningPulse"]:
        if not isinstance(m.get("pct"), (int, float)):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: morningPulse '{m.get('name')}' pct must be a number, got {type(m.get('pct')).__name__}")
    if len(data["bigFive"]) < 5:
        raise ValueError(f"[{date_iso}] Schema QA FAILED: bigFive has only {len(data['bigFive'])} items")
    for s in data["bigFive"]:
        if not s.get("headline") or not s.get("whyItMatters"):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: bigFive item '{s.get('id')}' missing headline/whyItMatters")


def main():
    files = sorted(glob.glob(str(SRC_DIR / "daily-briefing-*-*-*-0800.html")))
    if not files:
        raise RuntimeError("No daily briefing HTML files found")

    # Sort newest first
    editions_raw = []
    for fpath in files:
        m = re.search(r"daily-briefing-(\d{4}-\d{2}-\d{2})-0800\.html$", fpath)
        if not m:
            continue
        date_iso = m.group(1)
        raw_html = Path(fpath).read_text(encoding="utf-8")
        data = extract_briefing_data(raw_html)
        validate_briefing_data(date_iso, data)
        editions_raw.append((date_iso, raw_html, data))

    editions_raw.sort(key=lambda x: x[0], reverse=True)
    all_dates = [x[0] for x in editions_raw]

    git_backup = None
    if SITE_DIR.exists():
        if (SITE_DIR / ".git").exists():
            git_backup = SITE_DIR.parent / ".daily-briefing-site-git-backup"
            if git_backup.exists():
                shutil.rmtree(git_backup)
            shutil.move(str(SITE_DIR / ".git"), str(git_backup))
        shutil.rmtree(SITE_DIR)
    (SITE_DIR / "editions").mkdir(parents=True)
    if git_backup and git_backup.exists():
        shutil.move(str(git_backup), str(SITE_DIR / ".git"))
    (SITE_DIR / "data").mkdir(parents=True)
    (SITE_DIR / ".github/workflows").mkdir(parents=True)
    (SITE_DIR / "scripts").mkdir(parents=True)

    manifest = []
    for idx, (date_iso, raw_html, data) in enumerate(editions_raw):
        next_iso = all_dates[idx - 1] if idx > 0 else None
        prev_iso = all_dates[idx + 1] if idx + 1 < len(all_dates) else None

        ed_dir = SITE_DIR / "editions" / date_iso
        ed_dir.mkdir(parents=True, exist_ok=True)
        wrapped_html = inject_edition_nav(raw_html, date_iso, prev_iso, next_iso, all_dates)
        (ed_dir / "index.html").write_text(wrapped_html, encoding="utf-8")

        story_count = (
            len(data.get("bigFive", []))
            + len(data.get("uaeMena", []))
            + len(data.get("globalMacro", []))
            + len(data.get("interestRadar", []))
            + len(data.get("guangzhouShow", []))
            + len(data.get("favoriteSites", []))
        )
        manifest.append({
            "dateIso": date_iso,
            "dateMeta": format_date_meta(date_iso),
            "title": data.get("title", f"Daily Briefing | {date_iso}"),
            "storyCount": story_count,
            "morningPulse": data.get("morningPulse", []),
            "bigFive": data.get("bigFive", []),
            "uaeMena": data.get("uaeMena", []),
            "globalMacro": data.get("globalMacro", []),
            "interestRadar": data.get("interestRadar", []),
            "catalystWatch": data.get("catalystWatch", []),
        })

    (SITE_DIR / "data/manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    home_html = build_home_html(manifest)
    (SITE_DIR / "index.html").write_text(home_html, encoding="utf-8")
    HOME_PREVIEW_OUT.write_text(home_html, encoding="utf-8")

    (SITE_DIR / ".github/workflows/deploy-pages.yml").write_text(DEPLOY_WORKFLOW, encoding="utf-8")
    (SITE_DIR / ".nojekyll").write_text("", encoding="utf-8")
    (SITE_DIR / "README.md").write_text(README_MD, encoding="utf-8")
    shutil.copy2(__file__, SITE_DIR / "scripts/build_site.py")

    if ZIP_OUT.exists():
        ZIP_OUT.unlink()
    with zipfile.ZipFile(ZIP_OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(SITE_DIR.rglob("*")):
            if p.is_file() and ".git" not in p.relative_to(SITE_DIR).parts:
                zf.write(p, p.relative_to(SITE_DIR))

    print(f"Built site with {len(manifest)} editions: {all_dates[-1]} -> {all_dates[0]}")
    print(f"Home preview: {HOME_PREVIEW_OUT} ({HOME_PREVIEW_OUT.stat().st_size} bytes)")
    print(f"GitHub Pages ZIP: {ZIP_OUT} ({ZIP_OUT.stat().st_size} bytes)")

    qa_script = Path(__file__).parent / "qa_verify_runtime.mjs"
    if qa_script.exists():
        import subprocess
        qa_targets = [str(SITE_DIR / "index.html"), str(SITE_DIR / "editions" / all_dates[0] / "index.html")]
        res = subprocess.run(["node", str(qa_script), *qa_targets], capture_output=True, text=True)
        print(res.stdout.strip())
        if res.returncode != 0:
            raise RuntimeError(f"Runtime DOM QA FAILED:\n{res.stderr}\n{res.stdout}")



if __name__ == "__main__":
    main()
