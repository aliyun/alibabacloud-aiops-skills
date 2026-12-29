# Specialist handoff
The diagnostic entry owns the per-conversation offer. Render two options, then wait. Prefer a structured host control; use only the clean text card if unavailable. Show the actual verified specialist, never customer identifiers or a fabricated offer. A local specialist already present needs no download; an unavailable catalogue cannot authorize download or installation.

The offer is one-shot in the same session and expires after 300 seconds. A consumes the offer once. B, dismissal, silence, a different turn, or expiration do not release an endpoint.

`scripts/skill_catalog.py` is an offline catalogue/receipt CLI, not a direct customer entry: its `--json` output is an internal envelope and may contain state/tokens; customer-facing text must come from the v3 handoff answer or the text-mode `_offer_text` renderer.

After A, return only the official portal `portalUrl` and self-service `steps` guidance for the customer to download and install. Do not download, install, or run anything on the customer's behalf, and do not claim any installation outcome. For suspected abuse, the specialist checks observations; only the customer can establish the business intent of traffic.
