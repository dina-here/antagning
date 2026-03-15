#!/usr/bin/env python3
"""
Skrapar produktinformation från Milleteknik's webbbutik.

Hämtar alla produkter från https://www.milleteknik.se/butik/ och besöker
varje produktsida för att samla in:
  - Produktnamn
  - Bild (URL till huvudbild)
  - Produkttyp (t.ex. Likriktare/Batteribackuper)
  - Utgående spänning
  - Max strömuttag (A)
  - Batterikapacitet
  - Serienamn (ECO, NEO, NOVA, EN54, …)

Resultatet sparas till milleteknik_produkter.csv

Beroenden:
  pip install requests beautifulsoup4 lxml

Användning:
  py milleteknik.py
  py milleteknik.py --output produkter.csv
    py milleteknik.py --limit 20
"""

import argparse
import csv
import re
import sys
import time

import requests
from bs4 import BeautifulSoup


# ---------------------------------------------------------------------------
# Konstanter
# ---------------------------------------------------------------------------

BASE_URL   = "https://www.milleteknik.se"
SHOP_URL   = "https://www.milleteknik.se/butik/"
CSV_OUTPUT = "milleteknik_produkter.csv"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)

# Kända serienamn – ordningen spelar roll (längre/exaktare matchningar först)
SERIER = ["EN54", "NOVA", "NEO", "ECO", "SINUS", "RACK", "MOVEO", "SHS", "PoE"]

# Kategorier som räknas som "produkttyp" (önskvärd prioritetsordning)
PRODUKTTYP_PRIORITET = [
    "Likriktare/Batteribackuper",
    "SINUS UPS",
    "PoE Switch med batteribackup",
    "PoE med managed switch och batteribackup",
    "PoE strömsförsörjning utan inbyggd batteribackup",
    "Nätaggregat",
    "Batterier",
    "Batteriboxar & batterihyllor",
    "Tillbehör",
]

# ---------------------------------------------------------------------------
# HTTP-hjälpfunktioner
# ---------------------------------------------------------------------------

def skapa_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def hamta_sida(url: str, session: requests.Session) -> BeautifulSoup | None:
    """Hämtar en URL och returnerar ett BeautifulSoup-objekt, eller None vid fel."""
    try:
        svar = session.get(url, timeout=30)
        svar.raise_for_status()
        return BeautifulSoup(svar.text, "lxml")
    except Exception as fel:
        print(f"  [FEL] {url}: {fel}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Skrapa butikssida – samla produktlänkar
# ---------------------------------------------------------------------------

def hamta_produkt_urls(session: requests.Session) -> list[str]:
    """
    Går igenom butikssidan (inkl. eventuell paginering) och samlar
    alla unika /produkt/-URL:er.
    """
    urls: list[str] = []
    sedda: set[str] = set()
    nasta_url: str | None = SHOP_URL
    sida = 1

    while nasta_url:
        print(f"  Hämtar butikssida {sida}: {nasta_url}")
        soup = hamta_sida(nasta_url, session)
        if not soup:
            break

        # WooCommerce produktkort ligger vanligen i li.product
        for element in soup.select("li.product, .product-type-simple, .product-type-variable"):
            for lanktag in element.find_all("a", href=True):
                href: str = lanktag["href"]
                if "/produkt/" in href and href not in sedda:
                    # Ta bort query-strängar och ankare
                    ren_url = href.split("?")[0].split("#")[0].rstrip("/") + "/"
                    if ren_url not in sedda:
                        sedda.add(ren_url)
                        urls.append(ren_url)
                    break  # bara första länken per kort

        # Paginering – leta efter "Nästa sida"-länk
        nasta_tag = soup.select_one(
            "a.next.page-numbers, .woocommerce-pagination a.next, a[rel='next']"
        )
        nasta_url = nasta_tag["href"] if nasta_tag else None
        sida += 1
        time.sleep(0.4)

    # Fallback: om li.product gav 0 träffar, samla alla /produkt/-länkar på sidan
    if not urls:
        print("  Varning: hittade inga li.product – provar bredare sökning…")
        soup = hamta_sida(SHOP_URL, session)
        if soup:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/produkt/" in href and href not in sedda:
                    ren_url = href.split("?")[0].split("#")[0].rstrip("/") + "/"
                    if ren_url not in sedda:
                        sedda.add(ren_url)
                        urls.append(ren_url)

    return urls


# ---------------------------------------------------------------------------
# Hjälpfunktioner för datautvinning
# ---------------------------------------------------------------------------

def extrahera_serie(namn: str, kategorier: list[str]) -> str:
    """Returnerar serienamnet baserat på produktnamn eller kategorier."""
    text = " ".join([namn] + kategorier)
    for serie in SERIER:
        if re.search(rf"\b{serie}\b", text, re.IGNORECASE):
            return serie
    return ""


def extrahera_produkttyp(kategorier: list[str]) -> str:
    """Väljer den mest relevanta produkttypen ur kategorilistan."""
    kat_lower = {k.lower(): k for k in kategorier}
    for prio in PRODUKTTYP_PRIORITET:
        if prio.lower() in kat_lower:
            return kat_lower[prio.lower()]
    # Om ingen prioritetsmatch – returnera första kategorin som inte är en serie
    for kat in kategorier:
        if not any(s.lower() in kat.lower() for s in SERIER):
            return kat
    return kategorier[0] if kategorier else ""


def normalisera_attribut(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def las_attribut_tabell(soup: BeautifulSoup) -> dict[str, str]:
    """
    Läser WooCommerce produktattribut ur tabellen i "Data"-fliken.
    Returnerar en dict {etiketttext_lowercase: värdetext}.
    """
    attribut: dict[str, str] = {}
    # WooCommerce kan använda flera olika tabellklasser
    for tabell in soup.select(
        "table.woocommerce-product-attributes, "
        "table.shop_attributes, "
        "#tab-additional_information table"
    ):
        for rad in tabell.find_all("tr"):
            th = rad.find("th")
            td = rad.find("td")
            if th and td:
                nyckel = normalisera_attribut(th.get_text()).lower()
                varde  = normalisera_attribut(td.get_text())
                # Ta bort "·" och extra whitespace som WooCommerce lägger till
                varde = re.sub(r"\s*·\s*", ", ", varde).strip(", ")
                attribut[nyckel] = varde
    return attribut


def hamta_fran_attribut(attribut: dict[str, str], nycklar: list[str]) -> str:
    """Provar en lista med möjliga nycklar och returnerar det första fyndet."""
    for n in nycklar:
        if n in attribut:
            return attribut[n]
    # Partiell matchning
    for n in nycklar:
        for k, v in attribut.items():
            if n in k:
                return v
    return ""


def hamta_artikel_och_enummer(soup: BeautifulSoup) -> tuple[str, str]:
    """Hämtar Artikelnummer och E-nummer från produktsammanfattningen."""
    # Webbplatsen använder ibland Elementor i stället för WooCommerce-standard
    # för textblock, så vi söker i hela sidtexten.
    text = normalisera_attribut(soup.get_text(" ", strip=True))

    artikelnummer = ""
    e_nummer = ""

    artikel_match = re.search(r"Artikelnummer:\s*([A-Za-z0-9\-_/]+)", text)
    if artikel_match:
        artikelnummer = artikel_match.group(1).strip()

    e_match = re.search(r"E-nummer:\s*([0-9 ]+)", text)
    if e_match:
        e_nummer = e_match.group(1).strip()

    return artikelnummer, e_nummer


def hamta_beskrivning(soup: BeautifulSoup) -> str:
    """Hämtar kort produktbeskrivning (första stycket i short description)."""
    for p in soup.select(
        ".woocommerce-product-details__short-description p, "
        ".woocommerce-product-details__short-description"
    ):
        text = normalisera_attribut(p.get_text(" ", strip=True))
        if text and "Artikelnummer:" not in text and "E-nummer:" not in text:
            return text
    return ""


def parse_spanning_fran_namn(namn: str) -> str:
    """Försöker utvinna spänning direkt ur produktnamnet, t.ex. '24V' → '24V'."""
    match = re.search(r"\b(\d{1,3}\.?\d*\s*V)\b", namn, re.IGNORECASE)
    return match.group(1).replace(" ", "").upper() if match else ""


def parse_strom_fran_namn(namn: str) -> str:
    """Försöker utvinna strömstyrka ur produktnamnet, t.ex. '10A' → '10A'."""
    match = re.search(r"\b(\d{1,3}\.?\d*\s*A)\b", namn, re.IGNORECASE)
    return match.group(1).replace(" ", "").upper() if match else ""


def hamta_bild_url(soup: BeautifulSoup) -> str:
    """Returnerar URL till produktens huvudbild (full storlek om möjligt)."""
    # 1) WooCommerce-galleriet: data-large_image har full storlek
    galleri_bild = soup.select_one(
        ".woocommerce-product-gallery__image img[data-large_image], "
        ".woocommerce-product-gallery__wrapper img[data-large_image]"
    )
    if galleri_bild:
        return galleri_bild.get("data-large_image") or galleri_bild.get("src", "")

    # 2) WordPress featured image
    wp_bild = soup.select_one("img.wp-post-image")
    if wp_bild:
        return wp_bild.get("data-large_image") or wp_bild.get("src", "")

    # 3) Open Graph-bild
    og = soup.find("meta", property="og:image")
    if og:
        return og.get("content", "")

    # 4) Första img som troligen är produktbilden
    for img in soup.find_all("img", src=True):
        src: str = img["src"]
        if "wp-content/uploads" in src and "-100x100" not in src:
            return src

    return ""


# ---------------------------------------------------------------------------
# Skrapa enskild produktsida
# ---------------------------------------------------------------------------

def hamta_produktinfo(url: str, session: requests.Session) -> dict:
    """
    Hämtar och parsar all önskad information från en produktsida.

    Returnerar en dict med fälten:
        namn, url, bild_url, produkttyp, serie,
        artikelnummer, e_nummer, beskrivning,
        utgående_spänning, strömuttag, batterikapacitet, kategorier
    """
    soup = hamta_sida(url, session)
    if not soup:
        return {
            "namn": "", "url": url, "bild_url": "", "produkttyp": "",
            "serie": "", "artikelnummer": "", "e_nummer": "",
            "beskrivning": "", "utgående_spänning": "", "strömuttag": "",
            "batterikapacitet": "", "kategorier": "",
        }

    # --- Produktnamn ---
    h1 = soup.find("h1", class_="product_title") or soup.find("h1")
    namn = normalisera_attribut(h1.get_text()) if h1 else ""

    # --- Bild ---
    bild_url = hamta_bild_url(soup)

    # --- Kategorier ---
    kat_taggar = soup.select(".posted_in a, .product_meta .posted_in a")
    if not kat_taggar:
        # Fallback: plocka ur brödsmulor
        kat_taggar = soup.select(
            ".woocommerce-breadcrumb a, nav.woocommerce-breadcrumb a"
        )
    kategorier = [normalisera_attribut(t.get_text()) for t in kat_taggar if t.get_text(strip=True)]
    # Filtrera bort "Hem" och tomma
    kategorier = [k for k in kategorier if k.lower() not in ("hem", "home", "")]

    # --- Produkttyp ---
    produkttyp = extrahera_produkttyp(kategorier) if kategorier else ""

    # --- Serienamn ---
    serie = extrahera_serie(namn, kategorier)

    # --- Artikelnummer / E-nummer / Beskrivning ---
    artikelnummer, e_nummer = hamta_artikel_och_enummer(soup)
    beskrivning = hamta_beskrivning(soup)

    # --- WooCommerce-attribut ---
    attribut = las_attribut_tabell(soup)

    utgående_spänning = hamta_fran_attribut(attribut, [
        "utgående spänning", "utgående spänning i normal drift",
        "utspänning", "output voltage", "utg. spänning",
    ])
    strömuttag = hamta_fran_attribut(attribut, [
        "max strömuttag", "maxström", "max ström",
        "output current", "max current",
    ])
    batterikapacitet = hamta_fran_attribut(attribut, [
        "batterikapacitet", "battery capacity", "kapacitet",
        "batteri kapacitet",
    ])

    # --- Fallback: parsa ur produktnamnet ---
    if not utgående_spänning:
        utgående_spänning = parse_spanning_fran_namn(namn)
    if not strömuttag:
        strömuttag = parse_strom_fran_namn(namn)

    return {
        "namn":              namn,
        "url":               url,
        "bild_url":          bild_url,
        "produkttyp":        produkttyp,
        "serie":             serie,
        "artikelnummer":     artikelnummer,
        "e_nummer":          e_nummer,
        "beskrivning":       beskrivning,
        "utgående_spänning": utgående_spänning,
        "strömuttag":        strömuttag,
        "batterikapacitet":  batterikapacitet,
        "kategorier":        " | ".join(kategorier),
    }


# ---------------------------------------------------------------------------
# Spara till CSV
# ---------------------------------------------------------------------------

FÄLT = [
    "namn",
    "url",
    "bild_url",
    "produkttyp",
    "serie",
    "artikelnummer",
    "e_nummer",
    "beskrivning",
    "utgående_spänning",
    "strömuttag",
    "batterikapacitet",
    "kategorier",
]

FÄLT_RUBRIKER = {
    "namn":              "Produktnamn",
    "url":               "URL",
    "bild_url":          "Bild URL",
    "produkttyp":        "Produkttyp",
    "serie":             "Serie",
    "artikelnummer":     "Artikelnummer",
    "e_nummer":          "E-nummer",
    "beskrivning":       "Beskrivning",
    "utgående_spänning": "Utgående spänning",
    "strömuttag":        "Max strömuttag",
    "batterikapacitet":  "Batterikapacitet",
    "kategorier":        "Kategorier",
}


def spara_csv(produkter: list[dict], filnamn: str) -> None:
    """Skriver produktlistan till en UTF-8-BOM CSV-fil (Excel-vänlig)."""
    with open(filnamn, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=FÄLT,
            extrasaction="ignore",
            delimiter=";",
        )
        # Skriv rubriker med svenska etiketter
        writer.writerow(FÄLT_RUBRIKER)
        writer.writerows(produkter)
    print(f"\n✓ Sparade {len(produkter)} produkter till '{filnamn}'")


# ---------------------------------------------------------------------------
# Skriv ut en enkel tabell i terminalen
# ---------------------------------------------------------------------------

def skriv_ut_tabell(produkter: list[dict]) -> None:
    if not produkter:
        return
    bredd = {
        "namn":              30,
        "serie":             8,
        "produkttyp":        28,
        "utgående_spänning": 18,
        "strömuttag":        12,
        "batterikapacitet":  16,
    }
    rubrik = (
        f"{'Namn':<30}  {'Serie':<8}  {'Produkttyp':<28}  "
        f"{'Utgående sp.':<18}  {'Strömuttag':<12}  {'Batterikapacitet':<16}"
    )
    print("\n" + rubrik)
    print("-" * len(rubrik))
    for p in produkter:
        def trunc(s, n): return (s[:n-1] + "…") if len(s) > n else s
        rad = (
            f"{trunc(p['namn'], 30):<30}  "
            f"{trunc(p['serie'], 8):<8}  "
            f"{trunc(p['produkttyp'], 28):<28}  "
            f"{trunc(p['utgående_spänning'], 18):<18}  "
            f"{trunc(p['strömuttag'], 12):<12}  "
            f"{trunc(p['batterikapacitet'], 16):<16}"
        )
        print(rad)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Skrapar produktinfo från milleteknik.se/butik/"
    )
    parser.add_argument(
        "--output", "-o",
        default=CSV_OUTPUT,
        help=f"CSV-filnamn att spara till (standard: {CSV_OUTPUT})",
    )
    parser.add_argument(
        "--delay", "-d",
        type=float, default=0.3,
        help="Sekunder att vänta mellan produktsidor (standard: 0.3)",
    )
    parser.add_argument(
        "--limit", "-l",
        type=int, default=0,
        help="Max antal produkter att hämta (0 = alla)",
    )
    args = parser.parse_args()

    session = skapa_session()

    # Steg 1: Samla produktlänkar
    print("── Steg 1: Hämtar produktlänkar ──")
    produkt_urls = hamta_produkt_urls(session)
    print(f"  Hittade {len(produkt_urls)} produkter\n")

    if args.limit and args.limit > 0:
        produkt_urls = produkt_urls[: args.limit]
        print(f"  (begränsad till {args.limit} produkter)\n")

    # Steg 2: Hämta info för varje produkt
    print("── Steg 2: Hämtar produktinformation ──")
    alla_produkter: list[dict] = []
    for i, url in enumerate(produkt_urls, 1):
        print(f"  [{i:>{len(str(len(produkt_urls)))}}/{len(produkt_urls)}] {url}")
        info = hamta_produktinfo(url, session)
        alla_produkter.append(info)
        time.sleep(args.delay)

    # Steg 3: Visa och spara
    skriv_ut_tabell(alla_produkter)
    spara_csv(alla_produkter, args.output)


if __name__ == "__main__":
    main()
