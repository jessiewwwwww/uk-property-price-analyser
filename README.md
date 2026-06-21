# UK Property Price & Energy Certificate Lookup

A command-line Python script that pulls together sold price history and energy performance data for any UK postcode, using two open government data sources — no API keys required.

## What it does

1. **Prompts for a postcode and property type** (detached, semi-detached, terraced, flat, or all)
2. **Fetches sold price history** from the [HM Land Registry Price Paid Data](https://landregistry.data.gov.uk/app/ppd/) via its SPARQL endpoint
3. **Fetches Energy Performance Certificates** for the same postcode from the [Find an Energy Certificate](https://find-energy-certificate.service.gov.uk/) service
4. **Looks up the total floor area** for each property in the filtered results from its individual EPC page
5. **Calculates price per square metre** for every transaction
6. **Saves three CSV files:**
   - `sold_prices_<POSTCODE>.csv` — full sold price history
   - `sold_prices_<POSTCODE>_last10years.csv` — last 10 years only, with floor area and price/m²
   - `sold_prices_<POSTCODE>_last10years_combined.csv` — created if you request more data (see below)

7. **Asks if you have enough data.** If not, it automatically finds up to 10 nearby postcodes using [postcodes.io](https://postcodes.io/), runs the full pipeline for each, and merges everything into a single combined CSV.

## Output columns

| Column | Description |
|---|---|
| `date` | Transaction date |
| `price` | Sale price (£) |
| `address` | Property address |
| `town` | Town or city |
| `postcode` | Postcode |
| `property_type` | Detached / Semi-Detached / Terraced / Flat/Maisonette / Other |
| `total_floor_area` | From the EPC certificate (e.g. `104 square metres`) |
| `price_per_sqm` | Sale price ÷ floor area (£/m²) |

## Requirements

Python 3.10+ — no third-party packages needed. All network requests use the standard library (`urllib`).

## Usage

```bash
python3 sold_prices.py
```

The script will prompt you interactively:

```
=== UK Land Registry Sold Prices ===

Enter postcode (e.g. OX3 0JA): SW1A 1AA

Select property type:
  0. All types
  1. Detached
  2. Semi-Detached
  3. Terraced
  4. Flat/Maisonette
  5. Other
Enter number (0-5): 0

Fetching data, please wait...
Done. Files saved:
  sold_prices_SW1A_1AA.csv
  sold_prices_SW1A_1AA_last10years.csv

Do you have enough data to work with? (yes/no): no

Fetching nearby postcodes...
Found 9 nearby postcodes: ...
Fetching data for each, please wait...
  ...
Combined file saved: sold_prices_SW1A_1AA_last10years_combined.csv (134 records total)
All done!
```

## Data sources

| Source | Data | Licence |
|---|---|---|
| [HM Land Registry](https://landregistry.data.gov.uk/) | Sold prices | Open Government Licence v3.0 |
| [MHCLG / Find an Energy Certificate](https://find-energy-certificate.service.gov.uk/) | EPC ratings and floor areas | Open Government Licence v3.0 |
| [postcodes.io](https://postcodes.io/) | Nearby postcode lookup | MIT |
