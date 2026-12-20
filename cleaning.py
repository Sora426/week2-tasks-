"""T4: shipment cleaning."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def _status(value: str) -> str:
    s = value.strip().lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if s == "canceled" else s


VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def _status(value: str) -> str:
    s = value.strip().lower().replace("-", "_").replace(" ", "_")
    return "cancelled" if s == "canceled" else s


VALID_STATUSES = {"created", "in_transit", "delivered", "cancelled", "lost"}


def clean_shipments(raw, carriers, cities):
    carrier_codes = {c["code"].strip().upper() for c in carriers}
    city_map = {}
    for canonical, aliases in cities.items():
        for name in [canonical, *aliases]:
            city_map[name.strip().casefold()] = canonical

    rejects = []          # (row, shipment_id, reason)
    latest = {}           # shipment_id -> (updated_at, row_number, record)
    for n, rec in enumerate(raw.to_dict("records"), start=1):
        sid = rec["shipment_id"].strip()
        if not sid:
            rejects.append((n, "", "MISSING_ID"))
            continue
        upd = parse_datetime(rec["updated_at"])
        # >= so that on a tie the later row wins
        if sid not in latest or upd >= latest[sid][0]:
            latest[sid] = (upd, n, rec)

    rows = []
    for sid, (upd, n, rec) in latest.items():
        reason, out = _validate(rec, sid, upd, carrier_codes, city_map)
        if reason:
            rejects.append((n, sid, reason))
        else:
            rows.append(out)

    rows.sort(key=lambda r: r["shipment_id"])
    clean = pd.DataFrame(rows, columns=CLEAN_COLUMNS)
    for col in ("customer_phone", "promised_date", "cost"):   # keep real None / date / Decimal
        clean[col] = pd.Series([r[col] for r in rows], index=clean.index, dtype=object)
    rej = pd.DataFrame(rejects, columns=["row", "shipment_id", "reason"])
    rej = rej.sort_values("row", kind="stable").reset_index(drop=True)
    rej["row"] = rej["row"].astype(int)
    return clean, rej


def _validate(rec, sid, upd, carrier_codes, city_map):
    try:
        created = parse_datetime(rec["created_at"])
        promised = parse_date(rec["promised_date"])
        if created is None:
            raise ValueError
    except ValueError:
        return "BAD_DATE", None
    try:
        weight = parse_weight(rec["weight_kg"])
        if weight is None or weight <= 0:
            raise ValueError
    except ValueError:
        return "BAD_WEIGHT", None
    try:
        cost = parse_amount(rec["cost"])
        if cost is None or cost <= 0:
            raise ValueError
    except ValueError:
        return "BAD_COST", None
    carrier = rec["carrier_code"].strip().upper()
    if carrier not in carrier_codes:
        return "UNKNOWN_CARRIER", None
    origin = city_map.get(rec["origin_city"].strip().casefold())
    dest = city_map.get(rec["dest_city"].strip().casefold())
    if origin is None or dest is None:
        return "UNKNOWN_CITY", None
    status = _status(rec["status"])
    if status not in VALID_STATUSES:
        return "BAD_STATUS", None
    return None, {
        "shipment_id": sid,
        "customer_phone": normalize_phone(rec["customer_phone"]),
        "carrier_code": carrier,
        "origin_city": origin,
        "dest_city": dest,
        "created_at": created,
        "promised_date": promised,
        "weight_kg": weight,
        "cost": cost,
        "currency": rec["currency"].strip().upper(),
        "status": status,
        "updated_at": upd,
    }