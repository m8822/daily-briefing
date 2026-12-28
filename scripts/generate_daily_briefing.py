#!/usr/bin/env python3
"""Automated Daily Interest Briefing generator for GitHub Actions (zero-click, 06:00 UAE).

Uses the Google GenAI Python SDK (`google-genai`) with Google Search grounding to
research the last 24 hours of verified news, markets, UAE/MENA developments, EVs/AI,
Catalyst Watch, genre-curated Entertainment & Gaming Radar (Section F), and Favorite Tech Picks,
resolves grounding redirect URLs to clean publisher URLs, renders editions/<YYYY-MM-DD>/index.html
from scripts/briefing_template.html, and runs scripts/rebuild_repo_site.py + Node runtime DOM QA.
"""

import concurrent.futures
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

from google import genai
from google.genai import types

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = REPO_ROOT / "scripts" / "briefing_template.html"
EDITIONS_DIR = REPO_ROOT / "editions"
REBUILD_SCRIPT = REPO_ROOT / "scripts" / "rebuild_repo_site.py"

UAE_TZ = timezone(timedelta(hours=4))
DEFAULT_MODELS = [
    "gemini-helium",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-4-neon",
]
REDIRECT_PREFIX = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/"
UA = "Mozilla/5.0 (compatible; Google-Agent; +https://developers.google.com/crawling/docs/crawlers-fetchers/google-agent)"


def build_prompt(date_iso: str, date_display: str, weekday: str) -> str:
    title = f"Daily Briefing | {date_display} | 06:00 UAE"
    return f"""You are an executive news researcher compiling the Daily Interest Briefing for an Abu Dhabi, UAE reader.
Today is {weekday}, {date_display} ({date_iso}), 06:00 AM Asia/Dubai (UTC+4).

Use Google Search to gather VERIFIED, REAL, CURRENT reporting from the last 24 hours (extend to 48h only if a beat is quiet).
Every URL MUST be a real, direct article or finance quote URL returned by your search results (NEVER fabricate URLs or use placeholder links).

Return ONLY a single valid JSON object (no markdown commentary before or after it) matching this EXACT schema:

{{
  "title": "{title}",
  "morningPulse": [
    {{
      "name": "Murban Crude" | "Brent Oil" | "Gold" | "Silver" | "S&P 500" | "Nasdaq 100" | "U.S. 10Y Yield" | "Bitcoin" | "USD/JPY",
      "price": "$88.63/bbl",
      "pct": 1.93,
      "url": "https://...",
      "source": "Google Finance / Trading Economics (session note)"
    }}
  ],
  "bigFive": [
    {{
      "id": "A1",
      "headline": "Concise, punchy headline",
      "url": "https://...",
      "publisher": "Reuters",
      "date": "{date_display}",
      "status": "NEW" | "UPDATE",
      "sourceType": "Global Wire" | "Regional MENA" | "Tech & Trade" | "Official",
      "tag": "2-3 word beat tag",
      "facts": ["Fact sentence 1 with specific numbers.", "Fact sentence 2 with key context."],
      "whyItMatters": "1 crisp sentence on executive/UAE/market impact.",
      "perplexitySummary": "2-sentence clean editorial summary.",
      "altSources": []
    }}
  ],
  "uaeMena": [
    {{
      "id": "B1",
      "headline": "...",
      "url": "https://...",
      "publisher": "The National",
      "date": "{date_display}",
      "sourceType": "Regional MENA",
      "fact": "1 crisp factual sentence.",
      "takeaway": "1 crisp strategic takeaway."
    }}
  ],
  "globalMacro": [
    {{
      "id": "C1",
      "headline": "...",
      "url": "https://...",
      "publisher": "Bloomberg",
      "date": "{date_display}",
      "sourceType": "Global Wire",
      "summary": "1-2 crisp sentences."
    }}
  ],
  "interestRadar": [
    {{
      "id": "D1",
      "topic": "AI & Tech" | "EVs & Mobility" | "Investing" | "AI Productivity" | "Leadership" | "Gaming",
      "headline": "...",
      "url": "https://...",
      "publisher": "CnEVPost",
      "date": "{date_display}",
      "summary": "1-2 crisp sentences."
    }}
  ],
  "catalystWatch": [
    {{
      "id": "E1",
      "date": "Mon 28 Dec · 18:30 UAE",
      "title": "Upcoming 7-day catalyst",
      "url": "https://...",
      "why": "1 crisp sentence on why it matters."
    }}
  ],
  "entertainmentRadar": [
    {{
      "id": "F1",
      "category": "Movies (Cinemas)" | "Streaming" | "TV Shows" | "PC Games" | "Console & Digital",
      "status": "NEW" | "THIS WEEK" | "TRENDING" | "LOOKOUT",
      "genre": "e.g. Sci-Fi / Action-Thriller / Prestige Drama / Documentary / Anime / Action-Adventure / ARPG / Soulslike",
      "releaseWindow": "e.g. Now Showing · UAE / Thu 01 Jan / Jan 2027",
      "title": "Exact verified movie, show, or game title",
      "url": "https://...",
      "platform": "VOX Cinemas UAE / Reel Cinemas / Netflix / Apple TV+ / Prime Video / OSN+ / Disney+ / Steam / Epic / PS5 / PS Plus UAE",
      "publisher": "IGN / PC Gamer / PlayStation Blog / Variety / Hollywood Reporter / The National / Tbreak",
      "hook": "1 crisp sentence on why it's worth watching or playing."
    }}
  ],
  "guangzhouShow": [],
  "favoriteSites": [
    {{
      "id": "G1",
      "site": "MakeUseOf / How-To Geek / PCMag / Tom's Guide / Ars Technica",
      "date": "{date_display[:6]}",
      "headline": "...",
      "url": "https://...",
      "hook": "1 crisp practical takeaway."
    }}
  ]
}}

STRICT RULES:
1. morningPulse MUST contain all 9 markers (Murban Crude, Brent Oil, Gold, Silver, S&P 500, Nasdaq 100, U.S. 10Y Yield, Bitcoin, USD/JPY) sorted descending by pct. `pct` MUST be a JSON float/number (e.g. 1.93 or -0.42), NEVER a string.
2. bigFive MUST have exactly 5 items (A1-A5) spanning UAE/GCC, Geopolitics/Macro, EVs/BYD/China Auto, and AI/Tech.
3. uaeMena MUST have 3 items (B1-B3); globalMacro MUST have 3 items (C1-C3); interestRadar MUST have 5 items (D1-D5); catalystWatch MUST have 4 items (E1-E4).
4. entertainmentRadar MUST have 12 to 15 VERIFIED items (F1-F15) covering ALL FIVE categories, strictly filtered to the reader's selected genres & platforms:
   - **Movies, Streaming & TV Genres (FOCUS ON THESE):**
     * Sci-Fi, Fantasy & Superhero (blockbusters, space, dystopian)
     * Action, Thriller, Espionage & Crime (high-stakes, heist, spy)
     * Prestige Drama, Historical & Biopics (award-caliber series/films)
     * Comedy, Documentaries (Tech/Finance/Sports) & Anime
     * EXCLUDE Horror and Psychological Suspense titles.
   - **PC & Console Gaming Genres (FOCUS ON THESE):**
     * Action-Adventure & Open-World (AAA story games, GTA, PlayStation first-party exclusives)
     * RPGs, ARPGs & Soulslikes (story RPGs, Diablo/Path of Exile, Elden Ring-style)
     * EXCLUDE competitive FPS/extraction shooters, RTS/management sims, and horror indies.
   - **Platform & Regional Priority:**
     * "Movies (Cinemas)": Prioritize verified UAE cinema releases (VOX Cinemas, Reel Cinemas, Novo Cinemas UAE).
     * "Streaming" & "TV Shows": Prioritize Netflix, Apple TV+, Prime Video, OSN+, and Disney+.
     * "PC Games": Prioritize Steam and Epic Games Store.
     * "Console & Digital": Prioritize PlayStation 5 (PS5) and PS Plus UAE. (De-prioritize Xbox/Game Pass and Nintendo Switch 2 unless a major cross-platform Action-Adventure or RPG.)
   - **STRICT QCQA FACTUALITY FOR SECTION F:** Every title, season number, and release date MUST be explicitly verified in your Google Search results for {date_display} (late 2026 / early 2027). NEVER invent sequel subtitles, fake seasons, or unverified release windows. Only tag "NEW" or "THIS WEEK" if confirmed released/releasing within 7 days of {date_display}; otherwise use "TRENDING" or "LOOKOUT". Always include a concise `genre` value on every item.
5. favoriteSites MUST have 4 to 8 high-signal practical tech picks (MakeUseOf, How-To Geek, PCMag, Tom's Guide, Engadget, ZDNET) with URLs distinct from Sections A-F.
6. Output ONLY valid JSON. Do not include any markdown notes outside the JSON object.
"""


def extract_json_payload(raw_text: str) -> dict:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def _resolve_single_url(url: str) -> str:
    if not isinstance(url, str) or not url.startswith(REDIRECT_PREFIX):
        return url
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=6) as resp:
                final_url = resp.geturl()
                if final_url and not final_url.startswith(REDIRECT_PREFIX):
                    return final_url
        except Exception:
            continue
    return url


def resolve_grounding_urls(data: dict) -> dict:
    """Resolve vertexaisearch grounding redirect URLs to clean direct publisher URLs in parallel."""
    refs = []

    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "url" and isinstance(v, str) and v.startswith(REDIRECT_PREFIX):
                    refs.append((obj, k, v))
                else:
                    walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    if not refs:
        return data

    unique_urls = list({u for _, _, u in refs})
    resolved_map = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futs = {pool.submit(_resolve_single_url, u): u for u in unique_urls}
        for fut in concurrent.futures.as_completed(futs):
            orig = futs[fut]
            try:
                resolved_map[orig] = fut.result()
            except Exception:
                resolved_map[orig] = orig

    resolved_count = 0
    for obj, k, orig in refs:
        final_u = resolved_map.get(orig, orig)
        obj[k] = final_u
        if final_u != orig:
            resolved_count += 1
    print(f"Resolved {resolved_count}/{len(refs)} grounding redirect URLs to direct publisher links.")
    return data


def sanitize_data(data: dict, title: str) -> dict:
    data["title"] = title
    data.setdefault("guangzhouShow", [])
    data.setdefault("entertainmentRadar", [])
    data.setdefault("favoriteSites", [])

    # Coerce pct to float safely
    for m in data.get("morningPulse", []):
        pct = m.get("pct", 0.0)
        if isinstance(pct, str):
            cleaned = re.sub(r"[^0-9.\-]", "", pct)
            m["pct"] = float(cleaned) if cleaned else 0.0
        elif not isinstance(pct, (int, float)):
            m["pct"] = 0.0
    data["morningPulse"].sort(key=lambda x: x.get("pct", 0.0), reverse=True)

    # Ensure bigFive facts is a list of strings & altSources exists
    for b in data.get("bigFive", []):
        if isinstance(b.get("facts"), str):
            b["facts"] = [b["facts"]]
        b.setdefault("altSources", [])
        b.setdefault("status", "NEW")
        b.setdefault("sourceType", "Global Wire")

    # Normalize entertainmentRadar statuses/categories/genres
    valid_cats = {
        "Movies (Cinemas)",
        "Streaming",
        "TV Shows",
        "PC Games",
        "Console & Digital",
    }
    valid_statuses = {"NEW", "THIS WEEK", "TRENDING", "LOOKOUT"}
    for idx, item in enumerate(data.get("entertainmentRadar", []), 1):
        item.setdefault("id", f"F{idx}")
        if item.get("category") not in valid_cats:
            item["category"] = "Streaming"
        st = str(item.get("status", "NEW")).upper().strip()
        item["status"] = st if st in valid_statuses else "NEW"
        item.setdefault("genre", "")

    return data


def call_gemini(client: genai.Client, prompt: str, models: list[str]) -> str:
    last_err = None
    for model in models:
        print(f"Calling Gemini API model={model} with Google Search grounding...")
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.2,
                ),
            )
            if resp.text and "{" in resp.text:
                print(f"Received grounded response from {model} ({len(resp.text)} chars)")
                return resp.text
        except Exception as e:
            print(f"generate_content failed on {model}: {e}", file=sys.stderr)
            last_err = e

        # Fallback to Interactions API if generate_content is unsupported for that model
        try:
            interaction = client.interactions.create(
                model=model,
                input=prompt,
                tools=[{"type": "google_search"}],
            )
            out = getattr(interaction, "output_text", "") or ""
            if out and "{" in out:
                print(f"Received grounded interaction from {model} ({len(out)} chars)")
                return out
        except Exception as e:
            print(f"interactions.create failed on {model}: {e}", file=sys.stderr)
            last_err = e

    raise RuntimeError(f"All Gemini API models failed. Last error: {last_err}")


def main():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY environment variable is missing. "
            "Add GEMINI_API_KEY in GitHub Repo Settings -> Secrets and variables -> Actions."
        )

    now_uae = datetime.now(UAE_TZ)
    force_date = os.environ.get("FORCE_DATE", "").strip()
    if force_date:
        dt = datetime.strptime(force_date, "%Y-%m-%d").replace(tzinfo=UAE_TZ)
    else:
        dt = now_uae

    date_iso = dt.strftime("%Y-%m-%d")
    date_display = dt.strftime("%d %b %Y")
    weekday = dt.strftime("%A")
    title = f"Daily Briefing | {date_display} | 06:00 UAE"

    custom_model = os.environ.get("GEMINI_MODEL", "").strip()
    models = [custom_model] + [m for m in DEFAULT_MODELS if m != custom_model] if custom_model else DEFAULT_MODELS

    client = genai.Client(api_key=api_key)
    prompt = build_prompt(date_iso, date_display, weekday)

    data = None
    for attempt in range(1, 3):
        raw_text = call_gemini(client, prompt, models)
        try:
            parsed = extract_json_payload(raw_text)
            data = sanitize_data(parsed, title)
            if (
                len(data.get("morningPulse", [])) >= 5
                and len(data.get("bigFive", [])) >= 5
                and len(data.get("entertainmentRadar", [])) >= 10
            ):
                break
            raise ValueError("Incomplete morningPulse, bigFive, or entertainmentRadar array")
        except Exception as e:
            print(f"Attempt {attempt} JSON/schema validation failed: {e}", file=sys.stderr)
            if attempt == 2:
                raise

    data = resolve_grounding_urls(data)

    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    download_name = f"daily-briefing-{date_iso}-0600.html"
    rendered = (
        tpl.replace("{{TITLE}}", data["title"])
        .replace("{{BRIEFING_DATA_JSON}}", json.dumps(data, indent=2, ensure_ascii=False))
        .replace("{{DOWNLOAD_FILENAME}}", download_name)
    )

    ed_dir = EDITIONS_DIR / date_iso
    ed_dir.mkdir(parents=True, exist_ok=True)
    out_file = ed_dir / "index.html"
    out_file.write_text(rendered, encoding="utf-8")
    print(f"Wrote {out_file} ({out_file.stat().st_size} bytes)")

    res = subprocess.run([sys.executable, str(REBUILD_SCRIPT)], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
