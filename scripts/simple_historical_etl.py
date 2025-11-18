#!/usr/bin/env python3
"""Simple historical ETL for RSE CSVs -> cleaned CSV + optional ES bulk index.

This minimal script:
- reads the three CSV files with simple french parsing (sep=';', decimal=',')
- melts year columns into rows: year, domaine, indicateur, valeur
- writes data/sncf_rse_clean_simple.csv
- optionally bulk-indexes into Elasticsearch when ELASTIC_ENDPOINT and ELASTIC_API_KEY are set

Opinion: keeps logic tiny and readable. No heavy abstractions.
"""
from __future__ import annotations

import os
import json
import hashlib
from datetime import datetime
from typing import List, Dict, Any

import pandas as pd
import requests


CSV_PATHS = [
    "data/indicateurs-rse-2016.csv",
    "data/indicateurs-dpef-rse-sncf-reseau-depuis-2018.csv",
    "data/bilans-des-emissions-de-gaz-a-effet-de-serre-sncf.csv",
]

# Enrichment constants: InfoGES factors (g CO2e per passenger-km) and default distances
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


def read_csv_french(path: str) -> pd.DataFrame:
    try:
        return pd.read_csv(path, sep=';', decimal=',', thousands=' ', encoding='utf-8', dtype=str)
    except Exception:
        return pd.read_csv(path, sep=';', decimal=',', thousands=' ', encoding='latin-1', dtype=str)


def find_year_cols(df: pd.DataFrame) -> List[str]:
    years = [c for c in df.columns if c.strip().isdigit() and len(c.strip()) == 4]
    if years:
        return years
    # fallback: columns starting with 20
    return [c for c in df.columns if c.strip().startswith('20')]


def melt_df(df: pd.DataFrame, source_file: str) -> List[Dict[str, Any]]:
    years = find_year_cols(df)
    rows: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        # heuristics: find domaine and indicateur columns
        domaine = None
        indic = None
        for k in df.columns:
            kl = k.lower()
            if not domaine and ('famille' in kl or 'thème' in kl or 'thèmes' in kl):
                domaine = r.get(k)
            if not indic and ('indicateur' in kl or 'indicateurs' in kl):
                indic = r.get(k)
        for y in years:
            val = r.get(y)
            if val is None or str(val).strip() == '' or str(val).strip().lower() in ('nc', 'nd'):
                continue
            # normalize year and ingested timestamp, and add an @timestamp usable by Kibana
            year_val = int(y) if str(y).isdigit() else y
            ingested = datetime.utcnow().isoformat() + 'Z'
            doc: Dict[str, Any] = {
                'source_file': os.path.basename(source_file),
                'year': year_val,
                'domaine': domaine,
                'indicateur': indic,
                'valeur_raw': val,
                'ingested_at': ingested,
            }
            # Provide a consistent @timestamp for time-based dashboards:
            # - if we have a numeric year, use start of that year (YYYY-01-01T00:00:00Z)
            # - otherwise fallback to the ingestion time (UTC, Z)
            try:
                if isinstance(year_val, int):
                    doc['@timestamp'] = f"{year_val:04d}-01-01T00:00:00Z"
                else:
                    doc['@timestamp'] = ingested
            except Exception:
                doc['@timestamp'] = ingested
            # attempt to extract geo coordinates if present in the row
            lat = None
            lon = None
            for cand in ('lat', 'latitude'):
                if cand in df.columns and pd.notna(r.get(cand)):
                    try:
                        lat = float(r.get(cand))
                    except Exception:
                        lat = None
            for cand in ('lon', 'longitude'):
                if cand in df.columns and pd.notna(r.get(cand)):
                    try:
                        lon = float(r.get(cand))
                    except Exception:
                        lon = None
            if lat is not None and lon is not None:
                doc['geo_point'] = {'lat': lat, 'lon': lon}

            # try to infer transport mode from domaine or indicateur text
            mode = None
            text_candidates = ' '.join(filter(None, [str(domaine or ''), str(indic or '')])).upper()
            for m in INFOGES_FACTORS_G_PER_VOY_KM.keys():
                if m in text_candidates:
                    mode = m
                    break
            # fallback: heuristic keywords
            if not mode:
                if 'TGV' in text_candidates:
                    mode = 'TGV'
                elif 'TER' in text_candidates:
                    mode = 'TER'
                elif 'TRANSILIEN' in text_candidates or 'RER' in text_candidates:
                    mode = 'TRANSILIEN'
                elif 'INTERCITE' in text_candidates or 'INTERCITES' in text_candidates:
                    mode = 'INTERCITES'
                elif 'AUTOCAR' in text_candidates or 'BUS' in text_candidates:
                    mode = 'AUTOCAR'
                elif 'VOITURE' in text_candidates or 'CAR' in text_candidates:
                    mode = 'VOITURE_LONGUE_DISTANCE'

            if mode:
                dist = DEFAULT_DISTANCE_KM_BY_MODE.get(mode)
                if dist:
                    doc['distance_km_est'] = float(dist)
                    factor = INFOGES_FACTORS_G_PER_VOY_KM.get(mode)
                    if factor:
                        doc['co2_g_est'] = float(factor) * float(dist)
                        doc['co2_unit'] = 'gCO2e per voyage (est)'
                        doc['co2_method'] = 'infoges_factor*distance_default'

            rows.append(doc)
    return rows


def bulk_index(docs: List[Dict[str, Any]], endpoint: str, api_key: str, index: str = 'rse_indicateurs') -> None:
    if not docs:
        print('no docs to push')
        return
    lines = []
    for d in docs:
        # deterministic id
        key = f"{d.get('source_file','')}/{d.get('indicateur','')}/{d.get('year','')}"
        _id = hashlib.md5(key.encode('utf-8')).hexdigest()
        lines.append(json.dumps({"index": {"_index": index, "_id": _id}}))
        lines.append(json.dumps(d, default=str))
    payload = '\n'.join(lines) + '\n'
    headers = {'Authorization': f"ApiKey {api_key}", 'Content-Type': 'application/x-ndjson'}
    url = endpoint.rstrip('/') + '/_bulk'
    resp = requests.post(url, headers=headers, data=payload, timeout=60)
    resp.raise_for_status()
    j = resp.json()
    if j.get('errors'):
        print('bulk finished with errors')
    else:
        print(f'indexed {len(docs)} docs into {index}')


def main():
    all_docs: List[Dict[str, Any]] = []
    for p in CSV_PATHS:
        if not os.path.exists(p):
            print(f'skipping missing {p}')
            continue
        df = read_csv_french(p)
        docs = melt_df(df, p)
        print(f'prepared {len(docs)} docs from {p}')
        all_docs.extend(docs)

    # write cleaned CSV
    out = 'data/sncf_rse_clean_simple.csv'
    if all_docs:
        pd.DataFrame(all_docs).to_csv(out, index=False)
        print('wrote', out)
    else:
        print('no docs prepared')

    # optional push
    endpoint = os.getenv('ELASTIC_ENDPOINT')
    api_key = os.getenv('ELASTIC_API_KEY')
    if endpoint and api_key:
        bulk_index(all_docs, endpoint, api_key, index='rse_indicateurs')
    else:
        print('ELASTIC_ENDPOINT or ELASTIC_API_KEY not set: skipping push')


if __name__ == '__main__':
    main()
