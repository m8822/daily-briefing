# Daily Briefing · Abu Dhabi (GitHub Pages Edition)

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
