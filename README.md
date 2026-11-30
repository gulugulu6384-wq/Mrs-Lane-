# MRS Lane Finder

A local web app for searching DSV road lanes and TNT Global per con lanes, with separate monthly workbook snapshots.

## Start

Install the TNT `.xlsb` reader once, then run from this folder with Python 3.10 or newer:

```powershell
py -m pip install -r requirements.txt
py server.py
```

Open `http://127.0.0.1:8000` on this computer. The server listens on all network interfaces by default, so other devices on the same network can open `http://<this-computer-ip>:8000`. On Windows, find the computer's IPv4 address with `ipconfig`. If Windows Firewall prompts, allow Python on private networks.

The app has no sign-in, so anyone who can reach that address can view and change its data. Keep it on a trusted network; this setup does not make it publicly accessible over the internet. You can override the bind address and port with the `HOST` and `PORT` environment variables.

## Monthly lane files

Use the TNT, DHL, DSV, Maersk AIR, and Maersk Sea tabs to switch between the separate lane pages. For DSV, choose a month and upload that month's `.xlsx` workbook. It must have a `Lane Details` sheet with headers on row 4; the `LIST` sheet supports postcode-to-zone fallback matches. DSV files are saved under `data/monthly/YYYY-MM/`.

For TNT, choose a month and upload the `.xlsb` workbook containing the `2026 Global per con` sheet. TNT files are saved independently under `data/monthly/TNT/YYYY-MM/`. The TNT page searches country-to-country lanes by Cost Sensitive or Time Sensitive service. Re-uploading for the same source and month replaces that month's upload after confirmation.

For DHL, upload the `.xlsx` calculator workbook containing `DHL Courier International` and `FUEL` sheets. DHL lanes are saved under `data/monthly/DHL/YYYY-MM/` and searched by country and service. Edit the weekly regional fuel percentages in the panel shown on the DHL tab; every DHL quote uses the highest saved percentage across all regions, and ignores the workbook's fuel percentage. Changes take effect after saving. TNT and DSV continue to use their own workbook pricing.

For Maersk AIR, upload the `.xlsb` workbook containing the `AIR Rate` sheet. For Maersk Sea, upload the Ocean `.xlsb` rate card containing `Ocean` and `List` sheets. The Maersk Sea tab supports LCL chargeable-CBM quotes and FCL container quotes, including routes that connect through matching port codes. Choose the FCL equipment type. The calculator uses the workbook's base charges, which include the first 10 customs lines; it does not assume or add extra customs lines. Maersk workbooks are saved independently under `data/monthly/MAERSK_AIR/YYYY-MM/` and `data/monthly/MAERSK_OCEAN/YYYY-MM/`; the supplied Maersk Ocean workbook is preloaded for 2026-10.

The monthly data-source panel can be slid away with the header toggle; the route search then uses the full workspace width. Currency Calc supports the currencies supplied by ExchangeRate-API and shows three pairs at once: USD → INR, USD → JPY, and USD → INR. One amount (initially 1) applies to all three pairs. Select **Save** to store the amount and pair choices in this browser; unsaved edits do not replace the saved settings. Rates update daily, not continuously; an unavailable rate is reported instead of replaced with an estimate.

Use **Theme**, beside **Report** in the header, to preview Light, Dark, Ocean, Forest, Lavender, Graystyle, or Eye-safe display colors. Select **Save appearance** to keep the chosen theme in this browser.

## Zone Finder

Open Zone Finder from the header to use independent From and To postal lookups. Enter a two-letter country code and ZIP / PIN code in either card; results update as both values are entered and show matching zone IDs, the searched country and postal code, and whether an existing power zone is present. Use the swap control to exchange the two lookups, or copy a zone ID with its copy icon for use in Zone ID search. Each card's refresh button clears only that card's inputs and result. If there is no matching postal range, the result says “no result found.” Postal codes are looked up against the workbook's inclusive `PCODE_From`–`PCODE_To` ranges.

The permanent workbook is `data/zone-finder/ActiveZone2Postal_V3.xlsx`; it is not part of the monthly upload flow. A local SQLite search index is built on first use and regenerated if the workbook is replaced.

Update the regional fuel percentages in the left panel each week and save them for the selected week. Rates are stored locally in `data/fuel-rates.json`; the initial values match the supplied rate table.

DSV, Maersk AIR, and Maersk Sea open in ZIP / postcode search mode by default. Zone ID search is the second mode option; enter or select a From Zone / To Zone pair, and country/postcode fields are not needed for that search. Use the adjacent swap control to exchange zone IDs. Zone suggestions come from the selected workbook, and matched lane IDs are priced using shipment inputs. DSV uses loading meters, Maersk AIR uses weight and volume, and Maersk Sea uses the selected LCL/FCL service and equipment. Results show one lane by default; use **Show all lanes** to expand the matches. Inactive DSV lanes are hidden unless **Include inactive lanes** is selected. Each carrier tab shows its latest calculation only; **Compare** uses the latest result from each carrier.

The server stores lane rates on this computer. Do not expose it directly to the public internet.