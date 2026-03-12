#!/usr/bin/env python3
"""
Jämför antagningspoäng för gymnasieprogram på valfri ort.

Hämtar data från gymnasium.se och skriver ut en sorterad tabell så att
du enkelt kan se vilka skolor som har höga eller låga antagningspoäng.

Användning:
  py antagning.py "Naturvetenskapsprogrammet"
  py antagning.py "Naturvetenskapsprogrammet" --plats Stockholm
  py antagning.py "Ekonomiprogrammet" --plats Malmö --sort school

Beroenden:
  pip install requests beautifulsoup4 lxml
"""

import argparse
import re
import time
import unicodedata

import requests
from bs4 import BeautifulSoup


# Bas-URL till gymnasium.se
BASE = "https://www.gymnasium.se"

# User-Agent skickas med i varje HTTP-förfrågan så att servern inte blockerar oss
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Hjälpfunktioner för textnormalisering
# ---------------------------------------------------------------------------

def normalisera(text: str) -> str:
    """Ersätter flera mellanslag/radbrytningar med ett enda mellanslag."""
    return re.sub(r"\s+", " ", text).strip()


def till_slug(text: str) -> str:
    """
    Omvandlar en sträng till ett URL-vänligt format (slug).
    Exempel: "Göteborg" → "goteborg", "Naturvetenskapsprogrammet" → "naturvetenskapsprogrammet"
    """
    # Ta bort accenter (å→a, ä→a, ö→o etc.) och gör lowercase
    text = normalisera(text)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(tecken for tecken in text if not unicodedata.combining(tecken))
    text = text.casefold()
    # Ersätt mellanslag med bindestreck och ta bort otillåtna tecken
    text = text.replace(" ", "-")
    text = re.sub(r"[^a-z0-9\-]", "", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text


def samma_text(a: str, b: str) -> bool:
    """Jämför två strängar utan hänsyn till versaler, accenter eller extra mellanslag."""
    return till_slug(a) == till_slug(b)


# ---------------------------------------------------------------------------
# Scraping
# ---------------------------------------------------------------------------

def hamta_sокresultat(program_slug: str, plats_slug: str, session: requests.Session) -> list[dict]:
    """
    Hämtar alla sökresultat från gymnasium.se för ett program på en given ort.

    Sökresultatsidan innehåller kort (serp-item) med skolnamn, inriktning,
    antagningspoäng och länk. Vi går igenom alla sidor tills det inte finns fler.

    Returnerar en lista med dicts:
        {
            "skola":      skolans namn,
            "inriktning": programmets inriktning,
            "poang":      antagningspoäng som sträng (t.ex. "287.5") eller "",
            "stad":       ort,
            "url":        länk till programsidan,
        }
    """
    resultat = []
    sedda_id = set()  # håller koll på dubbletter via data-id
    sida = 1

    while True:
        # Bygg URL för aktuell söksida, t.ex. /sok/naturvetenskapsprogrammet-goteborg?page=1
        url = f"{BASE}/sok/{program_slug}-{plats_slug}?page={sida}"

        try:
            svar = session.get(url, timeout=30)
        except Exception as fel:
            print(f"Nätverksfel vid sida {sida}: {fel}")
            break

        # Avbryt om sidan inte finns
        if svar.status_code != 200:
            break

        soup = BeautifulSoup(svar.text, "lxml")

        # Varje sökresultat ligger i en div med klassen "serp-item"
        kort = soup.find_all("div", class_="serp-item")
        if not kort:
            break  # inga fler resultat

        nya_pa_sidan = 0
        for kort_element in kort:
            # Undvik dubletter med hjälp av data-id-attributet
            kort_id = kort_element.get("data-id", "")
            if kort_id in sedda_id:
                continue
            sedda_id.add(kort_id)
            nya_pa_sidan += 1

            # --- Hämta inriktningsnamn (t.ex. "Naturvetenskapsprogrammet, Naturvetenskap") ---
            titel_tagg = kort_element.find("h2", class_="serp-list_title")
            inriktning = normalisera(titel_tagg.get_text()) if titel_tagg else ""

            # --- Hämta skolnamn ---
            # Skolnamnet är den första textnoden i div.serp-list_subtitle (inte spann-barnen)
            subtitle = kort_element.find("div", class_="serp-list_subtitle")
            skola = ""
            if subtitle:
                textnoder = [t.strip() for t in subtitle.find_all(string=True, recursive=False) if t.strip()]
                skola = textnoder[0] if textnoder else normalisera(subtitle.get_text())

            # --- Hämta ort ---
            ort_li = kort_element.find("li", class_="serp-list__flag-place")
            stad = ""
            if ort_li:
                ort_span = ort_li.find("span")
                stad = normalisera(ort_span.get_text()) if ort_span else ""

            # --- Hämta antagningspoäng ---
            # Poängen ligger i li.serp-list__flag-admissionpoints, t.ex. "Antagningspoäng: 287,5"
            poang = ""
            poang_li = kort_element.find("li", class_="serp-list__flag-admissionpoints")
            if poang_li:
                poang_span = poang_li.find("span")
                if poang_span:
                    råtext = poang_span.get_text(strip=True)
                    # Plocka ut siffran i slutet, t.ex. "287,5" → "287.5"
                    match = re.search(r"(\d{2,4}(?:[.,]\d)?)\s*$", råtext)
                    if match:
                        poang = match.group(1).replace(",", ".")

            # --- Hämta länk till programsidan ---
            länk_tagg = kort_element.find("a", class_="serp-list_link")
            href = länk_tagg.get("href", "") if länk_tagg else ""
            full_url = BASE + href if href.startswith("/") else href

            resultat.append({
                "skola":      skola,
                "inriktning": inriktning,
                "poang":      poang,
                "stad":       stad,
                "url":        full_url,
            })

        # Kolla om det finns en länk till nästa sida i pagineringen.
        # Sidan använder div.core-pager-item (inte standard .pagination .next).
        # Det enklaste sättet är att leta efter en <a> som pekar på nästa sidnummer.
        nasta_url = f"/sok/{program_slug}-{plats_slug}?page={sida + 1}"
        nasta = soup.find("a", href=nasta_url)
        if not nasta:
            break  # ingen länk till nästa sida → vi är klara

        sida += 1
        time.sleep(0.3)  # kort paus för att inte belasta servern

    return resultat


def ta_bort_dubbletter(resultat: list[dict]) -> list[dict]:
    """
    Tar bort poster där skola + inriktning + poäng är exakt samma.
    Behövs eftersom sökresultat ibland visas på flera sidor.
    """
    sedda = set()
    unika = []
    for r in resultat:
        nyckel = (till_slug(r["skola"]), till_slug(r["inriktning"]), r["poang"])
        if nyckel not in sedda:
            sedda.add(nyckel)
            unika.append(r)
    return unika


def filtrera_orelaterade(resultat: list[dict], program_namn: str) -> list[dict]:
    """
    Tar bort inriktningar som är 'Särskild variant' av ett orelaterat ämne.
    Exempel: 'Musik - Särskild variant' och 'Bild & form - Särskild variant'
    ska filtreras bort när man söker Naturvetenskapsprogrammet.

    Logik: om inriktningen innehåller 'Särskild variant' men INTE nyckelordet
    från programnamnet → filtrera bort den.
    """
    # Ta ut kärnordet ur programnamnet, t.ex. "Naturvetenskapsprogrammet" → "naturvetenskap"
    nyckelord = till_slug(program_namn).replace("programmet", "").replace("program", "").strip("-")

    filtrerade = []
    for r in resultat:
        # Ta bort programnamnet från inriktningsfältet för att isolera varianten
        inriktning_ren = re.sub(
            rf"^{re.escape(program_namn)},?\s*", "", r["inriktning"], flags=re.I
        ).strip()

        # Kontrollera om varianten är en "Särskild variant" av ett annat ämne
        if "särskild variant" in inriktning_ren.lower():
            if nyckelord and nyckelord not in till_slug(inriktning_ren):
                continue  # Hoppa över – orelaterat ämne med Särskild variant

        filtrerade.append(r)
    return filtrerade


def skriv_ut_tabell(resultat: list[dict], program_namn: str, sortering: str) -> None:
    """
    Skriver ut resultaten som en formatterad tabell i terminalen.
    Delar upp i "med poäng" och "utan poäng".
    """
    # Dela upp i med och utan poäng
    med_poang    = [r for r in resultat if r["poang"]]
    utan_poang   = [r for r in resultat if not r["poang"]]

    # Sortera efter poäng (högst först) eller skolnamn (A–Ö)
    if sortering == "points":
        med_poang.sort(key=lambda r: float(r["poang"]), reverse=True)
    else:
        med_poang.sort(key=lambda r: r["skola"].lower())
        utan_poang.sort(key=lambda r: r["skola"].lower())

    print(f"\nHittade {len(resultat)} program ({len(med_poang)} med antagningspoäng)\n")
    print(f"{'Skola':<40} {'Inriktning':<45} {'Poäng':>7}")
    print("-" * 94)

    for r in med_poang:
        skola = r["skola"][:39]
        # Ta bort programnamnet från inriktningen för renare visning
        # t.ex. "Naturvetenskapsprogrammet, Naturvetenskap" → "Naturvetenskap"
        inriktning = re.sub(rf"^{re.escape(program_namn)},?\s*", "", r["inriktning"], flags=re.I).strip()
        print(f"{skola:<40} {inriktning[:44]:<45} {r['poang']:>7}")

    if utan_poang:
        print("\n--- Saknar publicerad antagningspoäng ---")
        for r in utan_poang:
            skola = r["skola"][:39]
            inriktning = re.sub(rf"^{re.escape(program_namn)},?\s*", "", r["inriktning"], flags=re.I).strip()
            print(f"{skola:<40} {inriktning[:44]}")


# ---------------------------------------------------------------------------
# Startpunkt
# ---------------------------------------------------------------------------

def main() -> None:
    # Definiera kommandoradsargument
    parser = argparse.ArgumentParser(
        description="Jämför antagningspoäng för ett gymnasieprogram på valfri ort."
    )
    parser.add_argument("program",
                        help="Programnamn, t.ex. Naturvetenskapsprogrammet")
    parser.add_argument("--plats", default="Göteborg",
                        help="Ort att söka i (default: Göteborg)")
    parser.add_argument("--sort", choices=["points", "school"], default="points",
                        help="Sortera på poäng (default) eller skolnamn")
    args = parser.parse_args()

    program_namn  = normalisera(args.program)
    program_slug  = till_slug(program_namn)
    plats_namn    = normalisera(args.plats)
    plats_slug    = till_slug(plats_namn)

    # Skapa en HTTP-session som återanvänder anslutningen (snabbare)
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    print(f"Söker: {program_namn} i {plats_namn}...")

    resultat = hamta_sокresultat(program_slug, plats_slug, session)

    if not resultat:
        print("Inga resultat hittades. Kontrollera stavningen.")
        print(f"URL som provades: {BASE}/sok/{program_slug}-{plats_slug}")
        return

    resultat = ta_bort_dubbletter(resultat)
    resultat = filtrera_orelaterade(resultat, program_namn)
    skriv_ut_tabell(resultat, program_namn, args.sort)


if __name__ == "__main__":
    main()

