"""CSV import/export for latitude/longitude input and address output."""

import csv
import re
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse, urlunparse

from geocode_service import GeocodeResult

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

LAT_ALIASES = {
    "latitude", "lat", "y", "latitud", "latitude_deg", "lat_deg",
}
LON_ALIASES = {
    "longitude", "lon", "lng", "long", "x", "longitud", "longitude_deg", "lon_deg",
}


def normalize_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.strip().lower())


def find_column(headers: list[str], aliases: set[str]) -> int | None:
    normalized = [normalize_header(h) for h in headers]
    for index, header in enumerate(normalized):
        if header in aliases:
            return index
    return None


def parse_float(value: str) -> float | None:
    if value is None:
        return None
    cleaned = str(value).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def read_coordinates(csv_path: Path) -> Iterator[tuple[float, float]]:
    """Read latitude/longitude pairs from a CSV file."""
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        rows = list(reader)

    if not rows:
        raise ValueError("CSV file is empty.")

    headers = rows[0]
    lat_index = find_column(headers, LAT_ALIASES)
    lon_index = find_column(headers, LON_ALIASES)

    if lat_index is not None and lon_index is not None:
        data_rows = rows[1:]
        start_row = 2
    elif len(headers) >= 2 and parse_float(headers[0]) is not None and parse_float(headers[1]) is not None:
        lat_index, lon_index = 0, 1
        data_rows = rows
        start_row = 1
    elif len(headers) >= 2:
        lat_index, lon_index = 0, 1
        data_rows = rows[1:]
        start_row = 2
    else:
        raise ValueError(
            "Could not find latitude/longitude columns. "
            "Use headers like 'latitude' and 'longitude', or put lat in column 1 and lon in column 2."
        )

    for row_number, row in enumerate(data_rows, start=start_row):
        if not row or all(not cell.strip() for cell in row):
            continue

        if len(row) <= max(lat_index, lon_index):
            raise ValueError(f"Row {row_number} is missing latitude or longitude values.")

        latitude = parse_float(row[lat_index])
        longitude = parse_float(row[lon_index])

        if latitude is None or longitude is None:
            raise ValueError(f"Row {row_number} has invalid latitude or longitude.")

        if not (-90 <= latitude <= 90):
            raise ValueError(f"Row {row_number}: latitude must be between -90 and 90.")
        if not (-180 <= longitude <= 180):
            raise ValueError(f"Row {row_number}: longitude must be between -180 and 180.")

        yield latitude, longitude


def normalize_maps_url(url: str) -> str:
    """
    Encode commas in URLs so CSV exports are not quoted and Excel auto-links them.

    Also strips tracking query params for shorter links.
    """
    parsed = urlparse(url)
    path = parsed.path.replace(",", "%2C")
    query = parsed.query.replace(",", "%2C") if parsed.query else ""
    if query:
        query = "&".join(part for part in query.split("&") if not part.startswith("g_ep="))
    return urlunparse((parsed.scheme, parsed.netloc, path, parsed.params, query, parsed.fragment))


def extract_url_from_cell(value: str) -> str:
    """Pull a URL out of a plain link or Excel HYPERLINK formula text."""
    value = value.strip()
    if value.startswith("=HYPERLINK("):
        match = re.search(r'=HYPERLINK\("([^"]+)"', value, re.IGNORECASE)
        if match:
            return normalize_maps_url(match.group(1).replace('""', '"'))
    if value.startswith("http://") or value.startswith("https://"):
        return normalize_maps_url(value)
    return value


HYPERLINK_LABEL = "Open in Google Maps"
LINK_FONT = Font(color="0563C1", underline="single")


def write_results_xlsx(output_path: Path, results: list[GeocodeResult]) -> None:
    """Write results to Excel with native clickable hyperlinks."""
    if not OPENPYXL_AVAILABLE:
        raise RuntimeError("openpyxl is required for Excel export. Run: pip install openpyxl")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Geocoded Addresses"
    worksheet.append(["Address", "Google Maps Link"])
    worksheet.column_dimensions["A"].width = 80
    worksheet.column_dimensions["B"].width = 22

    for result in results:
        url = normalize_maps_url(result.maps_url)
        row = worksheet.max_row + 1
        worksheet.cell(row=row, column=1, value=result.address)
        link_cell = worksheet.cell(row=row, column=2, value=HYPERLINK_LABEL)
        link_cell.hyperlink = url
        link_cell.font = LINK_FONT

    workbook.save(output_path)


def write_results_csv(output_path: Path, results: list[GeocodeResult]) -> None:
    """
    Write results to CSV with plain https URLs (no formulas).

    URLs are comma-encoded so Excel does not wrap them in quotes and auto-links work.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(["Address", "Google Maps Link"])

        for result in results:
            writer.writerow([
                result.address,
                normalize_maps_url(result.maps_url),
            ])


def write_results(output_path: Path, results: list[GeocodeResult]) -> None:
    """Write geocoding results using the best format for the file extension."""
    suffix = output_path.suffix.lower()
    if suffix in {".xlsx", ".xlsm"}:
        write_results_xlsx(output_path, results)
    elif suffix == ".csv":
        write_results_csv(output_path, results)
    else:
        write_results_xlsx(output_path.with_suffix(".xlsx"), results)


def convert_csv_links_to_xlsx(csv_path: Path, xlsx_path: Path | None = None) -> Path:
    """Convert an existing output CSV (with broken formula links) to clickable Excel."""
    if xlsx_path is None:
        xlsx_path = csv_path.with_suffix(".xlsx")

    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        rows = list(reader)

    if not rows:
        raise ValueError("CSV file is empty.")

    results: list[GeocodeResult] = []
    for row in rows[1:]:
        if len(row) < 2 or not row[0].strip():
            continue
        results.append(
            GeocodeResult(
                latitude=0.0,
                longitude=0.0,
                address=row[0].strip(),
                maps_url=extract_url_from_cell(row[1]),
                source="converted",
            )
        )

    write_results_xlsx(xlsx_path, results)
    return xlsx_path
