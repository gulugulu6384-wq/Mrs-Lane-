from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import zipfile
from bisect import bisect_left
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import urlopen
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parent
MONTHLY_DIR = ROOT / "data" / "monthly"
FUEL_RATES_PATH = ROOT / "data" / "fuel-rates.json"
ZONE_FINDER_DIR = ROOT / "data" / "zone-finder"
ZONE_FINDER_WORKBOOK_PATH = ZONE_FINDER_DIR / "ActiveZone2Postal_V3.xlsx"
ZONE_FINDER_DATABASE_PATH = ZONE_FINDER_DIR / "zone-finder.sqlite3"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SOURCES = {"DSV", "TNT", "DHL", "MAERSK_AIR", "MAERSK_OCEAN"}
MAERSK_FCL_EQUIPMENT_TYPES = ("20OT", "20DC", "20FR", "20HC", "40DC", "40OT", "40HC", "40FR", "45HC")
CURRENCY_RATES_URL = "https://open.er-api.com/v6/latest/USD"
CURRENCY_RATES_CACHE: dict[str, Any] | None = None
CURRENCY_RATES_CACHE_EXPIRES = 0.0
CURRENCY_RATES_CACHE_LOCK = threading.Lock()
ZONE_FINDER_DATABASE_LOCK = threading.Lock()
FUEL_RATE_DEFAULTS = {
    "ap_eu_mena_ssa": 45.0,
    "us_export": 34.0,
    "us_import": 37.75,
    "mx_latam": 34.0,
    "ca": 34.0,
    "eu": 37.0,
    "mena": 48.5,
}
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class WorkbookError(ValueError):
    pass


def _column_index(reference: str) -> int:
    column = 0
    for character in re.match(r"[A-Z]+", reference).group():
        column = column * 26 + ord(character) - ord("A") + 1
    return column


def _style_formats(archive: zipfile.ZipFile) -> list[str]:
    if "xl/styles.xml" not in archive.namelist():
        return []
    styles = ET.fromstring(archive.read("xl/styles.xml"))
    formats = {
        int(item.attrib["numFmtId"]): item.attrib["formatCode"]
        for item in styles.findall(f"{{{MAIN_NS}}}numFmts/{{{MAIN_NS}}}numFmt")
    }
    cell_formats = styles.find(f"{{{MAIN_NS}}}cellXfs")
    if cell_formats is None:
        return []
    return [formats.get(int(item.attrib.get("numFmtId", "0")), "") for item in cell_formats]


def _cell_value(cell: ET.Element, shared: list[str], style_formats: list[str]) -> str:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(item.text or "" for item in cell.iter(f"{{{MAIN_NS}}}t"))
    value = cell.find(f"{{{MAIN_NS}}}v")
    if value is None or value.text is None:
        return ""
    if cell_type == "s":
        return shared[int(value.text)]
    if cell_type == "b":
        return "TRUE" if value.text == "1" else "FALSE"
    style_index = int(cell.attrib.get("s", "0"))
    number_format = style_formats[style_index] if style_index < len(style_formats) else ""
    zero_format = number_format.split(";", 1)[0]
    if re.fullmatch(r"0+", zero_format) and re.fullmatch(r"\d+", value.text):
        return value.text.zfill(len(zero_format))
    return value.text


def _zone_finder_sheet_target(archive: zipfile.ZipFile) -> str:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    relation_targets = {
        relation.attrib["Id"]: relation.attrib["Target"]
        for relation in relationships.findall("{*}Relationship")
    }
    for sheet in workbook.findall(f".//{{{MAIN_NS}}}sheet"):
        if _normalized(sheet.attrib.get("name", "")) != _normalized("Active Zones"):
            continue
        relationship_id = sheet.attrib.get(f"{{{REL_NS}}}id")
        target = relation_targets.get(relationship_id or "")
        if target:
            target = target.lstrip("/")
            return target if target.startswith("xl/") else f"xl/{target}"
    raise WorkbookError('The permanent zone workbook must include an "Active Zones" sheet.')


def _zone_finder_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    shared: list[str] = []
    root = None
    with archive.open("xl/sharedStrings.xml") as source:
        for event, element in ET.iterparse(source, events=("start", "end")):
            if event == "start" and root is None:
                root = element
            elif event == "end" and element.tag == f"{{{MAIN_NS}}}si":
                shared.append(
                    "".join(item.text or "" for item in element.iter(f"{{{MAIN_NS}}}t"))
                )
                element.clear()
                if root is not None:
                    root.clear()
    return shared


def _iter_zone_finder_records(archive: zipfile.ZipFile):
    shared = _zone_finder_shared_strings(archive)
    sheet_target = _zone_finder_sheet_target(archive)
    sheet_data = None
    with archive.open(sheet_target) as source:
        for event, element in ET.iterparse(source, events=("start", "end")):
            if event == "start" and element.tag == f"{{{MAIN_NS}}}sheetData":
                sheet_data = element
            elif event == "end" and element.tag == f"{{{MAIN_NS}}}row":
                row_number = int(element.attrib.get("r", "0"))
                if row_number > 2:
                    values: dict[int, str] = {}
                    for cell in element.findall(f"{{{MAIN_NS}}}c"):
                        column = _column_index(cell.attrib["r"])
                        if column <= 8:
                            values[column] = _cell_value(cell, shared, [])
                    country = values.get(5, "").strip().upper()
                    postal_from = values.get(6, "").strip().upper()
                    postal_to = values.get(7, "").strip().upper()
                    if country and postal_from and postal_to:
                        yield (
                            row_number,
                            country,
                            postal_from,
                            postal_to,
                            values.get(1, ""),
                            values.get(2, ""),
                            values.get(3, ""),
                            values.get(4, ""),
                            values.get(8, ""),
                        )
                element.clear()
                if sheet_data is not None:
                    sheet_data.clear()


def _build_zone_finder_database() -> None:
    if not ZONE_FINDER_WORKBOOK_PATH.is_file():
        raise FileNotFoundError("The permanent Active Zone workbook is missing.")
    ZONE_FINDER_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = ZONE_FINDER_DATABASE_PATH.with_name(
        f"{ZONE_FINDER_DATABASE_PATH.name}.tmp"
    )
    if temporary_path.exists():
        temporary_path.unlink()
    try:
        with zipfile.ZipFile(ZONE_FINDER_WORKBOOK_PATH) as archive:
            connection = sqlite3.connect(temporary_path)
            try:
                connection.execute("PRAGMA journal_mode = OFF")
                connection.execute("PRAGMA synchronous = OFF")
                connection.execute(
                    """CREATE TABLE zone_postcodes (
                        source_row INTEGER PRIMARY KEY,
                        country TEXT NOT NULL,
                        postal_from TEXT NOT NULL,
                        postal_to TEXT NOT NULL,
                        active_zone TEXT NOT NULL,
                        description TEXT NOT NULL,
                        existing_power_zone TEXT NOT NULL,
                        id_zone TEXT NOT NULL,
                        postal_type TEXT NOT NULL
                    )"""
                )
                batch = []
                insert_sql = """INSERT INTO zone_postcodes
                    (source_row, country, postal_from, postal_to, active_zone,
                     description, existing_power_zone, id_zone, postal_type)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"""
                for record in _iter_zone_finder_records(archive):
                    batch.append(record)
                    if len(batch) >= 5000:
                        connection.executemany(insert_sql, batch)
                        batch.clear()
                if batch:
                    connection.executemany(insert_sql, batch)
                connection.execute(
                    "CREATE INDEX zone_postcodes_country_range "
                    "ON zone_postcodes(country, postal_from)"
                )
                connection.commit()
            finally:
                connection.close()
        os.replace(temporary_path, ZONE_FINDER_DATABASE_PATH)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _ensure_zone_finder_database() -> None:
    if not ZONE_FINDER_WORKBOOK_PATH.is_file():
        raise FileNotFoundError("The permanent Active Zone workbook is missing.")
    if (
        ZONE_FINDER_DATABASE_PATH.is_file()
        and ZONE_FINDER_DATABASE_PATH.stat().st_mtime_ns
        >= ZONE_FINDER_WORKBOOK_PATH.stat().st_mtime_ns
    ):
        return
    with ZONE_FINDER_DATABASE_LOCK:
        if (
            ZONE_FINDER_DATABASE_PATH.is_file()
            and ZONE_FINDER_DATABASE_PATH.stat().st_mtime_ns
            >= ZONE_FINDER_WORKBOOK_PATH.stat().st_mtime_ns
        ):
            return
        _build_zone_finder_database()


def _zone_finder_matches(
    connection: sqlite3.Connection, country: str, postal_code: str
) -> list[dict[str, str]]:
    rows = connection.execute(
        """SELECT active_zone, description, existing_power_zone, id_zone,
                  postal_from, postal_to, postal_type
           FROM zone_postcodes
           WHERE country = ? AND postal_from <= ? AND postal_to >= ?
           ORDER BY source_row""",
        (country.strip().upper(), postal_code.strip().upper(), postal_code.strip().upper()),
    )
    return [
        {
            "activeZone": row[0],
            "description": row[1],
            "existingPowerZone": row[2],
            "idZone": row[3],
            "postalFrom": row[4],
            "postalTo": row[5],
            "type": row[6],
        }
        for row in rows
    ]


def _workbook_sheets(archive: zipfile.ZipFile) -> dict[str, list[dict[int, str]]]:
    try:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    except (KeyError, ET.ParseError) as error:
        raise WorkbookError("This file is not a readable Excel workbook.") from error

    relation_targets = {
        relation.attrib["Id"]: relation.attrib["Target"]
        for relation in relationships.findall("{*}Relationship")
    }
    shared: list[str] = []
    if "xl/sharedStrings.xml" in archive.namelist():
        shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        shared = [
            "".join(item.text or "" for item in node.iter(f"{{{MAIN_NS}}}t"))
            for node in shared_root.findall(f"{{{MAIN_NS}}}si")
        ]
    style_formats = _style_formats(archive)
    sheets: dict[str, list[dict[int, str]]] = {}

    for sheet in workbook.findall(f".//{{{MAIN_NS}}}sheet"):
        relationship_id = sheet.attrib.get(f"{{{REL_NS}}}id")
        target = relation_targets.get(relationship_id or "")
        if not target:
            continue
        target = target.lstrip("/")
        target = target if target.startswith("xl/") else f"xl/{target}"
        try:
            sheet_xml = ET.fromstring(archive.read(target))
        except (KeyError, ET.ParseError) as error:
            raise WorkbookError(f"Could not read the {sheet.attrib['name']} sheet.") from error

        rows: list[dict[int, str]] = []
        sheet_data = sheet_xml.find(f"{{{MAIN_NS}}}sheetData")
        if sheet_data is not None:
            for row in sheet_data.findall(f"{{{MAIN_NS}}}row"):
                values: dict[int, str] = {}
                for cell in row.findall(f"{{{MAIN_NS}}}c"):
                    values[_column_index(cell.attrib["r"])] = _cell_value(
                        cell, shared, style_formats
                    )
                rows.append(values)
        sheets[sheet.attrib["name"]] = rows
    return sheets


def _normalized(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def _sheet_rows(sheets: dict[str, Any], expected_name: str) -> list[dict[int, str]]:
    match_name = _normalized(expected_name)
    for name, rows in sheets.items():
        if _normalized(name) == match_name:
            return rows
    return []


def _non_negative_number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number) or number < 0:
        return 0.0
    return number


def parse_workbook(content: bytes) -> dict[str, Any]:
    try:
        from io import BytesIO

        with zipfile.ZipFile(BytesIO(content)) as archive:
            sheets = _workbook_sheets(archive)
    except (zipfile.BadZipFile, OSError) as error:
        raise WorkbookError("Choose a valid .xlsx workbook.") from error

    lane_rows = _sheet_rows(sheets, "Lane Details")
    if not lane_rows or len(lane_rows) < 4:
        raise WorkbookError('The workbook must include a "Lane Details" sheet with headers on row 4.')

    headers = lane_rows[3]
    lanes: list[dict[str, Any]] = []
    for row in lane_rows[4:]:
        fields = [
            {"label": headers.get(column, f"Column {column}"), "value": value}
            for column, value in sorted(row.items())
            if value and headers.get(column)
        ]
        values = {item["label"]: item["value"] for item in fields}
        lane = {
            "id": row.get(1, ""),
            "laneKey": row.get(2, ""),
            "service": row.get(4, ""),
            "fromZone": row.get(6, ""),
            "fromCountry": row.get(7, ""),
            "fromCity": row.get(8, ""),
            "fromPostal": row.get(9, ""),
            "toZone": row.get(10, ""),
            "toCountry": row.get(11, ""),
            "toCity": row.get(12, ""),
            "toPostal": row.get(13, ""),
            "status": row.get(24, ""),
            "currency": row.get(26, ""),
            "minimum": row.get(27, ""),
            "fields": fields,
        }
        if lane["fromCountry"] and lane["toCountry"] and (lane["fromPostal"] or lane["toPostal"]):
            lanes.append(lane)
    if not lanes:
        raise WorkbookError('No usable lanes were found in the "Lane Details" sheet.')

    zones: dict[str, str] = {}
    for row in _sheet_rows(sheets, "LIST"):
        country = row.get(4, "")
        postal = row.get(5, "")
        zone = row.get(6, "")
        if country and postal and zone:
            zones.setdefault(f"{_normalized(country)}|{_normalized(postal)}", zone)

    countries = sorted(
        {
            _normalized(lane[key])
            for lane in lanes
            for key in ("fromCountry", "toCountry")
            if lane[key]
        }
    )
    return {"lanes": lanes, "zones": zones, "countries": countries}


def _display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def parse_tnt_workbook(content: bytes) -> dict[str, Any]:
    try:
        from io import BytesIO
        from pyxlsb import open_workbook

        with open_workbook(BytesIO(content)) as workbook:
            sheet_name = next(
                (name for name in workbook.sheets if _normalized(name) == _normalized("2026 Global per con")),
                None,
            )
            if sheet_name is None:
                raise WorkbookError('The TNT workbook must include a "2026 Global per con" sheet.')
            with workbook.get_sheet(sheet_name) as sheet:
                rows = iter(sheet.rows(sparse=True))
                next(rows, None)
                next(rows, None)
                header_row = next(rows, None)
                if header_row is None:
                    raise WorkbookError('The TNT "2026 Global per con" sheet is empty.')
                headers = {cell.c: cell.v for cell in header_row if cell.v is not None}
                rate_columns = sorted(
                    (column, float(value))
                    for column, value in headers.items()
                    if 15 <= column <= 1024 and isinstance(value, (int, float))
                )
                rate_column_ids = {column for column, _ in rate_columns}
                detail_headers = [
                    (column, label)
                    for column, label in sorted(headers.items())
                    if column not in rate_column_ids and label is not None
                ]
                rate_weights = [weight for _, weight in rate_columns]
                lanes: list[dict[str, Any]] = []
                for row in rows:
                    values = {cell.c: cell.v for cell in row if cell.v is not None}
                    if not values.get(2) or not values.get(6) or not values.get(8):
                        continue
                    fields = [
                        {"label": _display_value(label), "value": _display_value(values[column])}
                        for column, label in detail_headers
                        if values.get(column) is not None
                    ]
                    rates = [_display_value(values.get(column)) for column, _ in rate_columns]
                    lanes.append(
                        {
                            "id": _display_value(values.get(2)),
                            "laneKey": _display_value(values.get(1)),
                            "service": _display_value(values.get(3)),
                            "fromZone": _display_value(values.get(5)),
                            "fromCountry": _display_value(values.get(6)),
                            "fromCity": "",
                            "fromPostal": "",
                            "toZone": _display_value(values.get(7)),
                            "toCountry": _display_value(values.get(8)),
                            "toCity": "",
                            "toPostal": "",
                            "status": "Active",
                            "currency": _display_value(values.get(14)) or "EUR",
                            "fields": fields,
                            "rates": rates,
                        }
                    )
    except ImportError as error:
        raise WorkbookError("TNT .xlsb imports need the pyxlsb package. Install requirements.txt.") from error
    except (zipfile.BadZipFile, OSError, KeyError, ValueError) as error:
        if isinstance(error, WorkbookError):
            raise
        raise WorkbookError("Choose a valid TNT .xlsb workbook.") from error

    if not lanes:
        raise WorkbookError('No usable lanes were found in the TNT "2026 Global per con" sheet.')
    countries = sorted(
        {
            _normalized(lane[key])
            for lane in lanes
            for key in ("fromCountry", "toCountry")
            if lane[key]
        }
    )
    services = sorted({lane["service"] for lane in lanes if lane["service"]})
    return {"lanes": lanes, "zones": {}, "countries": countries, "services": services, "rateWeights": rate_weights}


def _dhl_weight_break(value: Any) -> float | None:
    text = str(value or "").strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    match = re.fullmatch(r"\d+(?:\.\d+)?-(\d+(?:\.\d+)?)", text)
    return float(match.group(1)) if match else None


def parse_dhl_workbook(content: bytes) -> dict[str, Any]:
    try:
        from io import BytesIO

        with zipfile.ZipFile(BytesIO(content)) as archive:
            sheets = _workbook_sheets(archive)
    except (zipfile.BadZipFile, OSError) as error:
        raise WorkbookError("Choose a valid DHL .xlsx workbook.") from error

    rate_rows = _sheet_rows(sheets, "DHL Courier International")
    if len(rate_rows) < 4:
        raise WorkbookError('The DHL workbook must include a "DHL Courier International" sheet.')
    headers = rate_rows[2]
    rate_columns = [
        (column, weight)
        for column, label in headers.items()
        if 13 <= column <= 42 and (weight := _dhl_weight_break(label)) is not None
    ]
    if not rate_columns:
        raise WorkbookError("The DHL rate sheet has no usable weight breaks.")
    rate_weights = [weight for _, weight in rate_columns]
    rate_column_ids = {column for column, _ in rate_columns}
    detail_headers = [
        (column, label)
        for column, label in sorted(headers.items())
        if column not in rate_column_ids and label is not None
    ]
    lanes = []
    for row in rate_rows[3:]:
        if not row.get(7) or not row.get(9) or not row.get(4):
            continue
        fields = [
            {"label": str(label), "value": str(row[column])}
            for column, label in detail_headers
            if row.get(column) not in (None, "")
        ]
        lanes.append(
            {
                "id": str(row.get(1, "")),
                "laneKey": str(row.get(10, "")),
                "direction": str(row.get(3, "")),
                "service": str(row.get(4, "")),
                "fromZone": str(row.get(6, "")),
                "fromCountry": _normalized(row.get(7, "")),
                "toZone": str(row.get(8, "")),
                "toCountry": _normalized(row.get(9, "")),
                "currency": str(row.get(12, "EUR")),
                "fields": fields,
                "rates": [str(row.get(column, "")) for column, _ in rate_columns],
            }
        )
    if not lanes:
        raise WorkbookError("No usable country-to-country rates were found in the DHL workbook.")

    countries = sorted({lane[key] for lane in lanes for key in ("fromCountry", "toCountry") if lane[key]})
    services = sorted({lane["service"] for lane in lanes if lane["service"]})
    return {
        "lanes": lanes,
        "zones": {},
        "countries": countries,
        "services": services,
        "rateWeights": rate_weights,
    }


def parse_maersk_air_workbook(content: bytes) -> dict[str, Any]:
    try:
        from io import BytesIO
        from pyxlsb import open_workbook

        with open_workbook(BytesIO(content)) as workbook:
            sheet_name = next(
                (name for name in workbook.sheets if _normalized(name) == _normalized("AIR Rate")),
                None,
            )
            if sheet_name is None:
                raise WorkbookError('The Maersk AIR workbook must include an "AIR Rate" sheet.')
            with workbook.get_sheet(sheet_name) as sheet:
                rows = iter(sheet.rows(sparse=True))
                next(rows, None)
                next(rows, None)
                next(rows, None)
                header_row = next(rows, None)
                if header_row is None:
                    raise WorkbookError('The Maersk AIR "AIR Rate" sheet is empty.')
                lanes = []
                for row in rows:
                    values = {cell.c: cell.v for cell in row if cell.v is not None}
                    if not values.get(0) or not values.get(7) or not values.get(12):
                        continue
                    def text(column: int) -> str:
                        return _display_value(values.get(column))

                    lanes.append({
                        "id": text(0),
                        "laneKey": text(1),
                        "service": text(3),
                        "fromZone": text(5),
                        "fromRegion": text(6),
                        "fromCountry": _normalized(text(7)),
                        "fromCity": text(8),
                        "fromPostal": text(9),
                        "toZone": text(10),
                        "toRegion": text(11),
                        "toCountry": _normalized(text(12)),
                        "toCity": text(13),
                        "toPostal": text(14),
                        "status": "Active",
                        "currency": text(17) or "USD",
                        "preMinimum": text(18),
                        "preRates": [text(column) for column in range(19, 30)],
                        "preFuel": text(30),
                        "preHandling": text(31),
                        "preDocuments": text(32),
                        "preCustoms": text(33),
                        "preExtraEntry": text(34),
                        "preEns": text(35),
                        "mainMinimum": text(37),
                        "mainRates": [text(column) for column in range(38, 49)],
                        "mainFuel": text(49),
                        "screening": text(50),
                        "onMinimum": text(52),
                        "onRates": [text(column) for column in range(53, 64)],
                        "onFuel": text(64),
                        "onHandling": text(65),
                        "scmFee": text(66),
                        "customsClearance": text(67),
                        "extraEntry": text(68),
                        "waitingTime": text(69),
                        "bondedTruck": text(70),
                        "dgrFee": text(71),
                        "slotPickup": text(72),
                        "slotDelivery": text(73),
                        "airline": text(74),
                        "airportFrom": text(75),
                        "airportTo": text(76),
                        "departureFrequency": text(77),
                        "bookingDeadlineDay": text(78),
                        "bookingDeadlineHour": text(79),
                        "latestPickup": text(80),
                        "transitPickup": text(81),
                        "transitAirport": text(82),
                        "transitDestination": text(83),
                        "totalTransit": text(84),
                        "fields": [],
                    })
    except ImportError as error:
        raise WorkbookError("Maersk AIR .xlsb imports need the pyxlsb package. Install requirements.txt.") from error
    except (zipfile.BadZipFile, OSError, KeyError, ValueError) as error:
        if isinstance(error, WorkbookError):
            raise
        raise WorkbookError("Choose a valid Maersk AIR .xlsb workbook.") from error

    if not lanes:
        raise WorkbookError('No usable lanes were found in the Maersk AIR "AIR Rate" sheet.')
    countries = sorted({
        lane[key]
        for lane in lanes
        for key in ("fromCountry", "toCountry")
        if lane[key]
    })
    services = sorted({lane["service"] for lane in lanes if lane["service"]})
    return {"lanes": lanes, "zones": {}, "countries": countries, "services": services}


def _maersk_postcode_key(value: Any) -> str:
    text = _display_value(value).strip()
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]
    return re.sub(r"[\s.-]", "", text).upper()


def parse_maersk_ocean_workbook(content: bytes) -> dict[str, Any]:
    try:
        from io import BytesIO
        from pyxlsb import open_workbook

        with open_workbook(BytesIO(content)) as workbook:
            ocean_name = next(
                (name for name in workbook.sheets if _normalized(name) == "OCEAN"),
                None,
            )
            list_name = next(
                (name for name in workbook.sheets if _normalized(name) == "LIST"),
                None,
            )
            if ocean_name is None or list_name is None:
                raise WorkbookError('The Maersk Ocean workbook must include "Ocean" and "List" sheets.')

            lanes = []
            with workbook.get_sheet(ocean_name) as sheet:
                for row_number, row in enumerate(sheet.rows(sparse=True), 1):
                    if row_number < 4:
                        continue
                    values = {cell.c: cell.v for cell in row if cell.v is not None}
                    equipment_or_mode = _display_value(values.get(3)).upper()
                    if (
                        values.get(0) is None
                        or not values.get(7)
                        or values.get(9) is None
                        or not values.get(12)
                        or values.get(14) is None
                        or (equipment_or_mode != "LCL" and equipment_or_mode not in MAERSK_FCL_EQUIPMENT_TYPES)
                    ):
                        continue

                    def text(column: int) -> str:
                        return _display_value(values.get(column))

                    def rate(column: int) -> str:
                        return _display_value(values.get(column))

                    lanes.append({
                        "id": text(0),
                        "laneKey": text(1),
                        "status": text(2),
                        "service": "LCL" if equipment_or_mode == "LCL" else "FCL",
                        "equipmentType": "" if equipment_or_mode == "LCL" else equipment_or_mode,
                        "fromZone": text(5),
                        "fromRegion": text(6),
                        "fromCountry": _normalized(text(7)),
                        "fromCity": text(8),
                        "fromPostal": text(9),
                        "toZone": text(10),
                        "toRegion": text(11),
                        "toCountry": _normalized(text(12)),
                        "toCity": text(13),
                        "toPostal": text(14),
                        "currency": text(32) or text(41) or "USD",
                        "prePickupMin": rate(23),
                        "prePickupRate": rate(24),
                        "preFuelRate": rate(25),
                        "preTHC": rate(26),
                        "exportCustoms": rate(27),
                        "exportExtraEntry": rate(28),
                        "vgm": rate(29),
                        "weighing": rate(30),
                        "preHandling": rate(31),
                        "mainFreightMin": rate(33),
                        "mainFreightRate": rate(34),
                        "lowSulfur": rate(35),
                        "baf": rate(36),
                        "ets": rate(37),
                        "importService": rate(38),
                        "billOfLading": rate(39),
                        "scm": rate(40),
                        "onDeliveryMin": rate(42),
                        "onDeliveryRate": rate(43),
                        "onFuelRate": rate(44),
                        "onTHC": rate(45),
                        "customsClearance": rate(46),
                        "importExtraEntry": rate(47),
                        "onHandling": rate(48),
                        "fromPort": text(86),
                        "toPort": text(87),
                        "preTransit": text(92),
                        "portTransit": text(93),
                        "onTransit": text(94),
                        "totalTransit": text(95),
                    })

            zones = {}
            with workbook.get_sheet(list_name) as sheet:
                for row_number, row in enumerate(sheet.rows(sparse=True), 1):
                    if row_number == 1:
                        continue
                    values = {cell.c: cell.v for cell in row if cell.v is not None}
                    country, postal, zone = values.get(2), values.get(3), values.get(4)
                    if country and postal is not None and zone:
                        zones[f"{_normalized(_display_value(country))}|{_maersk_postcode_key(postal)}"] = _display_value(zone)
    except ImportError as error:
        raise WorkbookError("Maersk Ocean .xlsb imports need the pyxlsb package. Install requirements.txt.") from error
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as error:
        if isinstance(error, WorkbookError):
            raise
        raise WorkbookError("Choose a valid Maersk Ocean .xlsb workbook.") from error

    if not lanes:
        raise WorkbookError('No usable lanes were found in the Maersk Ocean "Ocean" sheet.')
    countries = sorted({
        lane[key]
        for lane in lanes
        for key in ("fromCountry", "toCountry")
        if lane[key]
    })
    return {"lanes": lanes, "zones": zones, "countries": countries, "services": ["LCL", "FCL"]}


def find_maersk_ocean_routes(
    snapshot: dict[str, Any],
    from_country: str,
    from_postal: str,
    to_country: str,
    to_postal: str,
    service: str,
    equipment_type: str = "",
    from_zone: str = "",
    to_zone: str = "",
) -> dict[str, Any]:
    origin_country = _normalized(from_country)
    destination_country = _normalized(to_country)
    service_name = _normalized(service)
    equipment = _normalized(equipment_type)
    zone_search = bool(from_zone or to_zone)
    if service_name not in {"LCL", "FCL"}:
        raise ValueError("Select LCL or FCL for the Maersk Ocean quote.")
    if service_name == "FCL" and equipment not in MAERSK_FCL_EQUIPMENT_TYPES:
        raise ValueError("Select a valid FCL equipment type.")
    if zone_search and not (from_zone and to_zone):
        raise ValueError("Enter both a From Zone and a To Zone.")

    eligible_lanes = [
        lane for lane in snapshot.get("lanes", [])
        if _normalized(lane.get("service", "")) == service_name
        and _normalized(lane.get("status", "")) == "YES"
        and (service_name != "FCL" or _normalized(lane.get("equipmentType", "")) == equipment)
    ]
    from_postal_key = _maersk_postcode_key(from_postal)
    to_postal_key = _maersk_postcode_key(to_postal)

    def find_paths(match_by_zone: bool) -> list[list[dict[str, Any]]]:
        origin_zone = _normalized(from_zone) if zone_search else snapshot.get("zones", {}).get(f"{origin_country}|{from_postal_key}", "")
        destination_zone = _normalized(to_zone) if zone_search else snapshot.get("zones", {}).get(f"{destination_country}|{to_postal_key}", "")
        if match_by_zone and (not origin_zone or not destination_zone):
            return []

        starts = [
            lane for lane in eligible_lanes
            if (zone_search or _normalized(lane.get("fromCountry", "")) == origin_country)
            and (
                _normalized(lane.get("fromZone", "")) == _normalized(origin_zone)
                if match_by_zone
                else _maersk_postcode_key(lane.get("fromPostal", "")) == from_postal_key
            )
        ]

        def reaches_destination(lane: dict[str, Any]) -> bool:
            return (
                (zone_search or _normalized(lane.get("toCountry", "")) == destination_country)
                and (
                    _normalized(lane.get("toZone", "")) == _normalized(destination_zone)
                    if match_by_zone
                    else _maersk_postcode_key(lane.get("toPostal", "")) == to_postal_key
                )
            )

        departures: dict[str, list[dict[str, Any]]] = {}
        for lane in eligible_lanes:
            port = _normalized(lane.get("fromPort", ""))
            if port:
                departures.setdefault(port, []).append(lane)

        results: list[list[dict[str, Any]]] = []
        seen_paths: set[tuple[str, ...]] = set()
        queue = deque(
            (
                [lane],
                {lane["id"]},
                {_normalized(lane.get("fromPort", ""))},
            )
            for lane in starts
        )
        shortest_length = 5
        explored = 0
        while queue:
            explored += 1
            if explored > 10000 or len(results) >= 100:
                break
            path, visited_ids, visited_ports = queue.popleft()
            if len(path) > shortest_length:
                break
            current = path[-1]
            if reaches_destination(current):
                shortest_length = len(path)
                path_key = tuple(lane["id"] for lane in path)
                if path_key not in seen_paths:
                    seen_paths.add(path_key)
                    results.append(path)
                continue
            if len(path) >= min(shortest_length, 5):
                continue
            next_port = _normalized(current.get("toPort", ""))
            if not next_port:
                continue
            for next_lane in departures.get(next_port, []):
                next_id = next_lane["id"]
                arrival_port = _normalized(next_lane.get("toPort", ""))
                if next_id in visited_ids or (arrival_port and arrival_port in visited_ports):
                    continue
                queue.append((
                    [*path, next_lane],
                    {*visited_ids, next_id},
                    {*visited_ports, next_port, arrival_port},
                ))
        return results

    if zone_search:
        paths = find_paths(match_by_zone=True)
        return {"matchType": "zone" if paths else "none", "routes": paths}

    paths = find_paths(match_by_zone=False)
    match_type = "postal"
    if not paths:
        paths = find_paths(match_by_zone=True)
        match_type = "zone" if paths else "none"
    return {"matchType": match_type, "routes": paths}


def find_maersk_air_lanes(
    snapshot: dict[str, Any],
    from_country: str,
    to_country: str,
    service: str,
    from_postal: str = "",
    to_postal: str = "",
) -> dict[str, Any]:
    origin_country = _normalized(from_country)
    destination_country = _normalized(to_country)
    service_name = _normalized(service)
    country_matches = [
        lane for lane in snapshot["lanes"]
        if _normalized(lane["fromCountry"]) == origin_country
        and _normalized(lane["toCountry"]) == destination_country
        and _normalized(lane["service"]) == service_name
    ]
    from_postal_normalized = re.sub(r"[\s.-]", "", from_postal).upper()
    to_postal_normalized = re.sub(r"[\s.-]", "", to_postal).upper()
    if from_postal_normalized and to_postal_normalized:
        postal_matches = [
            lane for lane in country_matches
            if re.sub(r"[\s.-]", "", str(lane.get("fromPostal", ""))).upper() == from_postal_normalized
            and re.sub(r"[\s.-]", "", str(lane.get("toPostal", ""))).upper() == to_postal_normalized
        ]
        if postal_matches:
            return {"matchType": "postal", "lanes": postal_matches}
    return {"matchType": "country" if country_matches else "none", "lanes": country_matches}


def find_maersk_air_lanes_by_zone(
    snapshot: dict[str, Any],
    from_zone: str,
    to_zone: str,
    service: str,
) -> dict[str, Any]:
    origin_zone = _normalized(from_zone)
    destination_zone = _normalized(to_zone)
    service_name = _normalized(service)
    lanes = [
        lane for lane in snapshot.get("lanes", [])
        if _normalized(lane.get("fromZone", "")) == origin_zone
        and _normalized(lane.get("toZone", "")) == destination_zone
        and _normalized(lane.get("service", "")) == service_name
    ]
    return {
        "matchType": "zone" if lanes else "none",
        "originZone": from_zone.strip(),
        "destinationZone": to_zone.strip(),
        "lanes": lanes,
    }


def calculate_maersk_air_quote(
    lane: dict[str, Any],
    cargo_weight: float,
    volume: float,
) -> dict[str, Any]:
    cargo_weight = _non_negative_number(cargo_weight)
    volume = _non_negative_number(volume)
    volume_equivalent = math.floor(volume * 167 + 0.5)
    chargeable_weight = max(math.floor(cargo_weight + 0.5), volume_equivalent)

    def weight_tier(rates: list[str]) -> float:
        limits = [50, 100, 300, 500, 1000, 1500, 2000, 2500, 5000, 7500, 10000]
        for index, limit in enumerate(limits):
            if chargeable_weight < limit and index < len(rates):
                return _number(rates[index])
        return _number(rates[-1]) if rates else 0.0

    pre_tier = weight_tier(lane.get("preRates", []))
    main_tier = weight_tier(lane.get("mainRates", []))
    on_tier = weight_tier(lane.get("onRates", []))

    pre_pickup = max(_number(lane.get("preMinimum")), chargeable_weight * pre_tier)
    pre_handling = chargeable_weight * _number(lane.get("preHandling"))
    pre_documents = _number(lane.get("preDocuments"))
    pre_customs = _number(lane.get("preCustoms"))
    pre_extra_entry = _number(lane.get("preExtraEntry"))
    pre_ens = _number(lane.get("preEns"))
    pre_fuel = chargeable_weight * _number(lane.get("preFuel"))
    pre_total = pre_pickup + pre_fuel + pre_handling + pre_documents + pre_customs + pre_ens

    main_freight = (
        _number(lane.get("mainMinimum"))
        if chargeable_weight < 50
        else max(_number(lane.get("mainMinimum")), chargeable_weight * main_tier)
    )
    main_fuel = chargeable_weight * _number(lane.get("mainFuel"))
    screening = chargeable_weight * _number(lane.get("screening"))
    main_total = main_freight + main_fuel + screening

    on_fuel = chargeable_weight * _number(lane.get("onFuel"))
    on_handling = chargeable_weight * _number(lane.get("onHandling"))
    on_freight = max(
        _number(lane.get("onMinimum")),
        chargeable_weight * on_tier,
    )
    on_documents = _number(lane.get("scmFee"))
    on_customs_clearance = _number(lane.get("customsClearance"))
    on_fixed = on_documents + on_customs_clearance
    on_minimum = _number(lane.get("onMinimum"))
    on_total = on_freight + on_fuel + on_handling + on_fixed

    total = pre_total + main_total + on_total
    return {
        "cargoWeight": cargo_weight,
        "volume": volume,
        "volumeEquivalent": volume_equivalent,
        "chargeableWeight": chargeable_weight,
        "currency": lane.get("currency") or "USD",
        "pre": {"pickup": pre_pickup, "fuel": pre_fuel, "handling": pre_handling, "documents": pre_documents, "customs": pre_customs, "extraEntry": pre_extra_entry, "ens": pre_ens, "total": pre_total},
        "main": {"freight": main_freight, "fuel": main_fuel, "screening": screening, "total": main_total},
        "on": {"minimum": on_minimum, "freight": on_freight, "fuel": on_fuel, "handling": on_handling, "documents": on_documents, "customsClearance": on_customs_clearance, "extraEntryRate": _number(lane.get("extraEntry")), "fixed": on_fixed, "total": on_total},
        "total": total,
    }


def calculate_maersk_ocean_quote(
    lane: dict[str, Any],
    service: str,
    cargo_weight: float = 0,
    volume: float = 0,
    customs_lines: int = 10,
) -> dict[str, Any]:
    service = _normalized(service)
    if service not in {"LCL", "FCL"}:
        raise ValueError("Select LCL or FCL for the Maersk Ocean quote.")
    if service == "FCL" and _normalized(lane.get("equipmentType", "")) not in MAERSK_FCL_EQUIPMENT_TYPES:
        raise ValueError("Select a valid FCL equipment type.")
    cargo_weight = _non_negative_number(cargo_weight)
    volume = _non_negative_number(volume)
    if not isinstance(customs_lines, int) or customs_lines < 1:
        raise ValueError("Customs lines must be a positive whole number.")

    chargeable_cbm = max(volume, cargo_weight / 1000) if service == "LCL" else 0.0
    per_unit = chargeable_cbm if service == "LCL" else 1.0

    def rate(key: str) -> float:
        return _number(lane.get(key, ""))

    pickup = max(rate("prePickupMin"), rate("prePickupRate") * per_unit)
    pre_fuel = rate("prePickupRate") * per_unit * rate("preFuelRate")
    export_extra_entries = max(0, customs_lines - 10) * rate("exportExtraEntry")
    pre = {
        "pickup": pickup,
        "fuel": pre_fuel,
        "thc": rate("preTHC") * per_unit,
        "customs": rate("exportCustoms"),
        "extraEntries": export_extra_entries,
        "extraEntryRate": rate("exportExtraEntry"),
        "vgm": rate("vgm"),
        "weighing": rate("weighing"),
        "handling": rate("preHandling"),
    }
    pre["total"] = sum(pre[key] for key in ("pickup", "fuel", "thc", "customs", "extraEntries", "vgm", "weighing", "handling"))

    main = {
        "freight": max(rate("mainFreightMin"), rate("mainFreightRate") * per_unit),
        "lowSulfur": rate("lowSulfur") * per_unit,
        "baf": rate("baf") * per_unit,
        "ets": rate("ets") * per_unit,
        "importService": rate("importService"),
        "billOfLading": rate("billOfLading"),
        "scm": rate("scm"),
    }
    main["total"] = sum(main[key] for key in ("freight", "lowSulfur", "baf", "ets", "importService", "billOfLading", "scm"))

    import_extra_entries = max(0, customs_lines - 10) * rate("importExtraEntry")
    on = {
        "delivery": max(rate("onDeliveryMin"), rate("onDeliveryRate") * per_unit),
        "fuel": rate("onDeliveryRate") * per_unit * rate("onFuelRate"),
        "thc": rate("onTHC") * per_unit,
        "customsClearance": rate("customsClearance"),
        "extraEntries": import_extra_entries,
        "extraEntryRate": rate("importExtraEntry"),
        "handling": rate("onHandling"),
    }
    on["total"] = sum(on[key] for key in ("delivery", "fuel", "thc", "customsClearance", "extraEntries", "handling"))

    return {
        "service": service,
        "equipmentType": lane.get("equipmentType", ""),
        "cargoWeight": cargo_weight if service == "LCL" else None,
        "volume": volume if service == "LCL" else None,
        "chargeableCBM": chargeable_cbm if service == "LCL" else None,
        "currency": lane.get("currency") or "USD",
        "pre": pre,
        "main": main,
        "on": on,
        "total": pre["total"] + main["total"] + on["total"],
    }


def calculate_maersk_ocean_route(
    route: list[dict[str, Any]],
    service: str,
    cargo_weight: float = 0,
    volume: float = 0,
    customs_lines: int = 10,
) -> dict[str, Any]:
    legs = [
        {
            **lane,
            "quote": calculate_maersk_ocean_quote(
                lane, service, cargo_weight, volume, customs_lines
            ),
        }
        for lane in route
    ]
    first, last = legs[0], legs[-1]
    quote = {
        "service": service,
        "equipmentType": first["quote"]["equipmentType"],
        "cargoWeight": first["quote"]["cargoWeight"],
        "volume": first["quote"]["volume"],
        "chargeableCBM": first["quote"]["chargeableCBM"],
        "currency": first["quote"]["currency"],
        "pre": {"total": sum(leg["quote"]["pre"]["total"] for leg in legs)},
        "main": {"total": sum(leg["quote"]["main"]["total"] for leg in legs)},
        "on": {"total": sum(leg["quote"]["on"]["total"] for leg in legs)},
        "total": sum(leg["quote"]["total"] for leg in legs),
    }
    return {
        **first,
        "id": " → ".join(leg["id"] for leg in legs),
        "laneKey": " → ".join(leg.get("laneKey", leg["id"]) for leg in legs),
        "toZone": last["toZone"],
        "toRegion": last.get("toRegion", ""),
        "toCountry": last.get("toCountry", ""),
        "toCity": last.get("toCity", ""),
        "toPostal": last.get("toPostal", ""),
        "toPort": last.get("toPort", ""),
        "totalTransit": sum(_number(leg.get("totalTransit", "")) for leg in legs),
        "legs": legs,
        "quote": quote,
    }


def find_lanes(
    snapshot: dict[str, Any],
    from_country: str,
    from_postal: str,
    to_country: str,
    to_postal: str,
    include_inactive: bool = False,
) -> dict[str, Any]:
    origin_country = _normalized(from_country)
    origin_postal = _normalized(from_postal)
    destination_country = _normalized(to_country)
    destination_postal = _normalized(to_postal)
    lanes = snapshot.get("lanes", [])
    zones = snapshot.get("zones", {})

    def visible(lane: dict[str, Any]) -> bool:
        return include_inactive or _normalized(lane.get("status", "")) == "ACTIVE"

    exact = [
        lane
        for lane in lanes
        if _normalized(lane["fromCountry"]) == origin_country
        and _normalized(lane["fromPostal"]) == origin_postal
        and _normalized(lane["toCountry"]) == destination_country
        and _normalized(lane["toPostal"]) == destination_postal
        and visible(lane)
    ]
    if exact:
        return {"matchType": "postal", "lanes": exact, "originZone": "", "destinationZone": ""}

    origin_zone = zones.get(f"{origin_country}|{origin_postal}", "")
    destination_zone = zones.get(f"{destination_country}|{destination_postal}", "")
    if not origin_zone or not destination_zone:
        return {
            "matchType": "none",
            "lanes": [],
            "originZone": origin_zone,
            "destinationZone": destination_zone,
        }

    zonal = [
        lane
        for lane in lanes
        if _normalized(lane["fromCountry"]) == origin_country
        and _normalized(lane["fromZone"]) == _normalized(origin_zone)
        and _normalized(lane["toCountry"]) == destination_country
        and _normalized(lane["toZone"]) == _normalized(destination_zone)
        and visible(lane)
    ]
    return {
        "matchType": "zone" if zonal else "none",
        "lanes": zonal,
        "originZone": origin_zone,
        "destinationZone": destination_zone,
    }


def find_lanes_by_zone(
    snapshot: dict[str, Any],
    from_zone: str,
    to_zone: str,
    include_inactive: bool = False,
) -> dict[str, Any]:
    origin_zone = _normalized(from_zone)
    destination_zone = _normalized(to_zone)

    def visible(lane: dict[str, Any]) -> bool:
        return include_inactive or _normalized(lane.get("status", "")) == "ACTIVE"

    lanes = [
        lane for lane in snapshot.get("lanes", [])
        if _normalized(lane.get("fromZone", "")) == origin_zone
        and _normalized(lane.get("toZone", "")) == destination_zone
        and visible(lane)
    ]
    return {
        "matchType": "zone" if lanes else "none",
        "originZone": from_zone.strip(),
        "destinationZone": to_zone.strip(),
        "lanes": lanes,
    }


def _number(value: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def calculate_quote(
    lane: dict[str, Any],
    cargo_weight: float,
    loading_meter: float,
    volumetric_weight: float,
) -> dict[str, Any]:
    cargo_weight = _non_negative_number(cargo_weight)
    loading_meter = _non_negative_number(loading_meter)
    volumetric_weight = _non_negative_number(volumetric_weight)
    fields = {item["label"]: item["value"] for item in lane.get("fields", [])}
    loading_equivalent = loading_meter * 333
    volume_equivalent = volumetric_weight * 333
    chargeable_weight = max(cargo_weight, loading_meter * 1850, volume_equivalent)
    minimum = _number(fields.get("Minimum", ""))
    tiers = [
        (50, "<50 Kg"),
        (100, "<100 Kg"),
        (200, "<200 Kg"),
        (300, "<300 Kg"),
        (400, "<400 Kg"),
        (500, "<500 Kg"),
        (750, "<750 Kg"),
        (1000, "<1000 Kg"),
        (1500, "<1500 Kg"),
        (2000, "<2000 Kg"),
        (2500, "<2500 Kg"),
        (5000, "<5000 Kg"),
        (7500, "<7500 Kg"),
        (10000, "<10000 Kg"),
        (15000, "<15000 Kg"),
        (22000, "<22000 Kg"),
    ]
    rate_field = next((label for limit, label in tiers if chargeable_weight < limit), "")
    ltl_per_100_kg = _number(fields.get(rate_field, "")) if rate_field else 0.0
    ltl_freight = (
        max(minimum, chargeable_weight * ltl_per_100_kg / 100)
        if chargeable_weight
        else 0.0
    )
    ftl_freight = _number(fields.get("FTL, incl 2 hrs free loading/unloading", ""))
    maut_rate = _number(fields.get("MAUT %", ""))
    ets_rate = _number(fields.get("ETS % Trucking (Surcharge)", ""))
    fuel_rate = next(
        (_number(value) for label, value in fields.items() if "fuel surcharge" in label.lower()),
        0.0,
    )
    custom_fee = _number(fields.get("(Export) Custom Fee (incl 10 lines)", ""))

    def charges(freight: float) -> dict[str, float]:
        fuel = freight * fuel_rate
        maut = freight * maut_rate
        ets = freight * ets_rate
        return {
            "freight": freight,
            "fuelRate": fuel_rate,
            "fuel": fuel,
            "maut": maut,
            "custom": custom_fee,
            "ets": ets,
            "total": freight + fuel + maut + custom_fee + ets,
        }

    return {
        "cargoWeight": cargo_weight,
        "loadingMeter": loading_meter,
        "volumetricWeight": volumetric_weight,
        "cargoEquivalent": cargo_weight,
        "loadingEquivalent": loading_equivalent,
        "volumeEquivalent": volume_equivalent,
        "chargeableWeight": chargeable_weight,
        "currency": lane.get("currency") or "EUR",
        "ltl": charges(ltl_freight),
        "ftl": charges(ftl_freight),
    }


def find_tnt_lanes(
    snapshot: dict[str, Any],
    from_country: str,
    to_country: str,
    service: str,
) -> dict[str, Any]:
    origin_country = _normalized(from_country)
    destination_country = _normalized(to_country)
    service_name = _normalized(service)
    matches = [
        lane
        for lane in snapshot["lanes"]
        if _normalized(lane["fromCountry"]) == origin_country
        and _normalized(lane["toCountry"]) == destination_country
        and _normalized(lane["service"]) == service_name
    ]
    return {"matchType": "country" if matches else "none", "lanes": matches}


def find_dhl_lanes(
    snapshot: dict[str, Any],
    from_country: str,
    to_country: str,
    service: str,
) -> dict[str, Any]:
    origin_country = _normalized(from_country)
    destination_country = _normalized(to_country)
    service_name = _normalized(service)
    matches = [
        lane
        for lane in snapshot["lanes"]
        if _normalized(lane["fromCountry"]) == origin_country
        and _normalized(lane["toCountry"]) == destination_country
        and _normalized(lane["service"]) == service_name
    ]
    return {"matchType": "country" if matches else "none", "lanes": matches}


def dhl_fuel_rate(rates: dict[str, float]) -> float:
    if not rates:
        raise ValueError("No DHL weekly fuel rates are configured.")
    return max(rates.values()) / 100


def calculate_dhl_quote(
    lane: dict[str, Any],
    rate_weights: list[float],
    cargo_weight: float,
    volume: float,
    fuel_rate: float,
) -> dict[str, Any]:
    cargo_weight = _non_negative_number(cargo_weight)
    volume = _non_negative_number(volume)
    fuel_rate = _non_negative_number(fuel_rate)
    chargeable_weight = max(math.floor(cargo_weight + 0.5), math.floor(volume * 200 + 0.5))
    rate_index = bisect_left(rate_weights, chargeable_weight)
    rates = lane.get("rates", [])
    if not rate_weights or not rates or chargeable_weight <= 0:
        rate_per_kg = 0.0
    else:
        rate_per_kg = _number(rates[min(rate_index, len(rates) - 1)])
    freight = rate_per_kg * chargeable_weight
    fields = {item["label"]: item["value"] for item in lane.get("fields", [])}
    custom = _number(fields.get("Custom Clearance", ""))
    fuel = (freight + custom) * fuel_rate
    return {
        "cargoWeight": cargo_weight,
        "volume": volume,
        "volumeEquivalent": volume * 200,
        "chargeableWeight": chargeable_weight,
        "currency": lane.get("currency") or "EUR",
        "ratePerKg": rate_per_kg,
        "freight": freight,
        "custom": custom,
        "fuelRate": fuel_rate,
        "fuel": fuel,
        "total": freight + custom + fuel,
    }


def calculate_tnt_quote(
    lane: dict[str, Any],
    rate_weights: list[float],
    cargo_weight: float,
    volume: float,
) -> dict[str, Any]:
    cargo_weight = _non_negative_number(cargo_weight)
    volume = _non_negative_number(volume)
    chargeable_weight = max(cargo_weight, volume * 250)
    rate_index = bisect_left(rate_weights, chargeable_weight)
    fields = {item["label"]: item["value"] for item in lane.get("fields", [])}
    fuel_rate = next(
        (_number(value) for label, value in fields.items() if "fuel surcharge" in label.lower()),
        0.0,
    )
    rates = lane.get("rates", [])
    if not rate_weights or not rates or chargeable_weight <= 0:
        freight = 0.0
    elif rate_index < len(rate_weights):
        freight = _number(rates[rate_index])
    else:
        freight = _number(rates[-1])
        additional_weight = chargeable_weight - rate_weights[-1]
        addon_100 = _number(fields.get("Addon per 100 kg > 1000 kg", ""))
        addon_1 = _number(fields.get("Addon per 1.0 kg > 1000 kg", ""))
        addon_half = _number(fields.get("Addon per 0.5 kg > 1000 kg", ""))
        if addon_100:
            freight += math.ceil(additional_weight / 100) * addon_100
        elif addon_1:
            freight += math.ceil(additional_weight) * addon_1
        elif addon_half:
            freight += math.ceil(additional_weight * 2) * addon_half
    fuel = freight * fuel_rate
    return {
        "cargoWeight": cargo_weight,
        "volume": volume,
        "volumeEquivalent": volume * 250,
        "chargeableWeight": chargeable_weight,
        "currency": lane.get("currency") or "EUR",
        "freight": freight,
        "fuelRate": fuel_rate,
        "fuel": fuel,
        "total": freight + fuel,
    }


def _query_number(query: dict[str, list[str]], key: str) -> float:
    value = query.get(key, [""])[0]
    try:
        number = float(value)
    except ValueError as error:
        raise ValueError(f"Enter a valid {key.replace('_', ' ')}.") from error
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"Enter a non-negative {key.replace('_', ' ')}.")
    return number


def _source_root(source: str) -> Path:
    normalized_source = source.upper()
    if normalized_source not in SOURCES:
        raise ValueError("Select TNT, DSV, DHL, Maersk AIR, or Maersk Sea.")
    return MONTHLY_DIR if normalized_source == "DSV" else MONTHLY_DIR / normalized_source


def _month_path(source: str, month: str) -> Path:
    if not MONTH_RE.fullmatch(month):
        raise ValueError("Month must use YYYY-MM format.")
    return _source_root(source) / month


def _send_json(handler: BaseHTTPRequestHandler, payload: Any, status: int = 200) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(encoded)))
    handler.end_headers()
    handler.wfile.write(encoded)


def _validated_fuel_rates(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Fuel rates must be sent as an object.")
    rates = payload.get("rates")
    if not isinstance(rates, dict) or set(rates) != set(FUEL_RATE_DEFAULTS):
        raise ValueError("Include a percentage for every fuel-rate region.")
    validated = {}
    for key in FUEL_RATE_DEFAULTS:
        try:
            value = float(rates[key])
        except (TypeError, ValueError) as error:
            raise ValueError("Fuel rates must be valid percentages.") from error
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError("Fuel rates must be between 0 and 100 percent.")
        validated[key] = value
    week_of = payload.get("weekOf", "")
    try:
        datetime.strptime(week_of, "%Y-%m-%d")
    except (TypeError, ValueError) as error:
        raise ValueError("Choose a valid week start date.") from error
    return {"weekOf": week_of, "rates": validated}


def _read_fuel_rates() -> dict[str, Any]:
    try:
        with FUEL_RATES_PATH.open(encoding="utf-8") as file:
            saved = json.load(file)
        validated = _validated_fuel_rates(saved)
        return {**validated, "updatedAt": saved.get("updatedAt", "")}
    except (OSError, json.JSONDecodeError, ValueError):
        today = datetime.now().date()
        week_start = today.fromordinal(today.toordinal() - today.weekday()).isoformat()
        return {"weekOf": week_start, "rates": FUEL_RATE_DEFAULTS, "updatedAt": ""}


def _validated_currency_rates(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("result") != "success":
        raise ValueError("The exchange-rate provider returned an unsuccessful response.")
    raw_rates = payload.get("rates")
    if not isinstance(raw_rates, dict):
        raise ValueError("The exchange-rate provider returned no rates.")
    rates: dict[str, float] = {}
    for code, raw_rate in raw_rates.items():
        if not isinstance(code, str) or not re.fullmatch(r"[A-Z]{3}", code):
            continue
        try:
            rate = float(raw_rate)
        except (TypeError, ValueError) as error:
            raise ValueError("The exchange-rate provider returned an invalid rate.") from error
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("The exchange-rate provider returned an invalid rate.")
        rates[code] = rate
    if payload.get("base_code") != "USD" or rates.get("USD") != 1.0 or not rates.get("INR"):
        raise ValueError("The exchange-rate provider returned an incomplete USD rate table.")
    updated_at = payload.get("time_last_update_utc")
    next_update = payload.get("time_next_update_utc")
    if not isinstance(updated_at, str) or not updated_at or not isinstance(next_update, str) or not next_update:
        raise ValueError("The exchange-rate provider returned no update timestamps.")
    return {"base": "USD", "rates": rates, "updatedAt": updated_at, "nextUpdate": next_update}


def _read_currency_rates() -> dict[str, Any]:
    global CURRENCY_RATES_CACHE, CURRENCY_RATES_CACHE_EXPIRES
    now = time.time()
    with CURRENCY_RATES_CACHE_LOCK:
        if CURRENCY_RATES_CACHE is not None and now < CURRENCY_RATES_CACHE_EXPIRES:
            return CURRENCY_RATES_CACHE
        with urlopen(CURRENCY_RATES_URL, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
        rates = _validated_currency_rates(payload)
        try:
            next_update_epoch = float(payload["time_next_update_unix"])
        except (KeyError, TypeError, ValueError):
            next_update_epoch = now + 3600
        if not math.isfinite(next_update_epoch) or next_update_epoch <= now:
            next_update_epoch = now + 3600
        CURRENCY_RATES_CACHE = rates
        CURRENCY_RATES_CACHE_EXPIRES = next_update_epoch
        return rates


class AppHandler(BaseHTTPRequestHandler):
    server_version = "LaneFinder/1.0"

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'")
        super().end_headers()

    def do_GET(self) -> None:
        request = urlparse(self.path)
        if request.path == "/api/currency-rates":
            try:
                _send_json(self, _read_currency_rates())
            except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
                self.log_error("Currency-rate lookup failed: %s", error)
                _send_json(self, {"error": "Exchange rates are unavailable right now. Please try again."}, 502)
            return
        if request.path == "/api/fuel-rates":
            _send_json(self, _read_fuel_rates())
            return
        if request.path == "/api/zone-finder":
            query = parse_qs(request.query)
            countries_requested = query.get("countries", [""])[0] == "1"
            country = query.get("country", [""])[0].strip().upper()
            postal_code = query.get("postal", [""])[0].strip().upper()
            if not countries_requested:
                if not re.fullmatch(r"[A-Z]{2}", country):
                    _send_json(self, {"error": "Enter a two-letter country code."}, 400)
                    return
                if not postal_code or len(postal_code) > 64:
                    _send_json(self, {"error": "Enter a postal code up to 64 characters."}, 400)
                    return
            try:
                _ensure_zone_finder_database()
                connection = sqlite3.connect(ZONE_FINDER_DATABASE_PATH)
                try:
                    if countries_requested:
                        countries = [
                            row[0]
                            for row in connection.execute(
                                "SELECT DISTINCT country FROM zone_postcodes ORDER BY country"
                            )
                        ]
                        response = {"countries": countries}
                    else:
                        matches = _zone_finder_matches(connection, country, postal_code)
                        response = {
                            "country": country,
                            "postalCode": postal_code,
                            "matchCount": len(matches),
                            "matches": matches,
                        }
                finally:
                    connection.close()
                _send_json(self, response)
            except FileNotFoundError as error:
                _send_json(self, {"error": str(error)}, 404)
            except WorkbookError as error:
                self.log_error("Zone Finder workbook could not be read: %s", error)
                _send_json(self, {"error": str(error)}, 500)
            except ValueError as error:
                _send_json(self, {"error": str(error)}, 400)
            except (OSError, KeyError, IndexError, ET.ParseError, zipfile.BadZipFile, sqlite3.Error) as error:
                self.log_error("Zone Finder lookup failed: %s", error)
                _send_json(self, {"error": "The permanent Zone Finder data could not be read."}, 500)
            return
        if request.path == "/api/months":
            query = parse_qs(request.query)
            source = query.get("source", ["DSV"])[0]
            try:
                source_root = _source_root(source)
            except ValueError as error:
                _send_json(self, {"error": str(error)}, 400)
                return
            months = []
            if source_root.exists():
                for snapshot_path in sorted(source_root.glob("*/snapshot.json"), reverse=True):
                    try:
                        metadata_path = snapshot_path.with_name("metadata.json")
                        if metadata_path.exists():
                            with metadata_path.open(encoding="utf-8") as file:
                                metadata = json.load(file)
                        else:
                            with snapshot_path.open(encoding="utf-8") as file:
                                snapshot = json.load(file)
                            metadata = {
                                key: snapshot[key]
                                for key in ("month", "fileName", "laneCount", "countries", "importedAt")
                                if key in snapshot
                            }
                            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
                        months.append(metadata)
                    except (OSError, json.JSONDecodeError):
                        continue
            _send_json(self, {"source": source.upper(), "months": months})
            return
        if request.path == "/api/zones":
            query = parse_qs(request.query)
            source = query.get("source", [""])[0].upper()
            month = query.get("month", [""])[0]
            if source not in {"DSV", "MAERSK_AIR", "MAERSK_OCEAN"}:
                _send_json(self, {"error": "Select DSV, Maersk AIR, or Maersk Sea for zone search."}, 400)
                return
            try:
                snapshot_path = _month_path(source, month) / "snapshot.json"
                with snapshot_path.open(encoding="utf-8") as file:
                    snapshot = json.load(file)
                zones = sorted({
                    _normalized(lane.get(key, ""))
                    for lane in snapshot.get("lanes", [])
                    for key in ("fromZone", "toZone")
                    if _normalized(lane.get(key, ""))
                })
                _send_json(self, {"source": source, "month": month, "zones": zones})
            except ValueError as error:
                _send_json(self, {"error": str(error)}, 400)
            except FileNotFoundError:
                _send_json(self, {"error": "No lane file is available for this month."}, 404)
            except (OSError, json.JSONDecodeError) as error:
                self.log_error("Zone list could not be loaded: %s", error)
                _send_json(self, {"error": "The selected lane file could not be read."}, 500)
            return
        if request.path == "/api/search":
            query = parse_qs(request.query)
            source = query.get("source", ["DSV"])[0].upper()
            month = query.get("month", [""])[0]
            try:
                snapshot_path = _month_path(source, month) / "snapshot.json"
                with snapshot_path.open(encoding="utf-8") as file:
                    snapshot = json.load(file)
                service = query.get("service", [""])[0]
                is_maersk_fcl = source == "MAERSK_OCEAN" and _normalized(service) == "FCL"
                cargo_weight = 0 if is_maersk_fcl else _query_number(query, "cargo_weight")
                volumetric_weight = 0 if is_maersk_fcl else _query_number(query, "volumetric_weight")
                from_zone = query.get("from_zone", [""])[0].strip()
                to_zone = query.get("to_zone", [""])[0].strip()
                zone_search = bool(from_zone or to_zone)
                if zone_search and not (from_zone and to_zone):
                    raise ValueError("Enter both a From Zone and a To Zone.")
                if zone_search and source not in {"DSV", "MAERSK_AIR", "MAERSK_OCEAN"}:
                    raise ValueError("Zone search is available for DSV, Maersk AIR, and Maersk Sea.")
                if zone_search and source == "DSV":
                    loading_meter = _query_number(query, "loading_meter")
                    result = find_lanes_by_zone(
                        snapshot,
                        from_zone,
                        to_zone,
                        query.get("include_inactive", ["false"])[0].lower() == "true",
                    )
                    result["zoneSearch"] = True
                    result["lanes"] = [
                        {
                            **lane,
                            "quote": calculate_quote(lane, cargo_weight, loading_meter, volumetric_weight),
                        }
                        for lane in result["lanes"]
                    ]
                elif zone_search and source == "MAERSK_AIR":
                    result = find_maersk_air_lanes_by_zone(snapshot, from_zone, to_zone, service)
                    result["zoneSearch"] = True
                    result["lanes"] = [
                        {**lane, "quote": calculate_maersk_air_quote(lane, cargo_weight, volumetric_weight)}
                        for lane in result["lanes"]
                    ]
                elif zone_search and source == "MAERSK_OCEAN":
                    result = find_maersk_ocean_routes(
                        snapshot,
                        "",
                        "",
                        "",
                        "",
                        service,
                        query.get("equipment_type", [""])[0],
                        from_zone,
                        to_zone,
                    )
                    customs_lines_value = _query_number(
                        {"customs_lines": query.get("customs_lines", ["10"])},
                        "customs_lines",
                    )
                    if not customs_lines_value.is_integer() or customs_lines_value < 1:
                        raise ValueError("Customs lines must be a positive whole number.")
                    result = {
                        "matchType": result["matchType"],
                        "originZone": from_zone,
                        "destinationZone": to_zone,
                        "zoneSearch": True,
                        "lanes": [
                            calculate_maersk_ocean_route(
                                route,
                                service,
                                cargo_weight,
                                volumetric_weight,
                                int(customs_lines_value),
                            )
                            for route in result["routes"]
                        ],
                    }
                elif source == "TNT":
                    result = find_tnt_lanes(
                        snapshot,
                        query.get("from_country", [""])[0],
                        query.get("to_country", [""])[0],
                        query.get("service", [""])[0],
                    )
                    result["lanes"] = [
                        {
                            **lane,
                            "quote": calculate_tnt_quote(
                                lane, snapshot["rateWeights"], cargo_weight, volumetric_weight
                            ),
                        }
                        for lane in result["lanes"]
                    ]
                elif source == "DHL":
                    result = find_dhl_lanes(
                        snapshot,
                        query.get("from_country", [""])[0],
                        query.get("to_country", [""])[0],
                        query.get("service", [""])[0],
                    )
                    fuel_rates = _read_fuel_rates()["rates"]
                    fuel_rate = dhl_fuel_rate(fuel_rates)
                    result["lanes"] = [
                        {
                            **lane,
                            "quote": calculate_dhl_quote(
                                lane, snapshot["rateWeights"], cargo_weight, _query_number(query, "volumetric_weight"), fuel_rate
                            ),
                        }
                        for lane in result["lanes"]
                    ]
                elif source == "MAERSK_AIR":
                    result = find_maersk_air_lanes(
                        snapshot,
                        query.get("from_country", [""])[0],
                        query.get("to_country", [""])[0],
                        query.get("service", [""])[0],
                        query.get("from_postal", [""])[0],
                        query.get("to_postal", [""])[0],
                    )
                    result["lanes"] = [
                        {
                            **lane,
                            "quote": calculate_maersk_air_quote(
                                lane, cargo_weight, volumetric_weight
                            ),
                        }
                        for lane in result["lanes"]
                    ]
                elif source == "MAERSK_OCEAN":
                    result = find_maersk_ocean_routes(
                        snapshot,
                        query.get("from_country", [""])[0],
                        query.get("from_postal", [""])[0],
                        query.get("to_country", [""])[0],
                        query.get("to_postal", [""])[0],
                        service,
                        query.get("equipment_type", [""])[0],
                    )
                    customs_lines_value = _query_number(
                        {"customs_lines": query.get("customs_lines", ["10"])},
                        "customs_lines",
                    )
                    if not customs_lines_value.is_integer() or customs_lines_value < 1:
                        raise ValueError("Customs lines must be a positive whole number.")
                    result = {
                        "matchType": result["matchType"],
                        "lanes": [
                            calculate_maersk_ocean_route(
                                route,
                                service,
                                cargo_weight,
                                volumetric_weight,
                                int(customs_lines_value),
                            )
                            for route in result["routes"]
                        ],
                    }
                elif source == "DSV":
                    loading_meter = _query_number(query, "loading_meter")
                    result = find_lanes(
                        snapshot,
                        query.get("from_country", [""])[0],
                        query.get("from_postal", [""])[0],
                        query.get("to_country", [""])[0],
                        query.get("to_postal", [""])[0],
                        query.get("include_inactive", ["false"])[0].lower() == "true",
                    )
                    result["lanes"] = [
                        {
                            **lane,
                            "quote": calculate_quote(lane, cargo_weight, loading_meter, volumetric_weight),
                        }
                        for lane in result["lanes"]
                    ]
                else:
                    raise ValueError("Select TNT, DSV, DHL, Maersk AIR, or Maersk Sea.")
                _send_json(self, result)
            except ValueError as error:
                _send_json(self, {"error": str(error)}, 400)
            except FileNotFoundError:
                _send_json(self, {"error": "No lane file is available for this month."}, 404)
            return
        self._send_static(request.path)

    def do_POST(self) -> None:
        request = urlparse(self.path)
        if request.path == "/api/fuel-rates":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 4096:
                    raise ValueError("Submit a valid fuel-rate update.")
                payload = json.loads(self.rfile.read(length))
                updated = _validated_fuel_rates(payload)
                updated["updatedAt"] = datetime.now().astimezone().isoformat(timespec="minutes")
                temporary_path = FUEL_RATES_PATH.with_suffix(".tmp")
                temporary_path.write_text(json.dumps(updated, ensure_ascii=False), encoding="utf-8")
                os.replace(temporary_path, FUEL_RATES_PATH)
                _send_json(self, updated)
            except (OSError, json.JSONDecodeError, ValueError) as error:
                _send_json(self, {"error": str(error)}, 400)
            return
        if request.path != "/api/import":
            _send_json(self, {"error": "Not found."}, 404)
            return
        query = parse_qs(request.query)
        source = query.get("source", ["DSV"])[0].upper()
        month = query.get("month", [""])[0]
        try:
            month_dir = _month_path(source, month)
        except ValueError as error:
            _send_json(self, {"error": str(error)}, 400)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_UPLOAD_BYTES:
            _send_json(self, {"error": "Upload a workbook smaller than 20 MB."}, 413)
            return

        content = self.rfile.read(length)
        file_name = unquote(self.headers.get("X-File-Name", "lane-details.xlsx"))
        try:
            if source == "DSV" and file_name.lower().endswith(".xlsx"):
                snapshot = parse_workbook(content)
            elif source == "TNT" and file_name.lower().endswith(".xlsb"):
                snapshot = parse_tnt_workbook(content)
            elif source == "DHL" and file_name.lower().endswith(".xlsx"):
                snapshot = parse_dhl_workbook(content)
            elif source == "MAERSK_AIR" and file_name.lower().endswith(".xlsb"):
                snapshot = parse_maersk_air_workbook(content)
            elif source == "MAERSK_OCEAN" and file_name.lower().endswith(".xlsb"):
                snapshot = parse_maersk_ocean_workbook(content)
            elif source not in SOURCES:
                raise WorkbookError("Select TNT, DSV, DHL, Maersk AIR, or Maersk Sea before importing.")
            else:
                extension = ".xlsb" if source in {"TNT", "MAERSK_AIR", "MAERSK_OCEAN"} else ".xlsx"
                raise WorkbookError(f"{source} imports require a {extension} workbook.")
        except WorkbookError as error:
            _send_json(self, {"error": str(error)}, 400)
            return

        month_dir.mkdir(parents=True, exist_ok=True)
        metadata = {
            "source": source,
            "month": month,
            "fileName": file_name,
            "laneCount": len(snapshot["lanes"]),
            "countries": snapshot["countries"],
            "services": snapshot.get("services", []),
            "importedAt": datetime.now().astimezone().isoformat(timespec="minutes"),
        }
        snapshot_path = month_dir / "snapshot.json"
        metadata_path = month_dir / "metadata.json"
        workbook_path = month_dir / f"source{Path(file_name).suffix.lower()}"
        json_temp = month_dir / ".snapshot.tmp"
        metadata_temp = month_dir / ".metadata.tmp"
        workbook_temp = month_dir / ".source.tmp"
        try:
            with json_temp.open("w", encoding="utf-8") as file:
                json.dump({**metadata, **snapshot}, file, ensure_ascii=False, separators=(",", ":"))
            metadata_temp.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            workbook_temp.write_bytes(content)
            os.replace(workbook_temp, workbook_path)
            os.replace(json_temp, snapshot_path)
            os.replace(metadata_temp, metadata_path)
        except OSError:
            json_temp.unlink(missing_ok=True)
            metadata_temp.unlink(missing_ok=True)
            workbook_temp.unlink(missing_ok=True)
            _send_json(self, {"error": "Could not save this month's lane files."}, 500)
            return
        _send_json(self, metadata, 201)

    def _send_static(self, request_path: str) -> None:
        relative = {
            "/": Path("static/index.html"),
            "/static/styles.css": Path("static/styles.css"),
            "/static/app.js": Path("static/app.js"),
        }.get(request_path)
        if relative is None:
            self.send_error(404)
            return
        path = ROOT / relative
        try:
            content = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        content_type = "text/html; charset=utf-8" if path.suffix == ".html" else (
            "text/css; charset=utf-8" if path.suffix == ".css" else "text/javascript; charset=utf-8"
        )
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), AppHandler)
    print(f"Lane finder is listening on {host}:{port}")
    print(f"Open locally at http://127.0.0.1:{port}; on your network use this computer's IPv4 address.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nLane finder stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()