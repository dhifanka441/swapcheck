# SwapCheck — check before you swap

SwapCheck is a plain-language safety check for people who are new to
Solana tokens. Give it a token's address (mint) and it answers, in
big simple words — no jargon:

- **What is this?** The token's name, in one plain line.
- **Price** — what one token costs right now.
- **Is there enough money in the pool?** Deep / thin / very thin,
  with the real dollar figure.
- **Do a few big wallets hold most of it?** The share held by the 10
  biggest wallets — or an honest "could not check".
- **Can the creator make more tokens?** Yes or no, in plain words.
- **Can the creator freeze your wallet?** Yes or no, in plain words.
- **Overall signal** — GREEN "Looks okay on these checks", YELLOW
  "Be careful", or RED "High risk", decided by fixed rules that are
  printed on the card itself so anyone can re-check them.

Anything SwapCheck could not check is said out loud on the card.
Missing data never counts as a pass: if a check cannot be finished,
the signal is capped at YELLOW and the card says why.

Every card ends with: **"This is a simple check, not financial
advice."**

Sample output (live run, 2026-12-03): **Jupiter (JUP)** — price
$0.2294, $3.64M in its pools (deep), creator can neither make more
tokens nor freeze wallets — but the big-wallet check could not be
finished because the public chain node was too busy, so the signal
is **YELLOW "Be careful"**, not green. See `samples/card.html`,
`samples/check.json`, and the captured Blink responses in
`samples/blink-get.json` / `samples/actions.json`.

Built for the **Long Tail hackathon** (CoinGecko API × Superteam
Earn), **Consumer Apps with CoinGecko Data** track.

## What makes this different

- Established token checkers (e.g. RugCheck) are built **for
  traders**: dense reports and 0–100 risk scores computed from
  their own on-chain indexes. SwapCheck is written for
  **first-time buyers** — seven plain-language questions, one
  card, no jargon, and the decision rules printed on the card.
- Its market data comes from the **CoinGecko API**, combined with
  on-chain mint/freeze authority checks read directly from
  Solana — not from a proprietary risk index.
- It is delivered as a **Solana Blink (Actions)**: paste the link
  into X or a wallet and the verdict card unfurls there — no
  separate app to install or visit.
- It is **read-only by design**: the Blink POST returns an error
  explaining that SwapCheck never asks anyone to sign anything,
  and a check that cannot be completed caps the signal at YELLOW
  instead of silently passing.

## Setup

Requirements: Python 3.11+ (standard library only — no dependencies
to install).

```bash
git clone <this repo>
cd swapcheck
cp .env.example .env        # optional; see below
set -a; source .env; set +a # load the env vars into your shell
```

Configuration (all optional):

| Variable | Meaning |
| --- | --- |
| `COINGECKO_API_KEY` | CoinGecko Pro/Analyst API key. When set, all CoinGecko calls switch to `https://pro-api.coingecko.com` with this key. When unset, SwapCheck runs keyless (see below). |
| `SOLANA_RPC_URL` | Solana JSON-RPC endpoint. Defaults to the public mainnet RPC. |
| `SWAPCHECK_BASE_URL` | Public base URL of the deployed server, used for the Blink icon URL and action links. Defaults to the placeholder `https://swapcheck.example.com` — set it at deploy time. |

Run it:

```bash
python3 run.py <SOLANA_MINT_ADDRESS>            # one check -> out/
python3 run.py <SOLANA_MINT_ADDRESS> --out DIR  # choose output dir
python3 run.py --serve 8000                     # web + Blink server
```

A CLI run writes `check.json` (canonical, machine-readable) and
`card.html` (the verdict card: one mobile-friendly page, big plain
words) into `out/` (or `--out DIR`). Responses are cached for 120 s
in `cache/` to respect the keyless rate limit; `--no-cache` forces
fresh fetches.

## How CoinGecko API is used

CoinGecko is SwapCheck's market-data source. All access goes through
one client module (`swapcheck/coingecko.py`) — the API-key switch
lives in exactly one place there.

| Endpoint | Used for |
| --- | --- |
| `GET /onchain/networks/solana/trending_pools` | Keyless pool discovery (scan for the mint) |
| `GET /onchain/networks/solana/new_pools` | Keyless pool discovery for recent tokens |
| `GET /onchain/networks/solana/tokens/{mint}/pools` | The token's pools: price and reserves (with API key) |
| `GET /onchain/networks/solana/tokens/{mint}` | Token name/symbol/price (with API key) |

From the pool data SwapCheck computes only three things: the current
price, the **total liquidity** (sum of `reserve_in_usd` over the
token's pools), and the **top-pool share** (the biggest pool's
reserve ÷ the total).

**Keyless mode.** With no API key, the pool *list* endpoints answer,
but per-address onchain endpoints return HTTP 401 (and list
pagination beyond page 1 is key-only). So keyless SwapCheck scans the
trending/new pool lists for the mint; if the mint is not listed
there, it falls back to the **GeckoTerminal public API** —
CoinGecko's onchain data product serving the same data — and says
so on the card's coverage note and in its source list. Set
`COINGECKO_API_KEY` and every call goes to CoinGecko directly.

Data attribution: every card carries "Data from CoinGecko API",
and the JSON output lists every source URL with its fetch
timestamp.

## How Solana is used

SwapCheck reads the chain itself (public Solana JSON-RPC,
`swapcheck/solana.py`) for facts no market API can provide:

- `getAccountInfo` (jsonParsed) on the mint: decimals, total supply,
  and whether **mint authority** and **freeze authority** still
  exist or were given up — the two powers behind the card's
  "can the creator…" questions.
- `getTokenSupply`: supply cross-check.
- `getTokenLargestAccounts` (best effort): the top-10 accounts'
  share of supply. The public RPC rate-limits this method hard, so
  when the chain refuses, the card states the big-wallet check
  *could not be finished* rather than estimating it. (Largest
  accounts include pool/exchange vaults, so when present the figure
  is labelled a worst case on the card.)

**Web demo difference (disclosed).** The browser demo in `site/`
runs the same check with one exception: it does **not** run the
big-wallet check. On 2026-12-03 we tested 20 keyless public Solana
RPC endpoints from a real browser page; every one refused or
rate-limited `getTokenLargestAccounts` (403 "Request blocked", 403
key-required, 429, or no browser access at all) — the same gating
that blocks the other indexed reads from web pages. Rather than
leave a permanent "could not check" that silently capped every
web signal at YELLOW, the web version skips that subcheck: its
card's big-wallet section says plainly that the check is not run
there and that the engine (this README's subject) runs it, and the
rules printed on web cards omit the top-10 clause. Every other
rule, threshold and wording is identical between the two.

### The Actions / Blink layer

The same check is also a **Solana Action**, so it can unfurl from a
link in a wallet, on X, or anywhere Blinks are supported. Run
`python3 run.py --serve PORT` and the stdlib HTTP server serves:

| Route | What it is |
| --- | --- |
| `GET /check?mint=<MINT>` | The verdict card (HTML) |
| `GET /actions.json` | The Actions rules file, mapping `/actions/**` to the API below |
| `GET /actions/check?mint=<MINT>` | Solana Action GET JSON (`type: "action"`): title with the signal, and a description that **is** the plain-language verdict summary — readable inside the Blink without clicking. Its linked actions point back at the same endpoint and at the full card page. |
| `POST /actions/check?mint=<MINT>` | Returns an **ActionError** JSON: SwapCheck is read-only and never asks anyone to sign or send anything. That honesty is a feature. |

The Action `icon` must be an absolute URL on the project's own
domain. Phase 1 ships the placeholder
`https://swapcheck.example.com/icon.png`; **the icon URL is set at
deploy time** via `SWAPCHECK_BASE_URL` once SwapCheck has a real host
and a real icon file.

**Phase-1 scope:** the Blink is a read-only information action. It
builds no transaction, holds no keys, signs nothing, and moves no
funds — by design. A future phase could add a "swap only if green"
transaction action through a DEX; that is deliberately out of
scope here.

## Signal rules

The same rules for every token, printed on every card. (These are
the engine's rules; web-demo cards print the same list minus the
top-10 clause — see the web-demo difference note under "How Solana
is used".)

- **RED — High risk** if ANY of: mint authority still active;
  freeze authority still active; total liquidity under **$10,000**.
- **YELLOW — Be careful** if ANY of: total liquidity under
  **$100,000**; top-10 accounts hold more than **50%** of supply;
  the biggest pool holds more than **90%** of all liquidity; **or
  any check could not be finished** (missing data caps the signal
  at YELLOW — it never counts as a pass).
- **GREEN — Looks okay on these checks** only when every check was
  finished and none of the above is true.

## Project layout

```
run.py                  CLI / server entry point
swapcheck/
  coingecko.py          CoinGecko client (the one API-key switch)
  solana.py             Solana RPC reads
  check.py              Check engine + signal rules
  card.py               JSON + HTML card rendering
  actions.py            Solana Actions (Blink) payloads
  cli.py                Orchestration + stdlib HTTP server
samples/                One real sample run (card, JSON, Blink GET,
                        actions.json) — JUP, 2026-12-03
```

## Status

Phase 1 (working core) — built Dec 2026 for the hackathon. CLI,
card page, and Blink endpoints all run end-to-end on live data.
Next: public hosting for the Blink endpoint (so wallets/X can
unfurl it), the real icon, screenshots, demo video.
