"""SwapCheck check engine.

Given a Solana token mint, gather three groups of facts and turn them
into a plain-language verdict:

  1. Pool facts (CoinGecko onchain data; GeckoTerminal public fallback
     in keyless mode, always disclosed): price, total liquidity across
     the token's pools, and how much of that liquidity sits in the
     single biggest pool.
  2. Mint facts (Solana RPC): can the creator still make more tokens
     (mint authority)? Can the creator freeze wallets (freeze
     authority)? Total supply.
  3. Big-wallet facts (Solana RPC, best effort): what share of the
     supply the 10 biggest accounts hold. The public RPC often
     refuses this call; then the card says "could not check" and the
     signal is capped — missing data never counts as a pass.

Signal rules (also printed on every card, so anyone can re-check):

  RED    "High risk" if ANY of:
           - mint authority still active, OR
           - freeze authority still active, OR
           - total liquidity < $10,000
  YELLOW "Be careful" if ANY of:
           - total liquidity < $100,000, OR
           - top-10 accounts hold > 50% of supply, OR
           - the biggest pool holds > 90% of all liquidity, OR
           - any check could not be completed (missing data caps the
             signal at YELLOW; it never counts as a pass)
  GREEN  "Looks okay on these checks" otherwise.
"""

from datetime import datetime, timezone

from .coingecko import CoinGeckoError

RED_LIQUIDITY = 10_000
YELLOW_LIQUIDITY = 100_000
YELLOW_TOP10_PCT = 50.0
YELLOW_TOP_POOL_PCT = 90.0

SIGNAL_TEXT = {
    "GREEN": "Looks okay on these checks",
    "YELLOW": "Be careful",
    "RED": "High risk",
}

RULES_TEXT = [
    "RED (High risk) if the creator can still make more tokens, OR "
    "the creator can still freeze wallets, OR the money in the pools "
    "is under $10,000.",
    "YELLOW (Be careful) if the money in the pools is under "
    "$100,000, OR the 10 biggest wallets hold more than half of all "
    "the tokens, OR one pool holds more than 90% of all the pool "
    "money, OR any check could not be finished.",
    "GREEN (Looks okay on these checks) only when every check was "
    "finished and none of the above is true.",
    "A check that could not be finished never counts as a pass.",
]


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def normalize_pool(raw):
    """Pool normalizer, adapted from MoveScope's analyze.py."""
    a = raw.get("attributes", {})
    rel = raw.get("relationships", {})

    def mint_of(side):
        rid = (rel.get(side, {}).get("data") or {}).get("id", "")
        return rid.split("_", 1)[1] if "_" in rid else rid

    return {
        "address": a.get("address"),
        "name": a.get("name"),
        "dex": (rel.get("dex", {}).get("data") or {}).get("id"),
        "created_at": a.get("pool_created_at"),
        "base_mint": mint_of("base_token"),
        "quote_mint": mint_of("quote_token"),
        "price_usd": _f(a.get("base_token_price_usd")),
        "reserve_usd": _f(a.get("reserve_in_usd")),
    }


def _symbol_from_pool_name(name):
    return name.split("/")[0].strip() if name else "?"


def fetch_pools_keyless(client, mint):
    """Find a mint's pools in the keyless CoinGecko pool lists.

    Returns (pools, coverage_note, token_info_or_None). Mirrors
    MoveScope's strategy: scan trending/new pool lists; if the mint
    is not there, fall back to the GeckoTerminal public API and say
    so in the coverage note and the source list.
    """
    found = []
    for kind, fn, pages in (("trending", client.trending_pools, 3),
                            ("new", client.new_pools, 2)):
        for page in range(1, pages + 1):
            try:
                data = fn(page)
            except CoinGeckoError:
                # Keyless quirk (verified 2026-12-02): page 1 of the
                # pool lists answers keyless, deeper pages return 401.
                # Treat that as the end of the keyless list.
                break
            for raw in data.get("data", []):
                p = normalize_pool(raw)
                if mint in (p["base_mint"], p["quote_mint"]):
                    found.append(p)
            if found:
                break
        if found:
            break
    if found:
        note = (f"Keyless mode: pool(s) found in CoinGecko's {kind} "
                f"pool list; the per-token pools endpoint requires an "
                f"API key, so pool coverage may be partial.")
        return found, note, None
    # Fallback: GeckoTerminal public API (CoinGecko's onchain product).
    pools = [normalize_pool(r)
             for r in client.gt_token_pools(mint).get("data", [])]
    info = None
    try:
        info = client.gt_token_info(mint).get("data", {}) \
            .get("attributes", {})
    except CoinGeckoError:
        info = None
    note = ("Keyless mode: this token was not in CoinGecko's trending "
            "or new pool lists, so its pools came from the "
            "GeckoTerminal public API (CoinGecko's onchain data "
            "product). With an API key, SwapCheck uses "
            "api.coingecko.com directly.")
    return pools, note, info


def fetch_pools_keyed(client, mint):
    pools = [normalize_pool(r)
             for r in client.token_pools_keyed(mint).get("data", [])]
    info = None
    try:
        info = client.token_info_keyed(mint).get("data", {}) \
            .get("attributes", {})
    except CoinGeckoError:
        info = None
    return pools, "CoinGecko per-token pools endpoint (API key).", info


def fetch_pools(client, mint):
    if client.api_key:
        try:
            return fetch_pools_keyed(client, mint)
        except CoinGeckoError:
            return fetch_pools_keyless(client, mint)
    return fetch_pools_keyless(client, mint)


def liquidity_word(total):
    """Plain word for a liquidity figure."""
    if total is None:
        return None
    if total >= YELLOW_LIQUIDITY:
        return "deep"
    if total >= RED_LIQUIDITY:
        return "thin"
    return "very thin"


def run_check(client, rpc, mint):
    """Run the full check for one mint. Returns the check dict."""
    pools, coverage, info = fetch_pools(client, mint)
    pools = sorted(pools, key=lambda p: p["reserve_usd"] or 0,
                   reverse=True)

    meta = {"address": mint, "name": mint[:8] + "…", "symbol": "?"}
    if info:
        meta["name"] = info.get("name") or meta["name"]
        meta["symbol"] = info.get("symbol") or meta["symbol"]
    price = None
    if info:
        price = _f(info.get("price_usd"))
    if pools:
        top = pools[0]
        if meta["symbol"] == "?":
            meta["symbol"] = _symbol_from_pool_name(top["name"])
        if meta["name"].endswith("…"):
            meta["name"] = top["name"].split("/")[0].strip()
        if price is None:
            # The token may be the quote side of its biggest pool;
            # base_token_price_usd is only right when it is the base.
            if top["base_mint"] == mint:
                price = top["price_usd"]

    total_liquidity = None
    top_pool_share = None
    if pools:
        total_liquidity = sum(p["reserve_usd"] or 0 for p in pools)
        if total_liquidity:
            top_pool_share = 100.0 * (pools[0]["reserve_usd"] or 0) \
                / total_liquidity

    onchain = None
    rpc_error = None
    try:
        onchain = rpc.mint_info(mint)
        onchain["largest"] = rpc.largest_accounts(
            mint, onchain["supply_ui"])
    except RuntimeError as e:
        rpc_error = str(e)

    # --- evaluate the signal -----------------------------------------
    reasons_red, reasons_yellow, missing = [], [], []

    if onchain is None:
        missing.append("the creator checks (the chain did not answer)")
    else:
        if onchain["mint_authority"]:
            reasons_red.append(
                "the creator can still make more of this token")
        if onchain["freeze_authority"]:
            reasons_red.append(
                "the creator can still freeze wallets that hold it")

    if total_liquidity is None:
        missing.append("the pool money check (no pool data was found)")
    elif total_liquidity < RED_LIQUIDITY:
        reasons_red.append(
            f"there is only ${total_liquidity:,.0f} in the pools "
            f"(under $10,000)")
    elif total_liquidity < YELLOW_LIQUIDITY:
        reasons_yellow.append(
            f"there is only ${total_liquidity:,.0f} in the pools "
            f"(under $100,000)")

    top10_pct = None
    if onchain is not None:
        if onchain.get("largest"):
            top10_pct = onchain["largest"]["top10_pct"]
            if top10_pct > YELLOW_TOP10_PCT:
                reasons_yellow.append(
                    f"the 10 biggest wallets hold {top10_pct:.1f}% of "
                    f"all the tokens (more than half)")
        else:
            missing.append(
                "the big-wallet check (the chain was too busy)")

    if top_pool_share is not None and top_pool_share > YELLOW_TOP_POOL_PCT:
        reasons_yellow.append(
            f"one pool holds {top_pool_share:.1f}% of all the pool "
            f"money (more than 90%)")

    if reasons_red:
        signal = "RED"
    elif reasons_yellow or missing:
        signal = "YELLOW"
    else:
        signal = "GREEN"

    reasons = reasons_red + reasons_yellow
    if missing and signal != "RED":
        reasons.append("some checks could not be finished: "
                       + "; ".join(missing))

    return {
        "token": meta,
        "mint": mint,
        "generated_at_utc": datetime.now(timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ"),
        "price_usd": price,
        "pools": {
            "count": len(pools),
            "total_liquidity_usd": total_liquidity,
            "liquidity_word": liquidity_word(total_liquidity),
            "top_pool_share_pct": top_pool_share,
            "top_pool": None if not pools else {
                "name": pools[0]["name"], "dex": pools[0]["dex"],
                "reserve_usd": pools[0]["reserve_usd"]},
            "coverage_note": coverage,
        },
        "onchain": None if onchain is None else {
            "decimals": onchain["decimals"],
            "supply_ui": onchain["supply_ui"],
            "mint_authority": onchain["mint_authority"],
            "freeze_authority": onchain["freeze_authority"],
            "largest": onchain.get("largest"),
        },
        "rpc_error": rpc_error,
        "signal": signal,
        "signal_text": SIGNAL_TEXT[signal],
        "signal_reasons": reasons,
        "missing_checks": missing,
        "rules": RULES_TEXT,
        "sources": client.sources + rpc.sources,
    }
