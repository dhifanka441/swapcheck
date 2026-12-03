"""SwapCheck CLI and server.

    python3 run.py <SOLANA_MINT> [--out DIR]   one check -> files
    python3 run.py --serve PORT                web + Blink server

The server (stdlib http.server only) serves:
  GET  /check?mint=<MINT>        the verdict card (HTML)
  GET  /actions.json             Solana Actions rules
  GET  /actions/check?mint=...   Solana Action GET JSON (the Blink)
  POST /actions/check?mint=...   ActionError: SwapCheck is read-only

Fetch strategy mirrors MoveScope: with COINGECKO_API_KEY, CoinGecko
per-token endpoints; keyless, scan the trending/new pool lists and
fall back to the GeckoTerminal public API (disclosed on the card).
Mint facts and big-wallet share come from the public Solana RPC;
the big-wallet read is best effort and the card says so when the
chain refuses.
"""

import argparse
import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import actions
from .card import render_html, to_json
from .check import run_check
from .coingecko import CoinGeckoClient
from .solana import SolanaRPC


def make_clients(use_cache=True, cache_ttl=120):
    root = Path(__file__).resolve().parent.parent
    client = CoinGeckoClient(cache_dir=root / "cache",
                             cache_ttl=cache_ttl, use_cache=use_cache)
    return client, SolanaRPC()


def do_check(mint, use_cache=True):
    client, rpc = make_clients(use_cache=use_cache)
    return run_check(client, rpc, mint)


def run(mint, out_dir="out", use_cache=True):
    check = do_check(mint, use_cache=use_cache)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "check.json").write_text(to_json(check))
    (out / "card.html").write_text(render_html(check))
    t = check["token"]
    print(f"{t['name']} ({t['symbol']}): {check['signal']} — "
          f"{check['signal_text']}")
    for r in check["signal_reasons"]:
        print(f"  - {r}")
    print(f"Wrote {out / 'check.json'} and {out / 'card.html'}")
    return check


# -- HTTP server -------------------------------------------------------

class SwapCheckHandler(BaseHTTPRequestHandler):
    use_cache = True
    server_version = "SwapCheck/0.1"

    def log_message(self, fmt, *args):  # keep stdout readable
        sys.stderr.write("%s - %s\n" % (self.address_string(),
                                        fmt % args))

    def _send(self, status, body, content_type):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        # Solana Actions CORS: Blink clients are cross-origin.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods",
                         "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization, "
                         "Content-Encoding, Accept-Encoding")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status, obj):
        self._send(status, json.dumps(obj, indent=2,
                                      ensure_ascii=False),
                   "application/json")

    def _mint_param(self, parsed):
        qs = urllib.parse.parse_qs(parsed.query)
        mint = (qs.get("mint") or [""])[0].strip()
        return mint or None

    def do_OPTIONS(self):
        self._send(200, b"", "text/plain")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        try:
            if path == "/actions.json":
                return self._send_json(200, actions.actions_json())
            if path in ("/check", "/actions/check"):
                mint = self._mint_param(parsed)
                if not mint:
                    return self._send_json(
                        400, actions.action_error(
                            "Give a token mint: ?mint=<MINT>"))
                check = do_check(mint, use_cache=self.use_cache)
                if path == "/check":
                    return self._send(200, render_html(check),
                                      "text/html; charset=utf-8")
                return self._send_json(
                    200, actions.action_get(check, mint))
            if path == "/":
                return self._send(
                    200,
                    "<!DOCTYPE html><html><body style='font-family:"
                    "system-ui;padding:24px'><h1>SwapCheck — check "
                    "before you swap</h1><p>Use "
                    "<code>/check?mint=&lt;SOLANA_MINT&gt;</code> for "
                    "a plain-language token check, or share a Blink: "
                    "<code>/actions/check?mint=&lt;SOLANA_MINT&gt;"
                    "</code>.</p></body></html>",
                    "text/html; charset=utf-8")
            return self._send_json(404, actions.action_error(
                "Not found. Try /check?mint=<MINT>"))
        except Exception as e:  # never leak a stack trace to a Blink
            return self._send_json(500, actions.action_error(
                f"The check failed: {e}"))

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        # Drain any request body so the connection stays well-formed.
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if path == "/actions/check":
            status, body = actions.post_response()
            return self._send_json(status, body)
        return self._send_json(404, actions.action_error("Not found."))


def serve(port, use_cache=True):
    SwapCheckHandler.use_cache = use_cache
    httpd = ThreadingHTTPServer(("127.0.0.1", port), SwapCheckHandler)
    print(f"SwapCheck serving on http://127.0.0.1:{port}/ "
          f"(/check?mint=..., /actions.json, /actions/check?mint=...) "
          f"— Ctrl+C to stop")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="SwapCheck — check a Solana token before you swap, "
                    "in plain words.")
    ap.add_argument("mint", nargs="?",
                    help="Solana token mint address")
    ap.add_argument("--out", default="out", help="output directory")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--serve", type=int, metavar="PORT",
                    help="run the web + Blink server on this port")
    args = ap.parse_args(argv)
    if args.serve:
        serve(args.serve, use_cache=not args.no_cache)
        return
    if not args.mint:
        ap.error("give a mint address, or --serve PORT")
    run(mint=args.mint, out_dir=args.out,
        use_cache=not args.no_cache)


if __name__ == "__main__":
    main()
