#!/usr/bin/env python3
"""Repo-native site rebuilder for m8822/daily-briefing (runs inside GitHub Actions or locally).

Reads all existing editions/*/index.html in the repo root, extracts BRIEFING_DATA,
validates schema, refreshes Prev/Next/Jump navigation bars across all editions,
rebuilds data/manifest.json and index.html, and runs Node runtime DOM QA.
"""

import html
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EDITIONS_DIR = REPO_ROOT / "editions"
DATA_DIR = REPO_ROOT / "data"
QA_SCRIPT = REPO_ROOT / "scripts" / "qa_verify_runtime.mjs"


def extract_briefing_data(html_text: str) -> dict:
    m = re.search(r"const\s+BRIEFING_DATA\s*=\s*(\{.*?\});\s*\n", html_text, re.S)
    if not m:
        m = re.search(r"const\s+BRIEFING_DATA\s*=\s*(\{.*?\});", html_text, re.S)
    if not m:
        raise ValueError("Could not locate BRIEFING_DATA in HTML file")
    return json.loads(m.group(1))


def strip_existing_nav(html_text: str) -> str:
    """Remove any previously injected gh-site-bar nav/style block before re-injecting."""
    html_text = re.sub(
        r"\s*<style>\s*\.gh-site-bar\s*\{.*?</nav>\s*",
        "\n",
        html_text,
        count=1,
        flags=re.S,
    )
    return html_text


def format_date_meta(date_str: str) -> dict:
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return {
        "iso": date_str,
        "short": dt.strftime("%d %b %Y"),
        "day": dt.strftime("%A"),
        "dayShort": dt.strftime("%a"),
        "monthDay": dt.strftime("%b %d"),
    }


def inject_edition_nav(
    html_text: str,
    date_iso: str,
    prev_iso: str | None,
    next_iso: str | None,
    all_dates: list[str],
) -> str:
    html_text = strip_existing_nav(html_text)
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
        f'<option value="../{d}/index.html"{" selected" if d == date_iso else ""}>'
        f'{format_date_meta(d)["short"]} ({format_date_meta(d)["dayShort"]})</option>'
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
    return re.sub(r"(<body[^>]*>)", r"\1\n" + nav_block, html_text, count=1)


def validate_briefing_data(date_iso: str, data: dict):
    required_lists = [
        "morningPulse",
        "bigFive",
        "uaeMena",
        "globalMacro",
        "interestRadar",
        "catalystWatch",
        "favoriteSites",
    ]
    for key in required_lists:
        if key not in data or not isinstance(data[key], list):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: missing or non-list key '{key}'")
    if len(data["morningPulse"]) < 5:
        raise ValueError(f"[{date_iso}] Schema QA FAILED: morningPulse has only {len(data['morningPulse'])} items")
    for m in data["morningPulse"]:
        if not isinstance(m.get("pct"), (int, float)):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: morningPulse '{m.get('name')}' pct must be numeric")
    if len(data["bigFive"]) < 5:
        raise ValueError(f"[{date_iso}] Schema QA FAILED: bigFive has only {len(data['bigFive'])} items")
    for s in data["bigFive"]:
        if not s.get("headline") or not s.get("whyItMatters"):
            raise ValueError(f"[{date_iso}] Schema QA FAILED: bigFive item '{s.get('id')}' missing headline/whyItMatters")


def build_home_html(manifest: list[dict]) -> str:
    # Reuse the exact homepage layout by importing build_home_html from scripts/build_site.py if present,
    # or updating SITE_MANIFEST inside existing index.html as a fallback.
    build_site_path = REPO_ROOT / "scripts" / "build_site.py"
    if build_site_path.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_site_mod", str(build_site_path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "build_home_html"):
            home = mod.build_home_html(manifest)
            # Update masthead time label to 06:00 UAE if latest edition title specifies 06:00 UAE
            if "06:00 UAE" in manifest[0].get("title", ""):
                home = home.replace("· 08:00 UAE ·", "· 06:00 UAE ·")
            return home
    raise RuntimeError("scripts/build_site.py not found; cannot build homepage")


def main():
    edition_files = sorted(EDITIONS_DIR.glob("*/index.html"))
    if not edition_files:
        raise RuntimeError(f"No edition HTML files found under {EDITIONS_DIR}")

    editions_raw = []
    for fpath in edition_files:
        date_iso = fpath.parent.name
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_iso):
            continue
        raw_html = fpath.read_text(encoding="utf-8")
        data = extract_briefing_data(raw_html)
        validate_briefing_data(date_iso, data)
        editions_raw.append((date_iso, fpath, raw_html, data))

    editions_raw.sort(key=lambda x: x[0], reverse=True)
    all_dates = [x[0] for x in editions_raw]

    manifest = []
    for idx, (date_iso, fpath, raw_html, data) in enumerate(editions_raw):
        next_iso = all_dates[idx - 1] if idx > 0 else None
        prev_iso = all_dates[idx + 1] if idx + 1 < len(all_dates) else None

        wrapped_html = inject_edition_nav(raw_html, date_iso, prev_iso, next_iso, all_dates)
        if wrapped_html != raw_html:
            fpath.write_text(wrapped_html, encoding="utf-8")

        story_count = (
            len(data.get("bigFive", []))
            + len(data.get("uaeMena", []))
            + len(data.get("globalMacro", []))
            + len(data.get("interestRadar", []))
            + len(data.get("entertainmentRadar", []))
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
            "entertainmentRadar": data.get("entertainmentRadar", []),
        })

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    home_html = build_home_html(manifest)
    (REPO_ROOT / "index.html").write_text(home_html, encoding="utf-8")

    print(f"Rebuilt repo site with {len(manifest)} editions: {all_dates[-1]} -> {all_dates[0]}")

    if QA_SCRIPT.exists():
        qa_targets = [
            str(REPO_ROOT / "index.html"),
            str(EDITIONS_DIR / all_dates[0] / "index.html"),
        ]
        res = subprocess.run(["node", str(QA_SCRIPT), *qa_targets], capture_output=True, text=True)
        print(res.stdout.strip())
        if res.returncode != 0:
            print(res.stderr, file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
