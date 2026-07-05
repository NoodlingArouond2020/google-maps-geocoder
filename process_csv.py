"""Command-line CSV geocoding (no GUI)."""

import argparse
from datetime import datetime
from pathlib import Path

from csv_handler import read_coordinates, write_results
from geocode_service import geocode_coordinates, get_api_key_from_env

APP_DIR = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert lat/lng CSV to addresses with Google Maps links.")
    parser.add_argument("input_csv", type=Path, help="Input CSV with latitude and longitude")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output CSV path (defaults to this folder with timestamp)",
    )
    parser.add_argument("--api-key", default=get_api_key_from_env(), help="Google Maps Geocoding API key")
    parser.add_argument(
        "--no-scrape",
        action="store_true",
        help="Skip Google Maps scraping (uses API or Nominatim only)",
    )
    args = parser.parse_args()

    if not args.input_csv.exists():
        raise SystemExit(f"Input file not found: {args.input_csv}")

    if args.output is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        args.output = APP_DIR / f"{args.input_csv.stem}_geocoded_{timestamp}.xlsx"

    coordinates = list(read_coordinates(args.input_csv))
    print(f"Processing {len(coordinates)} coordinate(s)...")

    def progress(index: int, total: int, result) -> None:
        print(f"[{index}/{total}] {result.address} ({result.source})")

    results = geocode_coordinates(
        iter(coordinates),
        api_key=args.api_key,
        use_scraping=not args.no_scrape,
        on_progress=progress,
    )

    write_results(args.output, results)
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
