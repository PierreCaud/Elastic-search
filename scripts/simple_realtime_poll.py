#!/usr/bin/env python3
"""Minimal Navitia poller -> enrich -> optional ES bulk index.

Usage:
  - put NAVITIA_TOKEN in environment or .env
  - put ELASTIC_ENDPOINT and ELASTIC_API_KEY in env to enable push
  - put a list of stop_area ids in data/all_stations.txt (one per line)

Example:
  python3 scripts/simple_realtime_poll.py --limit 3 --push
"""
from __future__ import annotations

import os
import json
import hashlib
from datetime import datetime
from typing import List, Dict, Any

import requests

NAV_BASE = 'https://api.sncf.com/v1/coverage/sncf'

# Simple InfoGES factors (g CO2e per passenger-km) and distance defaults (km) per commercial_mode
INFOGES_FACTORS_G_PER_VOY_KM = {
    'TGV': 2.7,
    'TER': 19.4,
    'TRANSILIEN': 6.3,
    'INTERCITES': 5.1,
    'AUTOCAR': 33.0,
    'VOITURE_LONGUE_DISTANCE': 61.0,
}

DEFAULT_DISTANCE_KM_BY_MODE = {
    'TGV': 200,
    'TER': 50,
    'TRANSILIEN': 30,
    'INTERCITES': 150,
    'AUTOCAR': 100,
    'VOITURE_LONGUE_DISTANCE': 200,
}


def load_stations(path: str = 'data/all_stations.txt') -> List[str]:
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip()]


def fetch_departures(stop_area: str, token: str, limit: int = 10) -> List[Dict[str, Any]]:
    url = f"{NAV_BASE}/stop_areas/{stop_area}/departures?count={limit}"
    resp = requests.get(url, auth=(token, ''))
    resp.raise_for_status()
    js = resp.json()
    return js.get('departures', [])


def build_doc(dep: Dict[str, Any], stop_area: str) -> Dict[str, Any]:
    info = dep.get('display_informations', {})
    stop_dt = dep.get('stop_date_time', {})
    nav_id = dep.get('id')
    doc = {
        'stop_area': stop_area,
        'gare': dep.get('stop_point', {}).get('stop_area', {}).get('name'),
        'ligne': info.get('code'),
        'type': info.get('commercial_mode'),
        'scheduled': stop_dt.get('departure_date_time'),
        'retrieved_at': datetime.utcnow().isoformat() + 'Z',
        # helpful for Kibana/Elasticsearch time-based index patterns
        '@timestamp': datetime.utcnow().isoformat() + 'Z',
        'navitia': dep,
    }
    # enrichment: geo_point, distance estimate, co2 estimate
    # coordinate lookup: try several plausible places
    coord = None
    sp = dep.get('stop_point', {})
    if sp:
        # direct coord on stop_point
        coord = sp.get('coord')
        # or on stop_point.stop_area
        if not coord:
            sa = sp.get('stop_area') or {}
            coord = sa.get('coord')
    if coord and isinstance(coord, dict):
        try:
            lat = float(coord.get('lat') or coord.get('latitude'))
            lon = float(coord.get('lon') or coord.get('longitude'))
            doc['geo_point'] = {'lat': lat, 'lon': lon}
        except Exception:
            # ignore malformed coords
            pass

    mode = (info.get('commercial_mode') or '').upper() if info.get('commercial_mode') else None
    if mode:
        # distance estimate (fallback to defaults)
        dist = None
        # if navitia provides a distance on the departure (rare), try it
        # fallback to default per mode
        dist = DEFAULT_DISTANCE_KM_BY_MODE.get(mode)
        if dist:
            doc['distance_km_est'] = float(dist)
            factor = INFOGES_FACTORS_G_PER_VOY_KM.get(mode)
            if factor:
                doc['co2_g_est'] = float(factor) * float(dist)
                doc['co2_unit'] = 'gCO2e per voyage (est)'
                doc['co2_method'] = 'infoges_factor*distance_default'
    # deterministic id: optionally preserve navitia id for de-duplication.
    # By default we do NOT set an _id so Elasticsearch will assign a new id
    # for each ingestion (preserve historical events). To keep the old
    # behaviour (overwrite/update by navitia id), set environment
    # PRESERVE_NAVITIA_ID=1 or PRESERVE_NAVITIA_ID=true.
    try:
        preserve = os.getenv('PRESERVE_NAVITIA_ID', '0').lower() in ('1', 'true')
    except Exception:
        preserve = False
    if preserve:
        if nav_id:
            doc['_id'] = nav_id
        else:
            key = f"{stop_area}|{doc['scheduled']}|{doc.get('ligne','') }"
            doc['_id'] = hashlib.md5(key.encode('utf-8')).hexdigest()
    return doc


def bulk_index(docs: List[Dict[str, Any]], endpoint: str, api_key: str, index: str = 'rse_live') -> None:
    if not docs:
        print('no docs to push')
        return
    lines = []
    for d in docs:
        _id = d.pop('_id', None)
        header = {"index": {"_index": index}}
        # only include _id when it's a non-empty value to avoid sending null
        if _id:
            header["index"]["_id"] = _id
        lines.append(json.dumps(header))
        lines.append(json.dumps(d, default=str))
    payload = '\n'.join(lines) + '\n'
    headers = {'Authorization': f"ApiKey {api_key}", 'Content-Type': 'application/x-ndjson'}
    url = endpoint.rstrip('/') + '/_bulk'
    try:
        resp = requests.post(url, headers=headers, data=payload, timeout=60)
    except Exception as exc:
        print(f'bulk request failed: {exc}')
        return
    # always try to print status for debugging
    try:
        status = resp.status_code
        text_preview = resp.text[:1000]
    except Exception:
        status = None
        text_preview = '<unreadable response>'
    if status and status >= 400:
        print(f'bulk request returned status={status}, resp_preview={text_preview}')
        try:
            print('full response:', resp.text)
        except Exception:
            pass
        return
    try:
        j = resp.json()
    except Exception:
        print('could not decode bulk response as json; resp preview:', text_preview)
        return
    if j.get('errors'):
        # print a small summary of the first errors to help debugging
        err_samples = []
        for it in j.get('items', [])[:5]:
            idx = it.get('index') or {}
            if idx.get('error'):
                err_samples.append(idx.get('error'))
        print(f'bulk finished with errors; sample errors: {err_samples}')
        print('bulk response (truncated):', json.dumps(j)[:1000])
    # summarise created/updated counts when possible
    try:
        created = 0
        updated = 0
        failed = 0
        for it in j.get('items', []):
            op = list(it.keys())[0]
            status = (it.get(op) or {}).get('status', 0)
            if status in (200, 201):
                # 201 = created, 200 = updated
                if status == 201:
                    created += 1
                else:
                    updated += 1
            else:
                failed += 1
        print(f'bulk summary: created={created}, updated={updated}, failed={failed}')
    except Exception:
        pass
    else:
        print(f'indexed {len(docs)} docs into {index}; bulk_status={status}')


def main(limit: int = 5, push: bool = False):
    token = os.getenv('NAVITIA_TOKEN')
    if not token:
        raise SystemExit('NAVITIA_TOKEN not set in env')
    stations = load_stations()
    if not stations:
        print('no stations file found (data/all_stations.txt) or it is empty')
        return
    all_docs: List[Dict[str, Any]] = []
    for s in stations:
        try:
            deps = fetch_departures(s, token, limit=limit)
        except Exception as e:
            print(f'error fetching {s}:', e)
            continue
        for d in deps:
            doc = build_doc(d, s)
            all_docs.append(doc)

    print(f'prepared {len(all_docs)} realtime docs')
    out = 'data/navitia_live_simple.jsonl'
    if all_docs:
        with open(out, 'w', encoding='utf-8') as f:
            for doc in all_docs:
                f.write(json.dumps(doc, default=str) + '\n')
        print('wrote', out)

    endpoint = os.getenv('ELASTIC_ENDPOINT')
    api_key = os.getenv('ELASTIC_API_KEY')
    if push and endpoint and api_key:
        bulk_index([dict(d) for d in all_docs], endpoint, api_key, index='rse_live')
    elif push:
        print('push requested but ELASTIC_ENDPOINT/ELASTIC_API_KEY not set')


if __name__ == '__main__':
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument('--limit', type=int, default=5, help='departures per station')
    p.add_argument('--push', action='store_true', help='push to Elasticsearch if credentials present')
    args = p.parse_args()
    main(limit=args.limit, push=args.push)
