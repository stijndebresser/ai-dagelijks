# AI Dagelijks

Een kleine, statische nieuwskrant over kunstmatige intelligentie. Elke nacht wordt de editie automatisch opgebouwd en gepubliceerd op GitHub Pages.

**Live:** https://stijndebresser.github.io/ai-dagelijks/

## Hoe het werkt

![Schematische tekening van AI Dagelijks](docs/assets/architectuur.jpg)

1. **13 nieuwswebsites** zetten hun nieuwste AI-artikelen klaar.
2. **Het krantenjongetje** (het programma op deze computer) haalt alles op, sorteert het en kiest de 3 belangrijkste verhalen. Een geplande taak start het elke nacht om 05:00.
3. **De GitHub-repo** bewaart de krant: alle artikelen van vandaag plus een archief van 30 edities.
4. **GitHub Pages** zet de krant als website online.
5. **Jij** leest, zoekt, filtert en bewaart in je browser.

## Wat het doet

- Haalt AI-nieuws op uit 13 feeds: TechCrunch, The Verge, Ars Technica, MIT Technology Review, WIRED, The Decoder, MarkTechPost, OpenAI, Hugging Face, arXiv cs.AI, Hacker News en Bing Nieuws (NL + EN).
- Dedupliceert verhalen over bronnen heen, categoriseert ze (Onderzoek, Producten, Bedrijven, Beleid, Samenleving, Open source, Overig) en rangschikt op actualiteit, brongewicht en relevantie.
- Bewaart 30 edities in `docs/data/archive/`; je kunt in de app terugbladeren.
- Statische site zonder framework, buildstap of backend. Bewaarde en gelezen artikelen staan alleen in `localStorage` van de bezoeker.

## Architectuur

```
scripts/refresh.py     Scraper + rangschikking (alleen Python-stdlib)
scripts/nightly.sh     Pull → refresh → commit → push
docs/                  GitHub Pages-site (branch main, map /docs)
  index.html
  assets/styles.css
  assets/app.js
  data/news.json       Nieuwste editie
  data/archive/        YYYY-MM-DD.json + index.json
```

De refresh draait **lokaal op de eigen user** als Hermes-cronjob, niet in GitHub Actions. GitHub Pages bouwt de site uit branch `main` / map `docs` zodra er nieuwe data gepusht wordt.

## Handmatig

```bash
# Nieuwe editie ophalen (schrijft docs/data)
python3 scripts/refresh.py

# Volledige nachtrun: ophalen, committen en pushen
bash scripts/nightly.sh

# Lokaal bekijken
cd docs && python3 -m http.server 8765
```

De geplande taak draait elke dag om 05:00 uur Europe/Amsterdam en logt naar `~/.ai-dagelijks/refresh.log`.

## Bron toevoegen

Zet een entry in `SOURCES` in `scripts/refresh.py` (`type`: `rss`, `bing` of `hn`). Feedparser is niet nodig; RSS 2.0, Atom en RDF worden met de stdlib geparsed.
