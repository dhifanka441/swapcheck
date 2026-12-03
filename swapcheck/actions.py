"""Solana Actions (Blink) layer for SwapCheck.

The same plain-language check, unfurlable from a link. Endpoints
(served by `run.py --serve PORT`, see cli.py):

  GET  /actions.json
       The Actions rules file: maps /actions/** on this host to the
       API paths below, so Blink clients (wallets, X, dial.to) can
       find the action.

  GET  /actions/check?mint=<MINT>
       A Solana Action GET response (type "action"). Its description
       IS the plain-language verdict summary from the live check, so
       the answer is readable right inside the Blink — no click
       needed. The one linked action points back at the same endpoint
       ("See the full check" opens the card page in a browser via
       /check?mint=...).

  POST /actions/check?mint=<MINT>
       SwapCheck is read-only: it never asks anyone to sign or send
       anything. A POST therefore returns an ActionError JSON saying
       exactly that. That honesty is a feature, not a stub.

The icon URL must be an absolute URL on the project's own domain.
Phase 1 ships a placeholder on the future domain
(https://swapcheck.example.com/icon.png); set SWAPCHECK_BASE_URL at
deploy time to point it (and the action links) at the real host.
"""

import os
import urllib.parse

from .card import verdict_summary

DEFAULT_BASE_URL = "https://swapcheck.example.com"


def base_url():
    return os.environ.get("SWAPCHECK_BASE_URL", DEFAULT_BASE_URL) \
        .rstrip("/")


def icon_url():
    return f"{base_url()}/icon.png"


def actions_json():
    """The /actions.json rules document."""
    return {
        "rules": [
            {"pathPattern": "/actions/**", "apiPath": "/actions/**"},
            {"pathPattern": "/check", "apiPath": "/actions/check"},
        ]
    }


def action_get(check, mint):
    """Solana Action GET JSON for one completed check."""
    b = base_url()
    return {
        "type": "action",
        "icon": icon_url(),
        "title": f"SwapCheck: {check['token']['name']} "
                 f"({check['token']['symbol']}) — "
                 f"{check['signal']} {check['signal_text']}",
        "description": verdict_summary(check)
                       + " This is a simple check, not financial "
                         "advice.",
        "label": "Check before you swap",
        "links": {
            "actions": [
                {
                    "label": "See the full check",
                    "href": f"{b}/actions/check?mint="
                            f"{urllib.parse.quote(mint)}",
                },
                {
                    "type": "external-link",
                    "label": "Open the card page",
                    "href": f"{b}/check?mint="
                            f"{urllib.parse.quote(mint)}",
                },
            ]
        },
    }


def action_error(message):
    """Solana Actions error body (ActionError)."""
    return {"message": message}


READ_ONLY_MESSAGE = (
    "SwapCheck is read-only. It only looks at public data and gives "
    "you a simple check — it never asks you to sign or send anything, "
    "and there is nothing to submit. Open the link to read the check."
)


def post_response():
    """What a POST to the action endpoint returns: (status, body)."""
    return 400, action_error(READ_ONLY_MESSAGE)
