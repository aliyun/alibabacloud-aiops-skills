#!/usr/bin/env python3
"""
bruteforce_knowledge.py -- embedded manual-guidance knowledge (NO cloud calls)
==============================================================================
SECURITY: This script performs NO API call and NO I/O beyond stdout printing.
It serves the fixed, ticket-grounded guidance wording for this tier so the
Agent relays VERIFIED text instead of model memory (anti-hallucination layer:
knowledge is embedded in _constants.KNOWLEDGE_TOPICS, never improvised).

Every remediation below is a MANUAL step the customer performs in the ECS
console, in the Cloud Assistant page, via VNC, or inside the guest OS. This
skill never executes any of it.

Usage:
  python3 scripts/bruteforce_knowledge.py --list-topics
  python3 scripts/bruteforce_knowledge.py --topic unlock-windows-account
  python3 scripts/bruteforce_knowledge.py --topic handoff-matrix --json
"""

from __future__ import annotations

import argparse
import json
import sys

from _constants import HELP_DOCS, KNOWLEDGE_TOPICS


def get_topic(key: str) -> dict:
    """Return the embedded topic; raises KeyError with the valid list."""
    if key not in KNOWLEDGE_TOPICS:
        raise KeyError("unknown topic '{}'".format(key))
    return KNOWLEDGE_TOPICS[key]


assert "unlock-windows-account" in KNOWLEDGE_TOPICS
assert get_topic("handoff-matrix")["steps"], "handoff matrix must not be empty"
_found = False
try:
    get_topic("no-such-topic")
except KeyError:
    _found = True
assert _found, "unknown topic must raise"


def topic_docs(topic: dict) -> list:
    """Resolve a topic's doc keys to (title, url) pairs. Only embedded,
    ticket-traced URLs are ever printed -- no model-memory links."""
    out = []
    for key in topic.get("docs") or []:
        doc = HELP_DOCS.get(key)
        if doc:
            out.append({"title": doc["title"], "url": doc["url"]})
    return out


def render_human(key: str, topic: dict) -> None:
    print("=" * 78)
    print(" {}".format(topic["title"]))
    print(" (manual guidance only -- this skill never applies changes)")
    print("=" * 78)
    print("\nSummary: {}".format(topic["summary"]))
    print("\nSteps:")
    for i, step in enumerate(topic["steps"], 1):
        print("{}. {}".format(i, step))
    if topic.get("warnings"):
        print("\nWarnings:")
        for w in topic["warnings"]:
            print("!! {}".format(w))
    docs = topic_docs(topic)
    if docs:
        print("\nOfficial references (ticket-traced, cite verbatim):")
        for d in docs:
            print("- {}: {}".format(d["title"], d["url"]))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="bruteforce_knowledge.py",
        description=("Embedded manual-guidance wording for ECS brute-force "
                     "defense (read-only knowledge, no cloud API calls)"),
    )
    parser.add_argument("--list-topics", action="store_true",
                        help="list available guidance topics")
    parser.add_argument("--topic", default=None, metavar="KEY",
                        help="topic key to print")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    if args.list_topics or not args.topic:
        if args.json:
            print(json.dumps({
                "topics": [
                    {"key": k, "title": v["title"], "summary": v["summary"]}
                    for k, v in KNOWLEDGE_TOPICS.items()
                ],
                "status": "OK",
            }, indent=2))
        else:
            print("Available guidance topics:")
            for k, v in KNOWLEDGE_TOPICS.items():
                print("  {:<26} {}".format(k, v["title"]))
            print("\nRun --topic <key> for the fixed wording.")
        print("\nSTATUS: OK")
        print("NEXT_ACTION: pick the topic matching the confirmed scenario "
              "and relay it verbatim alongside the triage report")
        return

    try:
        topic = get_topic(args.topic)
    except KeyError as e:
        print("[ERROR] {}".format(e), file=sys.stderr)
        print("Valid topics: {}".format(", ".join(sorted(KNOWLEDGE_TOPICS))),
              file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: re-run with one of the listed topic keys; never "
              "invent guidance text")
        sys.exit(1)

    if args.json:
        payload = dict(topic)
        payload["key"] = args.topic
        payload["references"] = topic_docs(topic)
        payload["status"] = "OK"
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        render_human(args.topic, topic)
    print("\nSTATUS: OK")
    print("NEXT_ACTION: relay this guidance verbatim to the customer; every "
          "step is executed by the customer in the console or guest OS, "
          "never by this skill")


if __name__ == "__main__":
    main()
