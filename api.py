"""T7: client for the ShipFast partner API (mock_api/server.py)."""
from __future__ import annotations

import datetime as dt
import time

import requests

RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiError(Exception):
    """Raised for API failures. `status` is the HTTP status code, or None for a timeout/connection error."""

    def __init__(self, status, message=""):
        super().__init__(f"API error {status}: {message}")
        self.status = status


class ApiClient:
    def __init__(self, base_url, api_key, timeout=2.0, max_retries=4, backoff=0.5, sleep=time.sleep):
        """Keep every argument. Always wait with self.sleep (never time.sleep directly): tests replace it."""
        self.base_url = base_url
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._rates_cache: dict[dt.date, dict] = {}

    def get_json(self, path, params=None):
        """GET base_url + path with retries. Returns the parsed JSON body."""
        url = self.base_url + path
        last_status = None
        for k in range(self.max_retries + 1):
            wait = self.backoff * 2 ** k
            try:
                resp = requests.get(url, params=params, headers={"X-API-Key": self.api_key},
                                    timeout=self.timeout)
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
                last_status = None
            else:
                status = resp.status_code
                if status == 200:
                    return resp.json()
                if status not in RETRY_STATUSES:
                    raise ApiError(status, "request failed")
                last_status = status
                retry_after = _retry_after(resp)
                if retry_after is not None:
                    wait = retry_after
            if k < self.max_retries:
                self.sleep(wait)
        raise ApiError(last_status, f"gave up after {self.max_retries + 1} requests")

    def get_rates(self, day: dt.date) -> dict:
        """Rates for `day` (or the closest earlier day that has rates, at most 7 days back). Cached."""
        if day in self._rates_cache:
            return self._rates_cache[day]
        tried = []
        for back in range(8):
            d = day - dt.timedelta(days=back)
            if d in self._rates_cache:
                rates = self._rates_cache[d]
            else:
                try:
                    rates = self.get_json("/rates", {"date": d.isoformat()})["rates"]
                except ApiError as e:
                    if e.status == 404:
                        tried.append(d)
                        continue
                    raise
            for x in [*tried, d]:
                self._rates_cache[x] = rates
            self._rates_cache[day] = rates
            return rates
        raise ApiError(404, f"no rates within 7 days before {day}")

    def get_rate(self, day: dt.date, currency: str) -> float:
        """Units of `currency` per 1 USD on `day`. USD is always 1.0 (no request)."""
        currency = currency.strip().upper()
        if currency == "USD":
            return 1.0
        rates = self.get_rates(day)
        if currency not in rates:
            raise ApiError(None, f"no rate for {currency} on {day}")
        return float(rates[currency])

    def get_all_customers(self) -> list:
        """Every customer, following next_page until it is null."""
        customers, page = [], 1
        while page is not None:
            data = self.get_json("/customers", {"page": page})
            customers.extend(data["items"])
            page = data.get("next_page")
        return customers


def _retry_after(resp):
    headers = getattr(resp, "headers", None) or {}
    raw = headers.get("Retry-After") or headers.get("retry-after")
    try:
        return float(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None