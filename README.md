# milleTeknikScrapning

Skrapar produkter från [milleteknik.se/butik](https://www.milleteknik.se/butik/) och exporterar till CSV.

Scriptet hämtar för varje produkt:

- bild (URL)
- produkttyp (t.ex. Likriktare/Batteribackuper)
- utgående spänning
- max strömuttag
- batterikapacitet
- serie (t.ex. ECO, NEO, NOVA, EN54)

## Exempel

```bash
python milleteknik.py
```

Resultat sparas till `milleteknik_produkter.csv`.

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Användning

```bash
# Kör alla produkter
python milleteknik.py

# Egen output-fil
python milleteknik.py --output produkter.csv

# Begränsa antal produkter vid test
python milleteknik.py --limit 10

# Kör även via gamla filnamnet (bakåtkompatibelt)
python antagning.py
```

### Argument

| Argument | Beskrivning | Default |
|----------|-------------|---------|
| `--output`, `-o` | Namn på CSV-fil | `milleteknik_produkter.csv` |
| `--delay`, `-d` | Fördröjning mellan requests i sekunder | `0.3` |
| `--limit`, `-l` | Max antal produkter att hämta (0 = alla) | `0` |

## Hur det fungerar

1. Hämtar produktlänkar från butikssidan.
2. Besöker varje produktsida och läser:
	- produktnamn
	- huvudbild
	- kategorier/produkttyp
	- attribut från produktens datatabell
3. Härleder serienamn från namn + kategorier.
4. Exporterar allt till CSV (UTF-8 med BOM för Excel-kompatibilitet).

## Beroenden

- [requests](https://docs.python-requests.org/)
- [Beautiful Soup 4](https://www.crummy.com/software/BeautifulSoup/)
- [lxml](https://lxml.de/)

## Licens

MIT
