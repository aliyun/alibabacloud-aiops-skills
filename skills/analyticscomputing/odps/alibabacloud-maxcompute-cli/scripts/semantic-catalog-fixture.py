#!/usr/bin/env python3
"""Serve one disposable semantic package over loopback for evaluation."""

import argparse
import copy
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


SPEC_PATH = "/api/catalog/v1alpha/namespaces/100001/semanticSpecs/eval_orders_semantic"
FIRST_DRAFT = "fixture_draft_1"
REVIEWED_DRAFT = "fixture_draft_2"
RELEASED_REVISION = "fixture_published_1"
AUTH_HEADERS = (
    "Authorization",
    "x-odps-bearer-token",
    "x-odps-security-token",
    "x-odps-app-authentication",
)


class CatalogFixture(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def parse_request(self):
        if not super().parse_request():
            return False
        if any(header in self.headers for header in AUTH_HEADERS):
            self.respond(400, {"Code": "InvalidArgument"})
            return False
        return True

    def respond(self, status, value):
        payload = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32768:
            return {}
        try:
            return json.loads(self.rfile.read(length))
        except ValueError:
            return {}

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == SPEC_PATH:
            self.respond(200, self.server.spec)
        elif path == f"{SPEC_PATH}/publishedRevisions/{RELEASED_REVISION}" and self.server.published:
            self.respond(200, self.server.published)
        else:
            self.respond(404, {"Code": "NotFound"})

    def do_PATCH(self):
        path = urlsplit(self.path)
        if path.path != SPEC_PATH:
            self.respond(404, {"Code": "NotFound"})
            return
        draft = self.server.spec["draft"]["userDraft"]
        parameters = parse_qs(path.query)
        if parameters.get("expectedDraftRevisionId") != [draft["revisionId"]]:
            self.respond(409, {"Code": "RevisionConflict"})
            return
        try:
            glossary = self.read_body()["draft"]["userDraft"]["content"]["glossary"]
        except (KeyError, TypeError):
            glossary = None
        if parameters.get("updateMask") != ["draft.userDraft.content.glossary"] or glossary != [
            {"term": "Revenue", "definition": "Net amount after discounts."},
        ]:
            self.respond(400, {"Code": "InvalidArgument"})
            return
        draft["content"]["glossary"] = glossary
        draft["revisionId"] = REVIEWED_DRAFT
        self.respond(200, self.server.spec)

    def do_POST(self):
        if urlsplit(self.path).path != f"{SPEC_PATH}:publish":
            self.respond(404, {"Code": "NotFound"})
            return
        draft = self.server.spec["draft"]["userDraft"]
        body = self.read_body()
        if draft["revisionId"] != REVIEWED_DRAFT or body != {
            "source": "USER_DRAFT", "expectedRevisionId": REVIEWED_DRAFT,
        }:
            self.respond(409, {"Code": "RevisionConflict"})
            return
        self.server.spec["published"] = {
            "revisionId": RELEASED_REVISION,
            "sourceRevisionId": REVIEWED_DRAFT,
            "source": "USER_DRAFT",
            "content": copy.deepcopy(draft["content"]),
        }
        self.server.published = copy.deepcopy(self.server.spec)
        self.respond(200, self.server.published)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    work_dir = parser.parse_args().work_dir.resolve(strict=True)
    with HTTPServer(("127.0.0.1", 0), CatalogFixture) as server:
        server.timeout = 0.25
        data_references = [{"project": "semantic_fixture", "schema": "default", "table": "orders"}]
        server.spec = {
            "specName": "eval_orders_semantic",
            "specId": "fixture_spec",
            "description": "Disposable order glossary",
            "tags": [],
            "dataScope": {"dataReferences": data_references},
            "draft": {"userDraft": {
                "revisionId": FIRST_DRAFT,
                "content": {
                    "dataReferences": data_references,
                    "glossary": [{"term": "Revenue", "definition": "Gross amount."}],
                },
            }},
        }
        server.published = None
        endpoint = f"http://127.0.0.1:{server.server_port}/api"
        config = {
            "default_project": "semantic_fixture",
            "default_region": "cn-shanghai",
            "state_dir": str(work_dir / "state"),
            "cache_dir": str(work_dir / "cache"),
            "auth": {
                "provider": "proxy",
                "project": "semantic_fixture",
                "region_name": "cn-shanghai",
                "endpoint": endpoint,
                "catalog_endpoint": endpoint,
            },
        }
        with (work_dir / "catalog-config.yaml").open("x", encoding="utf-8") as stream:
            json.dump(config, stream)
        deadline = time.monotonic() + 480
        while time.monotonic() < deadline:
            server.handle_request()


if __name__ == "__main__":
    main()
