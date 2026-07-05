"""Reverse geocoding: Google Maps API, Playwright scrape, and Nominatim fallback."""

import os
import re
import time
from dataclasses import dataclass
from typing import Callable, Iterator, Optional
from urllib.parse import quote

import requests

try:
    from playwright.sync_api import Browser, Page, Playwright, TimeoutError as PlaywrightTimeout, sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    Browser = Page = Playwright = None  # type: ignore[misc, assignment]


@dataclass
class GeocodeResult:
    latitude: float
    longitude: float
    address: str
    maps_url: str
    source: str


def build_maps_url(latitude: float, longitude: float, place_id: Optional[str] = None) -> str:
    """Build a Google Maps URL for the coordinates."""
    if place_id:
        return f"https://www.google.com/maps/place/?q=place_id:{place_id}"
    return f"https://www.google.com/maps/search/?api=1&query={latitude},{longitude}"


def geocode_google_api(
    latitude: float,
    longitude: float,
    api_key: str,
) -> Optional[GeocodeResult]:
    """Reverse geocode using the Google Geocoding API."""
    url = "https://maps.googleapis.com/maps/api/geocode/json"
    params = {"latlng": f"{latitude},{longitude}", "key": api_key}

    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        raise RuntimeError(f"Google API request failed: {exc}") from exc

    if data.get("status") != "OK" or not data.get("results"):
        return None

    result = data["results"][0]
    place_id = result.get("place_id")
    address = result.get("formatted_address", "")

    return GeocodeResult(
        latitude=latitude,
        longitude=longitude,
        address=address,
        maps_url=build_maps_url(latitude, longitude, place_id),
        source="google_api",
    )


def geocode_nominatim(latitude: float, longitude: float) -> Optional[GeocodeResult]:
    """Free fallback reverse geocoding via OpenStreetMap Nominatim."""
    url = "https://nominatim.openstreetmap.org/reverse"
    params = {
        "lat": latitude,
        "lon": longitude,
        "format": "json",
        "addressdetails": 1,
    }
    headers = {"User-Agent": "LatLngToAddressApp/1.0"}

    try:
        response = requests.get(url, params=params, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        return None

    address = data.get("display_name")
    if not address:
        return None

    return GeocodeResult(
        latitude=latitude,
        longitude=longitude,
        address=address,
        maps_url=build_maps_url(latitude, longitude),
        source="nominatim",
    )


def _looks_like_raw_coordinates(text: str) -> bool:
    """True when scraped text is DMS/decimal coords, not a street address."""
    text = text.strip()
    if re.match(r"^-?\d+\.?\d*,\s*-?\d+\.?\d*$", text):
        return True
    if re.search(r"\d+°\d+'", text) or re.search(r"\d+\u00b0\d+'", text):
        return True
    return False


def _clean_address(text: str) -> str:
    """Normalize scraped address text."""
    return re.sub(r"\s+", " ", text).strip()


def _extract_address_button(page: Page) -> Optional[str]:
    """Read the address line from the place details panel."""
    try:
        address_button = page.locator('button[data-item-id="address"]').first
        if address_button.count() > 0:
            text = address_button.inner_text(timeout=5000).strip()
            if text and not _looks_like_raw_coordinates(text):
                return _clean_address(text)
    except Exception:
        pass

    try:
        address_div = page.locator('[data-item-id="address"] .fontBodyMedium').first
        if address_div.count() > 0:
            text = address_div.inner_text(timeout=3000).strip()
            if text and not _looks_like_raw_coordinates(text):
                return _clean_address(text)
    except Exception:
        pass

    return None


def _extract_address_from_page(page: Page) -> Optional[str]:
    """Try several selectors Google Maps uses for place names/addresses."""
    address = _extract_address_button(page)
    if address:
        return address

    for selector in ("h1.DUwDvf", "h1.fontHeadlineLarge", "div[role='main'] h1"):
        try:
            element = page.locator(selector).first
            if element.count() > 0:
                text = element.inner_text(timeout=3000).strip()
                if text and len(text) > 3 and not _looks_like_raw_coordinates(text):
                    return _clean_address(text)
        except Exception:
            continue

    try:
        title = page.title()
        if title and " - Google Maps" in title:
            candidate = title.replace(" - Google Maps", "").strip()
            if candidate and not candidate.startswith("Google Maps"):
                if not _looks_like_raw_coordinates(candidate):
                    return _clean_address(candidate)
    except Exception:
        pass

    return None


class GoogleMapsScraper:
    """Reuses one browser session while processing many coordinates."""

    def __init__(self) -> None:
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._page: Optional[Page] = None

    def __enter__(self) -> "GoogleMapsScraper":
        if not PLAYWRIGHT_AVAILABLE:
            raise RuntimeError("Playwright is not installed. Run: python -m playwright install chromium")

        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=True)
        context = self._browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        self._page = context.new_page()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    def scrape(self, latitude: float, longitude: float) -> Optional[GeocodeResult]:
        if not self._page:
            return None

        search_url = f"https://www.google.com/maps/search/{quote(f'{latitude},{longitude}')}"

        try:
            self._page.goto(search_url, wait_until="domcontentloaded", timeout=45000)
            self._page.wait_for_timeout(2500)

            try:
                self._page.wait_for_url(re.compile(r"google\.com/maps/(place|@)"), timeout=10000)
            except PlaywrightTimeout:
                pass

            maps_url = self._page.url
            if "google.com/maps" not in maps_url:
                maps_url = build_maps_url(latitude, longitude)
            elif "/search/" in maps_url:
                maps_url = f"https://www.google.com/maps/@{latitude},{longitude},17z"
            address = _extract_address_from_page(self._page)

            if not address or _looks_like_raw_coordinates(address):
                return GeocodeResult(
                    latitude=latitude,
                    longitude=longitude,
                    address="",
                    maps_url=maps_url if "google.com/maps" in maps_url else build_maps_url(latitude, longitude),
                    source="google_scrape_url_only",
                )

            return GeocodeResult(
                latitude=latitude,
                longitude=longitude,
                address=address,
                maps_url=maps_url if "google.com/maps" in maps_url else build_maps_url(latitude, longitude),
                source="google_scrape",
            )
        except PlaywrightTimeout:
            return None


def geocode_coordinate(
    latitude: float,
    longitude: float,
    api_key: Optional[str] = None,
    use_scraping: bool = True,
    delay_seconds: float = 1.0,
    scraper: Optional[GoogleMapsScraper] = None,
) -> GeocodeResult:
    """
    Reverse geocode a coordinate using the best available method.

    Uses Google API when available, Google Maps scraping for links/addresses,
    and OpenStreetMap Nominatim as an address fallback.
    """
    if api_key:
        result = geocode_google_api(latitude, longitude, api_key)
        if result:
            return result

    maps_url = build_maps_url(latitude, longitude)
    address = ""
    source = "fallback"

    if use_scraping and scraper:
        scraped = scraper.scrape(latitude, longitude)
        if scraped:
            maps_url = scraped.maps_url
            if scraped.address and not _looks_like_raw_coordinates(scraped.address):
                address = scraped.address
                source = scraped.source
            elif scraped.source == "google_scrape_url_only":
                source = "google_scrape_url_only"
            time.sleep(delay_seconds)
    elif use_scraping and PLAYWRIGHT_AVAILABLE:
        with GoogleMapsScraper() as single_scraper:
            scraped = single_scraper.scrape(latitude, longitude)
            if scraped:
                maps_url = scraped.maps_url
                if scraped.address and not _looks_like_raw_coordinates(scraped.address):
                    address = scraped.address
                    source = scraped.source
                elif scraped.source == "google_scrape_url_only":
                    source = "google_scrape_url_only"
                time.sleep(delay_seconds)

    if not address or _looks_like_raw_coordinates(address):
        nominatim = geocode_nominatim(latitude, longitude)
        if nominatim:
            address = nominatim.address
            source = "nominatim" if source == "fallback" else f"{source}+nominatim"
            time.sleep(min(delay_seconds, 1.1))

    if not address:
        address = f"{latitude}, {longitude}"

    return GeocodeResult(
        latitude=latitude,
        longitude=longitude,
        address=address,
        maps_url=maps_url,
        source=source,
    )


def geocode_coordinates(
    coordinates: Iterator[tuple[float, float]],
    api_key: Optional[str] = None,
    use_scraping: bool = True,
    delay_seconds: float = 1.0,
    on_progress: Optional[Callable[[int, int, GeocodeResult], None]] = None,
) -> list[GeocodeResult]:
    """Geocode many coordinates, reusing one browser when scraping."""
    coords = list(coordinates)
    results: list[GeocodeResult] = []
    total = len(coords)

    def report(index: int, result: GeocodeResult) -> None:
        if on_progress:
            on_progress(index, total, result)

    if use_scraping and PLAYWRIGHT_AVAILABLE and not api_key:
        with GoogleMapsScraper() as scraper:
            for index, (latitude, longitude) in enumerate(coords, start=1):
                result = geocode_coordinate(
                    latitude,
                    longitude,
                    api_key=api_key,
                    use_scraping=True,
                    delay_seconds=delay_seconds,
                    scraper=scraper,
                )
                results.append(result)
                report(index, result)
        return results

    for index, (latitude, longitude) in enumerate(coords, start=1):
        result = geocode_coordinate(
            latitude,
            longitude,
            api_key=api_key,
            use_scraping=use_scraping,
            delay_seconds=delay_seconds,
        )
        results.append(result)
        report(index, result)

    return results


def get_api_key_from_env() -> Optional[str]:
    """Read Google Maps API key from environment."""
    return os.environ.get("GOOGLE_MAPS_API_KEY") or os.environ.get("GOOGLE_API_KEY")
