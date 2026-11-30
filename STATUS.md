# plentyfish.ai — Project Status

**Read this file at the start of any new session on this repo, before starting new work.**
This exists specifically because work has been lost/overlooked before when a session ended
mid-task (tool-call limits, an interruption, or a missed confirmation) — this file is the
durable record that survives even if the conversation transcript isn't re-read carefully.

Last updated: 2026-11-30

## In progress / known incomplete
*(Nothing currently incomplete as of 2026-11-30.)*

## Recently completed (2026-11-30)
- Sargassum overlays now auto-refresh: scripts/generate_sargassum.py renders current + 26 weekly frames from live NOAA/AOML AFAI_7D (ERDDAP griddap) into the `sargassum_frames` table; Railway cron service `sargassum-cron` runs it Mondays 10:00 UTC; web serves /sargassum/*.png + manifest.json from DB, falling back to static/sargassum snapshot files. Map shows 'Satellite data through <date>'. Outlook card now cites USF's Oct 31, 2026 bulletin (update monthly: https://optics.marine.usf.edu/projects/SaWS.html, PDFs at /projects/SaWS/pdf/Sargassum_outlook_2026_bulletinNN_USF.pdf).
- Fixed 'API error' on maps: Carto basemap tiles began requiring an API key (served watermarked 'API KEY REQUIRED' tiles). Light/Dark basemaps in templates/index.html and templates/map.html now use key-free Esri Gray Canvas (+ labels). Do not use basemaps.cartocdn.com again without a key.

## Recently completed (previous session)
- Reader polish (desktop): image panel converted from single sticky-swap image to a real scrolling column of per-page images, bidirectionally scroll-synced with the text panel by scroll fraction; fixed search box scrolling off-screen by wrapping header+layout in a fixed-height flex shell so the outer page can't scroll; added Chrome-style orange find-on-page highlight colors + a scrollbar-adjacent minimap strip showing all match locations. Verified live on coleridge-1826.
- Fixed reader bug: bottom text lines were hidden behind mobile browser chrome/gesture bar (safe-area-inset-bottom padding added)
- LOC crawl (~700-800 of 1,143 non-newspaper results): confirmed diminishing returns past ~1920 (encyclopedia volumes, phone books, incidental matches) -- switched to spot-checking specific titles per Noel's direction rather than continuing chronologically
- Added 1922 archaeological collections note (Anguilla's thin archaeological record vs. neighbors)
- Note: "The CARICOM Bibliography" (1977) and a couple other hlas-bi-prefixed items hit repeated LOC server 503s -- worth retrying later, not a dead end, just a bad server day

## Standing project facts (won't change often)
- Stack: Flask + PostgreSQL + Railway, repo `noelwiggins/plentyfish`
- Railway project ID: 1b4b770e-b467-41b7-a6f9-d701e53e6dbb, web service ID: 0bfec7da-63b1-43c1-a665-cab5150531e7
- Live URLs: plentyfish.up.railway.app / plentyfish.ai
- Library reader pattern (`templates/reader.html`) is the canonical "split-panel source-verified reader" — see Claude's memory for the full reusable spec if rebuilding this for another project (Plantacopia, medical records, bills, etc.)
- 7 confirmed-public-domain books live in `/library` with full reader support (Coleridge 1826, Down the Islands 1887, Trinidad 1866, Sailing Directions 1868, Gossip of the Caribbees 1893, Pinkerton 1811, West Indies/Fiske 1911)
- 22+ historical maps/charts live at `/historical-maps`, sourced from LOC, Digital Commonwealth, Rumsey, Gallica, DPLA, Europeana
- ~500 of ~1,143 non-newspaper LOC search results checked for genuine Anguilla content (ongoing, not exhaustive)
- Europeana pass just started — confirmed metadata-only search (no full-text), heavily polluted by the eel species (Anguilla anguilla) in raw queries, needs query refinement each time

## How to use this file going forward
- **Starting a session**: read this file first. If "In progress" isn't empty, treat those items as the priority before anything new gets asked.
- **Ending a session with something incomplete** (ran out of tool calls, a multi-step task got interrupted, something needs confirmation before proceeding): update the "In progress" section with exactly what's left and why, before the turn ends.
- **Completing something**: move it from "In progress" to "Recently completed," and prune "Recently completed" periodically (keep last ~10-15 items, not the full history — that's what git log is for).
