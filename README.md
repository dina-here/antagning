# antagning

Jämför antagningspoäng för gymnasieprogram från [gymnasium.se](https://www.gymnasium.se) i en sorterad tabell i terminalen – perfekt när du vill se vilka skolor som är svårast/lättast att komma in på.

## Exempel

```
$ python antagning.py "Naturvetenskapsprogrammet"

Söker: Naturvetenskapsprogrammet i Göteborg...

Hittade 37 program (28 med antagningspoäng)

Skola                                    Inriktning                                        Poäng
----------------------------------------------------------------------------------------------
L M Engströms Gymnasium                                                                     322.5
Göteborgs Högre Samskola                                                                    317.5
Kitas Gymnasium                          Naturvetenskap                                     287.5
...
```

## Installation

```bash
# Klona repot
git clone https://github.com/<ditt-användarnamn>/antagning.git
cd antagning

# Skapa och aktivera virtuell miljö
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# Installera beroenden
pip install -r requirements.txt
```

## Användning

```bash
# Grundläggande – söker Naturvetenskapsprogrammet i Göteborg (default)
python antagning.py "Naturvetenskapsprogrammet"

# Ange en annan ort
python antagning.py "Naturvetenskapsprogrammet" --plats Stockholm

# Sortera på skolnamn i stället för poäng
python antagning.py "Ekonomiprogrammet" --plats Malmö --sort school
```

### Argument

| Argument | Beskrivning | Default |
|----------|-------------|---------|
| `program` | Gymnasieprogram att söka | *(obligatoriskt)* |
| `--plats` | Ort | `Göteborg` |
| `--sort`  | `points` (högst poäng först) eller `school` (A–Ö) | `points` |

## Hur det fungerar

Scriptet söker på `gymnasium.se/sok/{program}-{ort}` och läser resultatkorten direkt från sökresultatsidan – det behöver alltså inte besöka varje skolas egna sida. Alla sidor i pagineringen hämtas automatiskt.

Inriktningar som är *Särskild variant* av ett orelaterat ämne (t.ex. *Musik – Särskild variant* när man söker Naturvetenskapsprogrammet) filtreras bort automatiskt.

## Beroenden

- [requests](https://docs.python-requests.org/)
- [Beautiful Soup 4](https://www.crummy.com/software/BeautifulSoup/)
- [lxml](https://lxml.de/)

## Licens

MIT
