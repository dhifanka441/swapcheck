"""Card rendering: check.json is the canonical output; the HTML card
is a static, self-contained render of the same dict (no JavaScript,
no external assets) so it can be opened from disk, served by any
static host, or screenshotted for the demo.

The card is written for beginners: big plain words first, the real
number under each answer, no jargon. Anything SwapCheck could not
check is said out loud on the card — never hidden, never guessed.

Design: one stage card on a quiet tinted ground. The verdict is the
hero — a deep signal-coloured panel with the signal word set huge,
the reasons beside it, and the token's two numbers that matter
(price, pool money) as quiet stats. The six checks follow as a
two-column spec grid: question, plain answer, short explanation.
"""

import html
import json


def to_json(check):
    return json.dumps(check, indent=2, ensure_ascii=False)


def _e(v):
    return html.escape(str(v))


def _usd(x):
    if x is None:
        return "could not check"
    if x >= 1:
        return f"${x:,.2f}"
    if x >= 0.01:
        return f"${x:.4f}"
    return f"${x:.8f}"


def _usd_big(x):
    if x is None:
        return "could not check"
    if x >= 1_000_000:
        return f"${x/1_000_000:,.2f} million"
    if x >= 1_000:
        return f"${x:,.0f}"
    return f"${x:,.2f}"


def _section(title, big, detail="", step=""):
    d = f"<p class='detail'>{_e(detail)}</p>" if detail else ""
    s = f"<p class='step'>{_e(step)}</p>" if step else ""
    return (f"<section class='q'>{s}<h2>{_e(title)}</h2>"
            f"<p class='big'>{_e(big)}</p>{d}</section>")


def verdict_summary(check):
    """One plain-language paragraph: used on the card and in the
    Blink description, so both always say the same thing."""
    t = check["token"]
    p = check["pools"]
    bits = [f"{t['name']} ({t['symbol']}): {check['signal_text']}."]
    if p["total_liquidity_usd"] is not None:
        bits.append(
            f"Money in the pools: {_usd_big(p['total_liquidity_usd'])} "
            f"({p['liquidity_word']}).")
    oc = check["onchain"]
    if oc:
        bits.append(
            "Creator can make more tokens: "
            + ("yes." if oc["mint_authority"] else "no."))
        bits.append(
            "Creator can freeze wallets: "
            + ("yes." if oc["freeze_authority"] else "no."))
        if oc.get("largest"):
            bits.append(
                f"10 biggest wallets hold "
                f"{oc['largest']['top10_pct']:.1f}% of all tokens.")
        else:
            bits.append("Big-wallet check could not be finished.")
    if check["signal_reasons"]:
        bits.append("Why: " + "; ".join(check["signal_reasons"]) + ".")
    return " ".join(bits)


def render_html(check):
    t = check["token"]
    p = check["pools"]
    oc = check["onchain"]
    signal = check["signal"]

    # 1) What is this?
    what = _section(
        "What is this?",
        f"{t['name']} ({t['symbol']})",
        "A token on the Solana chain. This page checks a few simple "
        "things about it before you swap your money for it. "
        f"Its full address (mint) is {check['mint']}.",
        step="CHECK 1 · THE BASICS")

    # 2) Price
    price = _section(
        "Price",
        _usd(check["price_usd"]) if check["price_usd"] is not None
        else "Could not check",
        "One token costs this much right now, in US dollars."
        if check["price_usd"] is not None else
        "No price was found for this token.",
        step="CHECK 2 · PRICE")

    # 3) Pool money
    if p["total_liquidity_usd"] is None:
        pool_big, pool_detail = "Could not check", (
            "No pool data was found for this token, so we cannot tell "
            "how easy it would be to swap back out.")
    else:
        word = {"deep": "Deep — plenty of money in the pool",
                "thin": "Thin — not much money in the pool",
                "very thin": "Very thin — almost no money in the pool"
                }[p["liquidity_word"]]
        pool_big = word
        pool_detail = (
            f"Total money in this token's pools: "
            f"{_usd_big(p['total_liquidity_usd'])} "
            f"(${p['total_liquidity_usd']:,.0f}), across "
            f"{p['count']} pool(s). More money in the pool means it "
            f"is easier to swap in and out without the price jumping.")
        if p["top_pool_share_pct"] is not None:
            pool_detail += (
                f" The biggest pool holds "
                f"{p['top_pool_share_pct']:.1f}% of that money.")
    pool_sec = _section("Is there enough money in the pool?",
                        pool_big, pool_detail,
                        step="CHECK 3 · POOL MONEY")

    # 4) Big wallets
    if oc is None:
        big_big, big_detail = "Could not check", (
            "The chain did not answer, so we cannot tell who holds "
            "this token.")
    elif oc.get("largest"):
        lg = oc["largest"]
        big_big = f"The 10 biggest wallets hold {lg['top10_pct']:.1f}%"
        big_detail = (
            f"Out of all the tokens that exist, the 10 biggest "
            f"wallets hold {lg['top10_pct']:.1f}% of them (the single "
            f"biggest holds {lg['top1_pct']:.1f}%). If a few wallets "
            f"hold most of a token, they can crash its price by "
            f"selling. These numbers count exchange and pool wallets "
            f"too, so treat them as a worst case.")
    else:
        big_big = "Could not check"
        big_detail = ("The chain was too busy to answer this question "
                      "just now. We do not guess — try again in a "
                      "minute.")
    big_sec = _section("Do a few big wallets hold most of it?",
                       big_big, big_detail,
                       step="CHECK 4 · BIG WALLETS")

    # 5) Mint authority
    if oc is None:
        mint_big, mint_detail = "Could not check", (
            "The chain did not answer, so we cannot tell if more of "
            "this token can be made.")
    elif oc["mint_authority"]:
        mint_big = "Yes — the creator can make more"
        mint_detail = ("The creator kept the power to create new "
                       "tokens. If they make a lot more, the ones you "
                       "hold can be worth less.")
    else:
        mint_big = "No — no more can be made"
        mint_detail = ("The creator gave up the power to create new "
                       "tokens. The total amount is fixed at "
                       f"{oc['supply_ui']:,.2f}.")
    mint_sec = _section("Can the creator make more tokens?",
                        mint_big, mint_detail,
                        step="CHECK 5 · NEW TOKENS")

    # 6) Freeze authority
    if oc is None:
        frz_big, frz_detail = "Could not check", (
            "The chain did not answer, so we cannot tell if wallets "
            "can be frozen.")
    elif oc["freeze_authority"]:
        frz_big = "Yes — the creator can freeze wallets"
        frz_detail = ("The creator kept the power to freeze wallets "
                      "that hold this token. A frozen wallet cannot "
                      "move or sell its tokens.")
    else:
        frz_big = "No — wallets cannot be frozen"
        frz_detail = ("The creator gave up the power to freeze "
                      "wallets. Nobody can lock your tokens in place "
                      "using this power.")
    frz_sec = _section("Can the creator freeze your wallet?",
                       frz_big, frz_detail,
                       step="CHECK 6 · FROZEN WALLETS")

    reasons = "".join(f"<li>{_e(r)}</li>"
                      for r in check["signal_reasons"]) or \
        "<li>Every check passed.</li>"
    rules = "".join(f"<li>{_e(r)}</li>" for r in check["rules"])
    sources = "".join(
        f"<tr><td>{_e(s.get('kind', ''))}</td>"
        f"<td class='url'>{_e(s.get('url', ''))}"
        f"{(' :: ' + _e(s['method'])) if s.get('method') else ''}</td>"
        f"<td>{_e(s.get('fetched_at_utc', ''))}"
        f"{' (cache)' if s.get('from_cache') else ''}</td></tr>"
        for s in check["sources"])

    hero_price = (_usd(check["price_usd"])
                  if check["price_usd"] is not None
                  else "could not check")
    hero_pool = (_usd_big(p["total_liquidity_usd"])
                 if p["total_liquidity_usd"] is not None
                 else "could not check")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SwapCheck — check {_e(t['symbol'])} before you swap</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ background: #dcebe5; color: #131a17; margin: 0;
    padding: 40px 18px 64px;
    font-family: "Inter", "SF Pro Text", -apple-system,
    "Segoe UI", Roboto, "Noto Sans", "Helvetica Neue", Arial,
    sans-serif; -webkit-font-smoothing: antialiased; }}
  main {{ max-width: 780px; margin: 0 auto; background: #ffffff;
    border-radius: 28px; padding: 38px 44px 34px;
    box-shadow: 0 2px 6px rgba(10,50,42,.06),
      0 32px 80px -16px rgba(10,50,42,.30); }}
  .brandbar {{ display: flex; justify-content: space-between;
    align-items: baseline; gap: 14px; }}
  .brand {{ font-size: .78rem; font-weight: 800;
    letter-spacing: .22em; text-transform: uppercase; }}
  .brand i {{ color: #0d6e5f; font-style: normal; }}
  .brand-meta {{ color: #71817a; font-size: .78rem;
    letter-spacing: .04em; white-space: nowrap; }}
  h1 {{ font-size: 2rem; font-weight: 780; letter-spacing: -.022em;
    line-height: 1.14; margin: 20px 0 6px; }}
  .sub {{ color: #71817a; font-size: .86rem; line-height: 1.55; }}
  .sub .mint {{ font-family: ui-monospace, "SF Mono", Menlo,
    Consolas, monospace; font-size: .78rem; word-break: break-all;
    color: #46554e; }}
  .signal {{ display: grid; grid-template-columns: 1.25fr .9fr;
    gap: 8px 30px; border-radius: 20px; padding: 28px 30px;
    margin: 24px 0 6px; color: #fff; }}
  .signal-GREEN {{ background: #0e5c34; }}
  .signal-YELLOW {{ background: #a86e06; }}
  .signal-RED {{ background: #9c2424; }}
  .chip {{ display: inline-block; font-size: .68rem; font-weight: 750;
    letter-spacing: .15em; text-transform: uppercase; color: #fff;
    padding: 5px 11px; border-radius: 999px; margin-bottom: 13px;
    background: rgba(0,0,0,.28); }}
  .signal .word {{ font-size: 2.55rem; font-weight: 820;
    line-height: 1.04; letter-spacing: -.02em; }}
  .signal .why-lab {{ margin: 16px 0 0; font-size: .72rem;
    font-weight: 750; letter-spacing: .13em; text-transform: uppercase;
    opacity: .82; }}
  .signal ul {{ margin: 7px 0 0; padding-left: 18px;
    line-height: 1.5; font-size: .98rem; }}
  .signal li {{ margin: 3px 0; }}
  .hero-stats {{ border-left: 1px solid rgba(255,255,255,.28);
    padding-left: 28px; display: flex; flex-direction: column;
    justify-content: center; gap: 20px; }}
  .hero-stats .lab {{ display: block; font-size: .68rem;
    font-weight: 750; letter-spacing: .14em; text-transform: uppercase;
    opacity: .82; margin-bottom: 4px; }}
  .hero-stats b {{ font-size: 1.62rem; font-weight: 780;
    letter-spacing: -.015em; font-variant-numeric: tabular-nums;
    line-height: 1.1; }}
  .hero-stats .tok {{ font-size: 1.05rem; font-weight: 650;
    line-height: 1.3; }}
  .checks {{ display: grid; grid-template-columns: 1fr 1fr;
    gap: 0 38px; margin-top: 10px; }}
  .q {{ padding: 22px 0 20px; border-top: 1px solid #e3eae7;
    min-width: 0; }}
  .q .step {{ font-size: .68rem; font-weight: 750;
    letter-spacing: .14em; text-transform: uppercase;
    color: #0d6e5f; margin: 0 0 9px; }}
  .q h2 {{ font-size: 1.02rem; font-weight: 650; margin: 0 0 7px;
    color: #131a17; letter-spacing: -.005em; line-height: 1.35; }}
  .q .big {{ font-size: 1.42rem; font-weight: 780; margin: 0;
    line-height: 1.28; color: #0a100d; letter-spacing: -.012em;
    font-variant-numeric: tabular-nums; }}
  .q .detail {{ margin: 9px 0 0; line-height: 1.58;
    color: #55645d; font-size: .93rem; }}
  .rules {{ background: #e9f4f0; border-radius: 16px;
    padding: 22px 26px; margin: 14px 0 6px; }}
  .rules h2 {{ font-size: .78rem; font-weight: 750;
    letter-spacing: .13em; text-transform: uppercase; margin: 0 0 10px;
    color: #0d6e5f; }}
  .rules ul {{ margin: 0; padding-left: 19px; line-height: 1.6;
    font-size: .94rem; color: #2c3a34; }}
  .rules li {{ margin: 4px 0; }}
  .src-title {{ font-size: .78rem; font-weight: 750;
    letter-spacing: .13em; text-transform: uppercase;
    margin: 28px 0 8px; color: #131a17; }}
  table.src {{ border-collapse: collapse; width: 100%;
    font-size: .74rem; color: #71817a; }}
  table.src td {{ border-top: 1px solid #e3eae7; padding: 6px 6px;
    vertical-align: top; }}
  table.src td:first-child {{ padding-left: 0; white-space: nowrap; }}
  table.src td:last-child {{ padding-right: 0; }}
  td.url {{ word-break: break-all; }}
  footer {{ margin-top: 26px; color: #71817a; font-size: .88rem;
    border-top: 1px solid #e3eae7; padding-top: 15px;
    line-height: 1.6; }}
  footer strong {{ color: #2c3a34; }}
  @media (max-width: 640px) {{
    body {{ padding: 14px 8px 36px; }}
    main {{ border-radius: 22px; padding: 26px 20px 24px; }}
    h1 {{ font-size: 1.55rem; }}
    .signal {{ grid-template-columns: 1fr; padding: 22px 20px; }}
    .signal .word {{ font-size: 2rem; }}
    .hero-stats {{ border-left: 0; padding-left: 0;
      border-top: 1px solid rgba(255,255,255,.28); padding-top: 16px;
      flex-direction: row; flex-wrap: wrap; gap: 10px 28px; }}
    .checks {{ grid-template-columns: 1fr; }}
    .brand-meta {{ display: none; }}
  }}
</style>
</head>
<body>
<main>
  <div class="brandbar">
    <div class="brand">Swap<i>Check</i></div>
    <div class="brand-meta">Plain-language token check · Solana</div>
  </div>
  <h1>Check before you swap</h1>
  <div class="sub">{_e(t['name'])} ({_e(t['symbol'])}) · mint
    <span class="mint">{_e(check['mint'])}</span> · checked
    {_e(check['generated_at_utc'])} UTC</div>

  <div class="signal signal-{signal}">
    <div>
      <span class="chip">{signal} signal</span>
      <div class="word">{signal} — {_e(check['signal_text'])}</div>
      <p class="why-lab">Why this signal:</p>
      <ul>{reasons}</ul>
    </div>
    <div class="hero-stats">
      <div><span class="lab">Token</span>
        <span class="tok">{_e(t['name'])} ({_e(t['symbol'])})</span></div>
      <div><span class="lab">Price now</span>
        <b>{hero_price}</b></div>
      <div><span class="lab">Money in the pools</span>
        <b>{hero_pool}</b></div>
    </div>
  </div>

  <div class="checks">
  {what}
  {price}
  {pool_sec}
  {big_sec}
  {mint_sec}
  {frz_sec}
  </div>

  <div class="rules">
    <h2>How the signal is decided (the same rules for every token)</h2>
    <ul>{rules}</ul>
  </div>

  <h2 class="src-title">Where the numbers came from</h2>
  <p class="sub">{_e(p['coverage_note'])}</p>
  <table class="src">{sources}</table>

  <footer>
    Data from CoinGecko API. Chain facts read from a public Solana
    RPC.<br>
    <strong>This is a simple check, not financial advice.</strong>
    It looks at a few basic facts only. A green signal does not mean
    a token is safe or a good buy — always do your own research.<br>
    Built for the Long Tail hackathon (CoinGecko API × Superteam
    Earn), Consumer Apps track.
  </footer>
</main>
</body>
</html>
"""
