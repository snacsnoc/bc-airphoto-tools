#!/usr/bin/env python3

# Hit the WIMSI POST endpoint directly to dump CSV search results
#
# The webform only accepts 10km search radius (client side validation)
# so be nice to this endpoint and be thankful theres no captcha

import argparse
from pathlib import Path
from typing import Dict, Any

import requests

WIMSI_CSV_URL = "https://a100.gov.bc.ca/pub/wimsi/AirphotoSearchResultsCSV"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; WIMSI CSV fetcher)",
    "Accept": "text/csv,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Origin": "https://a100.gov.bc.ca",
    "Referer": "https://a100.gov.bc.ca/pub/wimsi/AirphotoSearch",
}


def build_payload(args: argparse.Namespace) -> Dict[str, Any]:
    # Mirror the browser form fields so the CSV matches the UI export
    payload = {
        "queryType": args.query_type,
        "roll": args.roll or "",
        "frameExpression": args.frame_expression or "",
        "gridType": args.grid_type,
        "letterblock": args.letterblock or "",
        "mapsheet": args.mapsheet or "",
        "latLonType": args.lat_lon_type,
        "latDegrees": "",
        "latMinutes": "",
        "latSeconds": "",
        "lonDegrees": "",
        "lonMinutes": "",
        "lonSeconds": "",
        "latDD": "",
        "lonDD": "",
        "searchRadius1": args.primary_radius,
        "geographicalName": args.geographical_name or "",
        "searchRadius2": args.secondary_radius,
        "geogNameLatDD": args.lat if args.lat is not None else "",
        "geogNameLonDD": args.lon if args.lon is not None else "",
        "addressSearch": args.address_search or "",
        "searchRadiusAddress": args.address_radius,
        "addressLatDD": args.address_lat if args.address_lat is not None else "",
        "addressLonDD": args.address_lon if args.address_lon is not None else "",
        "address": args.address or "",
        "from": args.from_year,
        "to": args.to_year,
        "media": args.media,
        "thumbnail": str(args.include_thumbnail).lower(),
        "georeferenced": str(args.include_georeferenced).lower(),
        "sortBy": args.sort_by,
    }
    return payload


def fetch_csv(args: argparse.Namespace) -> Path:
    payload = build_payload(args)
    headers = DEFAULT_HEADERS.copy()
    if args.extra_header:
        for raw in args.extra_header:
            if ":" not in raw:
                raise ValueError(f"Invalid header override (expected Key: Value): {raw}")
            key, value = raw.split(":", 1)
            headers[key.strip()] = value.strip()
    
    response = requests.post(WIMSI_CSV_URL, headers=headers, data=payload, timeout=60)
    response.raise_for_status()
    
    output_path = Path(args.output).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(response.content)
    return output_path


def derive_default_output(args: argparse.Namespace) -> str:
    name = args.geographical_name or "airphotos"
    name_slug = "_".join(name.lower().split())
    return f"{name_slug}_airphotos_{args.secondary_radius}km.csv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch BC WIMSI Airphoto search results as CSV via POST."
    )
    parser.add_argument("--geographical-name", default="Gray Creek", help="Named place to search around")
    parser.add_argument("--lat", type=float, help="Latitude in decimal degrees (matches the location field from WIMSI)")
    parser.add_argument("--lon", type=float, help="Longitude in decimal degrees")
    parser.add_argument("--primary-radius", type=int, default=2, help="Address search radius (km)")
    parser.add_argument("--secondary-radius", type=int, default=10, help="Geographical-name search radius (km)")
    parser.add_argument("--query-type", default="geographicalName", choices=["geographicalName", "address", "grid", "rollFrame"], help="WIMSI query type")
    parser.add_argument("--grid-type", default="BCGS", help="Grid type when queryType=grid")
    parser.add_argument("--lat-lon-type", default="DMS", help="Lat/Lon input type (WIMSI form field)")
    parser.add_argument("--roll", help="Optional roll filter")
    parser.add_argument("--frame-expression", help="Optional frame expression")
    parser.add_argument("--letterblock", help="Optional grid letterblock")
    parser.add_argument("--mapsheet", help="Optional mapsheet")
    parser.add_argument("--address-search", help="Text for address search")
    parser.add_argument("--address", help="Exact address value")
    parser.add_argument("--address-radius", type=int, default=2, help="Address search radius (km)")
    parser.add_argument("--address-lat", type=float, help="Address latitude (decimal degrees)")
    parser.add_argument("--address-lon", type=float, help="Address longitude (decimal degrees)")
    parser.add_argument("--from-year", type=int, default=1963, help="Earliest year to include")
    parser.add_argument("--to-year", type=int, default=2025, help="Latest year to include")
    parser.add_argument("--media", default="All", help="Media filter (All, Film, Digital, etc.)")
    parser.add_argument("--include-thumbnail", action="store_true", help="Set thumbnail=true on the request")
    parser.add_argument("--include-georeferenced", action="store_true", help="Set georeferenced=true on the request")
    parser.add_argument("--sort-by", default="year,roll,frame", help="Sort order string passed to WIMSI")
    parser.add_argument("--output", help="Destination CSV path (defaults to <name>_airphotos_<radius>km.csv)")
    parser.add_argument(
        "--extra-header",
        action="append",
        help="Optional extra HTTP header(s), format 'Key: Value'. Can repeat.",
    )
    args = parser.parse_args()
    
    if args.output is None:
        args.output = derive_default_output(args)
    return args


def main():
    args = parse_args()
    output_path = fetch_csv(args)
    print(f"Saved CSV to {output_path}")


if __name__ == "__main__":
    main()
