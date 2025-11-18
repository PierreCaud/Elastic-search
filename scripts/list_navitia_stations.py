#!/usr/bin/env python3
"""List Navitia stop_area ids and write them to data/all_stations.txt.

This helper attempts to discover stop_area ids using the Navitia API. It will try
several endpoints and paginate when possible. You can supply an optional bbox to
limit to a region (recommended) or a text query (e.g. 'Paris').

Usage:
  python3 scripts/list_navitia_stations.py --query Paris
  python3 scripts/list_navitia_stations.py --bbox "-5.0,41.0,9.7,51.5"  # France bbox

The script writes `data/all_stations.txt` with one stop_area id per line.
"""
from __future__ import annotations

import os
import time
import argparse
from typing import List

import requests
from requests.auth import HTTPBasicAuth


def load_dotenv_if_exists(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip().strip('"').strip("'")
                os.environ.setdefault(k.strip(), v)
    except Exception:
        pass


def try_endpoint(url: str, token: str, params: dict) -> dict:
    try:
        r = requests.get(url, auth=HTTPBasicAuth(token, ""), params=params, timeout=20)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        print(f"Request failed for {url} with params={params}: {exc}")
        return {}


def extract_ids_from_response(js: dict) -> List[str]:
    ids = []
    # Navitia can return stop_areas or places; handle both
    if not js:
        return ids
    if "stop_areas" in js:
        for sa in js.get("stop_areas", []):
            sid = sa.get("id")
            if sid:
                ids.append(sid)
    if "places" in js:
        for p in js.get("places", []):
            # places may embed a stop_area object
            if p.get("embedded_type") == "stop_area":
                sid = p.get("id")
                if sid:
                    ids.append(sid)
            # or have a stop_area field
            if p.get("stop_area") and isinstance(p.get("stop_area"), dict):
                sid = p.get("stop_area", {}).get("id")
                if sid:
                    ids.append(sid)
    # also check top-level 'stop_points' -> their stop_area id
    if "stop_points" in js:
        for sp in js.get("stop_points", []):
            sa = sp.get("stop_area") or {}
            sid = sa.get("id")
            if sid:
                ids.append(sid)
    return ids


def paginate_and_collect(base_url: str, token: str, params: dict, max_pages: int = 50) -> List[str]:
    collected = []
    params = params.copy()
    # try count param
    params.setdefault("count", 100)
    page = 0
    while page < max_pages:
        page += 1
        params["start_page"] = page
        js = try_endpoint(base_url, token, params)
        ids = extract_ids_from_response(js)
        if not ids:
            break
        for i in ids:
            if i not in collected:
                collected.append(i)
        # naive stop: if fewer results than requested, end
        if len(ids) < int(params.get("count", 100)):
            break
        time.sleep(0.2)
    return collected


def main(argv: List[str] | None = None) -> int:
    load_dotenv_if_exists()
    parser = argparse.ArgumentParser()
    parser.add_argument("--bbox", help='Bounding box as "minlon,minlat,maxlon,maxlat"')
    parser.add_argument("--query", help="Text query (e.g. Paris)")
    parser.add_argument("--out", default="data/all_stations.txt", help="Output file path")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of station ids (0 = all)")
    args = parser.parse_args(argv)

    token = os.getenv("NAVITIA_TOKEN")
    if not token:
        print("NAVITIA_TOKEN not set in environment or .env")
        return 2

    candidates = []

    # Try first: /coverage/sncf/stop_areas
    base = "https://api.sncf.com/v1/coverage/sncf/stop_areas"
    params = {}
    if args.bbox:
        params["bbox"] = args.bbox
    if args.query:
        params["q"] = args.query
    print(f"Trying {base} ...")
    ids = paginate_and_collect(base, token, params)
    candidates.extend(ids)

    # If none found, try /coverage/sncf/places?type=stop_area
    if not candidates:
        base2 = "https://api.sncf.com/v1/coverage/sncf/places"
        params2 = {"type": "stop_area", "count": 100}
        if args.bbox:
            params2["bbox"] = args.bbox
        if args.query:
            params2["q"] = args.query
        print(f"Trying {base2} ...")
        ids2 = paginate_and_collect(base2, token, params2)
        candidates.extend(ids2)

    # As fallback, try searching stop_points
    if not candidates:
        base3 = "https://api.sncf.com/v1/coverage/sncf/stop_points"
        params3 = {"count": 100}
        if args.bbox:
            params3["bbox"] = args.bbox
        if args.query:
            params3["q"] = args.query
        print(f"Trying {base3} ...")
        ids3 = paginate_and_collect(base3, token, params3)
        candidates.extend(ids3)

    # Deduplicate and optionally limit
    unique = []
    for c in candidates:
        if c not in unique:
            unique.append(c)
        if args.limit and len(unique) >= args.limit:
            break

    if not unique:
        print("No stop_area ids discovered. Try a bbox or a broader query (e.g. 'Paris').")
        return 1

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        for u in unique:
            fh.write(u + "\n")

    print(f"Wrote {len(unique)} stop_area ids to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
