#!/usr/bin/env python3
"""Search UK Land Registry sold prices by postcode."""

import csv
import datetime
import ssl
import urllib.parse
import urllib.request
import json
import re
from html.parser import HTMLParser
from pathlib import Path

# The Land Registry site uses a self-signed cert chain; disable verification for this trusted gov endpoint.
_SSL_CONTEXT = ssl.create_default_context()
_SSL_CONTEXT.check_hostname = False
_SSL_CONTEXT.verify_mode = ssl.CERT_NONE


SPARQL_ENDPOINT = "https://landregistry.data.gov.uk/landregistry/query"

PROPERTY_TYPES = {
    "1": ("Detached",        "http://landregistry.data.gov.uk/def/common/detached"),
    "2": ("Semi-Detached",   "http://landregistry.data.gov.uk/def/common/semi-detached"),
    "3": ("Terraced",        "http://landregistry.data.gov.uk/def/common/terraced"),
    "4": ("Flat/Maisonette", "http://landregistry.data.gov.uk/def/common/flat-maisonette"),
    "5": ("Other",           "http://landregistry.data.gov.uk/def/common/otherPropertyType"),
}

PROPERTY_TYPE_LABELS = {uri: label for _, (label, uri) in PROPERTY_TYPES.items()}

QUERY_TEMPLATE = """
PREFIX lrppi: <http://landregistry.data.gov.uk/def/ppi/>
PREFIX lrcommon: <http://landregistry.data.gov.uk/def/common/>

SELECT ?paon ?saon ?street ?town ?postcode ?amount ?date ?propertyType
WHERE {{
  ?transaction lrppi:propertyAddress ?addr ;
               lrppi:pricePaid ?amount ;
               lrppi:transactionDate ?date .
  ?addr lrcommon:postcode "{postcode}" .
  {property_type_filter}
  OPTIONAL {{ ?addr lrcommon:paon ?paon }}
  OPTIONAL {{ ?addr lrcommon:saon ?saon }}
  OPTIONAL {{ ?addr lrcommon:street ?street }}
  OPTIONAL {{ ?addr lrcommon:town ?town }}
  OPTIONAL {{ ?transaction lrppi:propertyType ?propertyType }}
}}
ORDER BY DESC(?date)
LIMIT {limit}
"""


def fetch_sold_prices(postcode: str, property_type_uri: str = "", limit: int = 100) -> list[dict]:
    if property_type_uri:
        property_type_filter = f"?transaction lrppi:propertyType <{property_type_uri}> ."
    else:
        property_type_filter = ""

    query = QUERY_TEMPLATE.format(
        postcode=postcode.upper(),
        property_type_filter=property_type_filter,
        limit=limit,
    )
    params = urllib.parse.urlencode({"output": "json", "query": query})
    url = f"{SPARQL_ENDPOINT}?{params}"

    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, context=_SSL_CONTEXT) as response:
        data = json.loads(response.read())

    results = []
    for binding in data["results"]["bindings"]:
        def val(key):
            return binding[key]["value"] if key in binding else ""

        property_type_uri = val("propertyType")
        property_type = PROPERTY_TYPE_LABELS.get(property_type_uri, property_type_uri.split("/")[-1] if property_type_uri else "")

        address_parts = [val("saon"), val("paon"), val("street")]
        address = ", ".join(p for p in address_parts if p)

        results.append({
            "date": val("date"),
            "price": int(val("amount")) if val("amount") else 0,
            "address": address,
            "town": val("town"),
            "postcode": val("postcode") or postcode.upper(),
            "property_type": property_type,
        })

    return results




def prompt_postcode() -> str:
    while True:
        postcode = input("Enter postcode (e.g. OX3 0JA): ").strip()
        if postcode:
            return postcode
        print("Postcode cannot be empty. Please try again.")


def prompt_property_type() -> str:
    print("\nSelect property type:")
    print("  0. All types")
    for key, (label, _) in PROPERTY_TYPES.items():
        print(f"  {key}. {label}")

    while True:
        choice = input("Enter number (0-5): ").strip()
        if choice == "0":
            return ""
        if choice in PROPERTY_TYPES:
            return PROPERTY_TYPES[choice][1]
        print("Invalid choice. Please enter a number between 0 and 5.")


EPC_BASE_URL = "https://find-energy-certificate.service.gov.uk"
EPC_SEARCH_URL = f"{EPC_BASE_URL}/find-a-certificate/search-by-postcode"


class _EpcTableParser(HTMLParser):
    """Extracts rows from the epb-search-results table."""

    def __init__(self):
        super().__init__()
        self._in_table = False
        self._in_tbody = False
        self._in_row = False
        self._in_cell = False
        self._cell_tag = None
        self._current_row = {}
        self._col = 0
        self._href = None
        self._buf = ""
        self.results = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and "epb-search-results" in attrs.get("class", ""):
            self._in_table = True
        if not self._in_table:
            return
        if tag == "tbody":
            self._in_tbody = True
        if tag == "tr" and self._in_tbody:
            self._in_row = True
            self._col = 0
            self._current_row = {}
        if tag in ("th", "td") and self._in_row:
            self._in_cell = True
            self._cell_tag = tag
            self._buf = ""
        if tag == "a" and self._in_cell:
            self._href = attrs.get("href", "")

    def handle_endtag(self, tag):
        if not self._in_table:
            return
        if tag in ("th", "td") and self._in_cell:
            text = re.sub(r"\s+", " ", self._buf).strip()
            if self._col == 0:
                self._current_row["address"] = text
                self._current_row["certificate_url"] = (
                    EPC_BASE_URL + self._href if self._href else ""
                )
            elif self._col == 1:
                self._current_row["energy_rating"] = text
            elif self._col == 2:
                # Strip "Expired" tag text, keep only the date
                date_match = re.search(r"\d{1,2} \w+ \d{4}", text)
                self._current_row["valid_until"] = date_match.group(0) if date_match else text
                expired_match = re.search(r"Expired", text)
                self._current_row["expired"] = "Yes" if expired_match else "No"
            self._col += 1
            self._in_cell = False
            self._href = None
            self._buf = ""
        if tag == "tr" and self._in_row:
            if self._current_row.get("address"):
                self.results.append(self._current_row)
            self._in_row = False
        if tag == "tbody":
            self._in_tbody = False
        if tag == "table":
            self._in_table = False

    def handle_data(self, data):
        if self._in_cell:
            self._buf += data


def fetch_floor_area(certificate_url: str) -> str:
    """Fetch the Total floor area from a single EPC certificate page."""
    req = urllib.request.Request(certificate_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, context=_SSL_CONTEXT) as response:
        html = response.read().decode("utf-8")
    m = re.search(
        r'Total floor area</dt>\s*<dd[^>]*>\s*([^<]+)', html, re.IGNORECASE
    )
    return m.group(1).strip() if m else ""


def find_epc_for_house(epc_results: list[dict], house_number: str) -> dict | None:
    """Find the EPC record whose address starts with the given house number."""
    needle = house_number.strip().upper()
    for r in epc_results:
        # Address begins with the house number (e.g. "302 " or "302,")
        addr = r["address"].upper().lstrip()
        if re.match(rf'^{re.escape(needle)}[\s,]', addr):
            return r
    return None


def fetch_epc_certificates(postcode: str) -> list[dict]:
    params = urllib.parse.urlencode({
        "postcode": postcode.upper(),
        "property_type": "domestic",
        "lang": "en",
    })
    url = f"{EPC_SEARCH_URL}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, context=_SSL_CONTEXT) as response:
        html = response.read().decode("utf-8")

    parser = _EpcTableParser()
    parser.feed(html)
    return parser.results



CSV_FIELDS = ["date", "price", "address", "town", "postcode", "property_type"]
EPC_CSV_FIELDS = ["address", "energy_rating", "valid_until", "expired", "certificate_url"]


def save_csv(results: list[dict], path: Path, fieldnames: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(results)


def filter_recent_10_years(results: list[dict]) -> list[dict]:
    cutoff = (datetime.date.today() - datetime.timedelta(days=365 * 10)).isoformat()
    return [r for r in results if r["date"] >= cutoff]


POSTCODES_IO = "https://api.postcodes.io/postcodes"


def fetch_nearby_postcodes(postcode: str, radius: int = 800, limit: int = 10) -> list[str]:
    """Return nearby postcodes within radius metres, excluding the original."""
    params = urllib.parse.urlencode({"limit": limit, "radius": radius})
    url = f"{POSTCODES_IO}/{urllib.parse.quote(postcode)}/nearest?{params}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, context=_SSL_CONTEXT) as response:
        data = json.loads(response.read())
    if data.get("status") != 200 or not data.get("result"):
        return []
    return [r["postcode"] for r in data["result"] if r["postcode"].upper() != postcode.upper()]


def _extract_house_num(address: str) -> str | None:
    tokens = re.split(r'[\s,]+', address.strip().upper())
    for tok in tokens:
        if re.search(r'\d', tok):
            return tok
    return tokens[0] if tokens else None


def run_pipeline(postcode: str, property_type_uri: str, save_files: bool = True) -> tuple[list[str], list[dict]]:
    """Run the full data pipeline for one postcode.
    Returns (list of saved file paths, annotated filtered rows).
    When save_files=False, only the annotated rows are returned and nothing is written to disk.
    """
    results = fetch_sold_prices(postcode, property_type_uri)
    if not results:
        return [], []

    safe_postcode = postcode.replace(" ", "_").upper()
    saved = []

    if save_files:
        save_csv(results, Path(f"sold_prices_{safe_postcode}.csv"), CSV_FIELDS)
        saved.append(f"sold_prices_{safe_postcode}.csv")

    recent = filter_recent_10_years(results)
    epc_results = fetch_epc_certificates(postcode)

    unique_houses = {}
    if recent and epc_results:
        for row in recent:
            h = _extract_house_num(row["address"])
            if h:
                unique_houses.setdefault(h, None)
        for house_num in unique_houses:
            epc_match = find_epc_for_house(epc_results, house_num)
            if epc_match:
                floor_area = fetch_floor_area(epc_match["certificate_url"])
                area_m = re.search(r'[\d.]+', floor_area)
                unique_houses[house_num] = float(area_m.group()) if area_m else None

    updated = []
    for row in recent:
        r = dict(row)
        area_m2 = unique_houses.get(_extract_house_num(row["address"]))
        if area_m2:
            r["total_floor_area"] = f"{area_m2:.0f} square metres"
            r["price_per_sqm"] = round(r["price"] / area_m2)
        else:
            r["total_floor_area"] = ""
            r["price_per_sqm"] = ""
        updated.append(r)

    if save_files:
        save_csv(updated, Path(f"sold_prices_{safe_postcode}_last10years.csv"),
                 CSV_FIELDS + ["total_floor_area", "price_per_sqm"])
        saved.append(f"sold_prices_{safe_postcode}_last10years.csv")

    return saved, updated


def main():
    print("=== UK Land Registry Sold Prices ===\n")
    postcode = prompt_postcode()
    property_type_uri = prompt_property_type()

    print("Fetching data, please wait...")
    saved, original_rows = run_pipeline(postcode, property_type_uri)

    if not saved:
        print("No sold prices found. Exiting.")
        return

    print("Done. Files saved:")
    for f in saved:
        print(f"  {f}")

    answer = input("\nDo you have enough data to work with? (yes/no): ").strip().lower()
    if answer in ("yes", "y"):
        print("Great! Good luck with your research.")
        return

    # Fetch nearby postcodes and run the pipeline for each
    print("\nFetching nearby postcodes...")
    nearby = fetch_nearby_postcodes(postcode)
    if not nearby:
        print("No nearby postcodes found.")
        return

    print(f"Found {len(nearby)} nearby postcodes: {', '.join(nearby)}")
    print("Fetching data for each, please wait...")

    all_rows = list(original_rows)
    for pc in nearby:
        _, pc_rows = run_pipeline(pc, property_type_uri, save_files=False)
        if pc_rows:
            print(f"  {pc}: {len(pc_rows)} records found")
            all_rows.extend(pc_rows)
        else:
            print(f"  {pc}: no sold prices found")

    # Save combined CSV
    safe_postcode = postcode.replace(" ", "_").upper()
    combined_path = Path(f"sold_prices_{safe_postcode}_last10years_combined.csv")
    save_csv(all_rows, combined_path, CSV_FIELDS + ["total_floor_area", "price_per_sqm"])
    print(f"\nCombined file saved: {combined_path} ({len(all_rows)} records total)")
    print("All done!")


if __name__ == "__main__":
    main()
