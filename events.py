"""T5–T6: tracking events and delivery metrics."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import parse_datetime

EVENT_FIELDS = ("event_id", "shipment_id", "type", "ts")


def read_events(folder):
    files = sorted(pathlib.Path(folder).glob("*.jsonl"), key=lambda p: p.name)
    stats = {"files": len(files), "lines": 0, "bad_lines": 0, "duplicates": 0, "events": 0}
    seen = set()
    rows = []
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue
                stats["lines"] += 1
                ev = _parse_line(line)
                if ev is None:
                    stats["bad_lines"] += 1
                    continue
                if ev["event_id"] in seen:
                    stats["duplicates"] += 1
                    continue
                seen.add(ev["event_id"])
                rows.append(ev)
    events = pd.DataFrame(rows, columns=list(EVENT_FIELDS))
    events["ts"] = pd.to_datetime(events["ts"])
    events = events.sort_values(["ts", "event_id"], kind="stable").reset_index(drop=True)
    stats["events"] = len(events)
    return events, stats


def _parse_line(line):
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    out = {}
    for f in EVENT_FIELDS:
        v = obj.get(f)
        if v is None or not str(v).strip():
            return None
        out[f] = str(v).strip()
    try:
        out["ts"] = parse_datetime(out["ts"])
    except ValueError:
        return None
    return out


def delivery_metrics(clean, events):
    ev = events[events["type"] == "delivered"][["shipment_id", "ts"]].copy()
    ev["ts"] = pd.to_datetime(ev["ts"])
    created = clean[["shipment_id", "created_at"]].copy()
    created["created_at"] = pd.to_datetime(created["created_at"])
    joined = ev.merge(created, on="shipment_id")
    joined = joined[joined["ts"] >= joined["created_at"]]      # ignore broken device clocks
    earliest = joined.groupby("shipment_id")["ts"].min().to_dict()

    rows = []
    for r in clean.itertuples(index=False):
        delivered_at = transit = on_time = None
        if r.status != "cancelled" and r.shipment_id in earliest:
            delivered_at = earliest[r.shipment_id].to_pydatetime()
            created_at = pd.Timestamp(r.created_at).to_pydatetime()
            transit = round((delivered_at - created_at).total_seconds() / 3600, 2)
            if r.promised_date is not None and not pd.isna(r.promised_date):
                on_time = delivered_at.date() <= r.promised_date
        rows.append((r.shipment_id, delivered_at, transit, on_time))
    out = pd.DataFrame(rows, columns=["shipment_id", "delivered_at", "transit_hours", "on_time"], dtype=object)
    return out.sort_values("shipment_id", kind="stable").reset_index(drop=True)