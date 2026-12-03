"""CoinGecko API client for SwapCheck.

Adapted from MoveScope's client (same Long Tail hackathon portfolio).
ALL CoinGecko access goes through this module, and the API-key switch
lives in exactly one place: `CoinGeckoClient.__init__` reads
`COINGECKO_API_KEY` from the environment.

- Key set   -> Pro base URL (https://pro-api.coingecko.com/api/v3),
               header `x-cg-pro-api-key`.
- Key unset -> keyless public base (https://api.coingecko.com/api/v3),
               no auth header. Verified from our VM on 2026-12-02:
               list endpoints (onchain trending/new pools) and the
               classic market endpoints (/coins/markets, /global)
               answer keyless; per-address onchain endpoints
               (tokens/{mint}, tokens/{mint}/pools, pools/{id},
               OHLCV, onchain search) return HTTP 401 keyless, and
               pool-list pagination beyond page 1 is 401 keyless too.

Keyless fallback: when no key is configured and a per-token pool list
is needed, the client can fall back to the GeckoTerminal public API
(api.geckoterminal.com) — CoinGecko's onchain data product, serving
the same JSON:API pool/token shapes. The fallback is used ONLY in
keyless mode, and it is never silent: every response is recorded in
`client.sources` with its full URL and fetch timestamp, and cards
cite those URLs next to every figure.

Responses are cached on disk (default TTL 120 s) so repeated runs
during development do not burn the shared keyless rate limit, and so
a sample run can be re-rendered without new network calls.
"""

import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PRO_BASE = "https://pro-api.coingecko.com/api/v3"
PUBLIC_BASE = "https://api.coingecko.com/api/v3"
GT_BASE = "https://api.geckoterminal.com/api/v2"

UA = {"User-Agent": "swapcheck/0.1 (Long Tail hackathon, Consumer Apps track)",
      "accept": "application/json"}


def _utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class CoinGeckoError(Exception):
    def __init__(self, status, url, body=""):
        super().__init__(f"HTTP {status} for {url}: {body[:200]}")
        self.status = status
        self.url = url


class CoinGeckoClient:
    def __init__(self, cache_dir=None, cache_ttl=120, use_cache=True):
        # --- the one and only API-key switch -------------------------
        self.api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
        if self.api_key:
            self.base = PRO_BASE
            self._auth = {"x-cg-pro-api-key": self.api_key}
            self.min_interval = 0.35          # Analyst plan: 500 calls/min
        else:
            self.base = PUBLIC_BASE
            self._auth = {}
            self.min_interval = 2.0           # keyless: shared, be gentle
        # -------------------------------------------------------------
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_ttl = cache_ttl
        self.use_cache = use_cache
        self.sources = []                     # provenance log
        self._last_call = 0.0

    # -- low level ----------------------------------------------------
    def _throttle(self):
        wait = self.min_interval - (time.time() - self._last_call)
        if wait > 0:
            time.sleep(wait)

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={**UA, **self._auth})
        self._throttle()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                status = r.status
        except urllib.error.HTTPError as e:
            raise CoinGeckoError(e.code, url, e.read().decode("utf-8", "replace"))
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException) as e:
            # Connection dropped/reset before any HTTP status (seen
            # through this VM's egress proxy). Status 0 = retryable.
            raise CoinGeckoError(0, url, str(e))
        finally:
            self._last_call = time.time()
        return status, json.loads(body)

    def get(self, url, source_kind="coingecko"):
        """GET a full URL with cache + provenance. Returns parsed JSON."""
        cache_file = None
        if self.use_cache and self.cache_dir:
            key = hashlib.sha1(url.encode()).hexdigest()
            cache_file = self.cache_dir / f"{key}.json"
            if cache_file.exists():
                age = time.time() - cache_file.stat().st_mtime
                if age < self.cache_ttl:
                    rec = json.loads(cache_file.read_text())
                    self.sources.append({**rec["source"], "from_cache": True})
                    return rec["data"]
        status, data = None, None
        for attempt in range(3):
            try:
                status, data = self._fetch(url)
                break
            except CoinGeckoError as e:
                if e.status in (429, 0) and attempt < 2:
                    time.sleep(12 * (attempt + 1))
                    continue
                raise
        source = {"kind": source_kind, "url": url, "http_status": status,
                  "fetched_at_utc": _utcnow(), "from_cache": False}
        self.sources.append(source)
        if cache_file is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps({"source": source, "data": data}))
        return data

    # -- CoinGecko endpoints ------------------------------------------
    def cg(self, path, params=None):
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.get(f"{self.base}{path}{qs}", "coingecko_api")

    def trending_pools(self, page=1):
        """Trending Solana pools, full attributes (keyless OK)."""
        return self.cg("/onchain/networks/solana/trending_pools",
                       {"page": page})

    def new_pools(self, page=1):
        """Newest Solana pools (keyless OK)."""
        return self.cg("/onchain/networks/solana/new_pools", {"page": page})

    def token_pools_keyed(self, mint):
        """Per-token pool list. Needs an API key (401 keyless)."""
        return self.cg(f"/onchain/networks/solana/tokens/{mint}/pools",
                       {"sort": "reserve_in_usd_desc"})

    def token_info_keyed(self, mint):
        """Per-token info. Needs an API key (401 keyless)."""
        return self.cg(f"/onchain/networks/solana/tokens/{mint}")

    # -- GeckoTerminal public fallback (keyless mode only) ------------
    def gt(self, path, params=None):
        qs = f"?{urllib.parse.urlencode(params)}" if params else ""
        return self.get(f"{GT_BASE}{path}{qs}", "geckoterminal_public")

    def gt_token_pools(self, mint):
        return self.gt(f"/networks/solana/tokens/{mint}/pools")

    def gt_token_info(self, mint):
        return self.gt(f"/networks/solana/tokens/{mint}")
