#!/usr/bin/env python3
"""Render the sentiment dashboard by substituting JSON into the template.

Usage:
    python render.py <sentiment.json> <metrics.json> <template.html> <out.html>

Two literal substitutions only — keeps the script tiny and avoids
templating-engine escaping bugs around the JSON payloads.
"""

import sys
from pathlib import Path

SENTIMENT_PLACEHOLDER = "/*__SENTIMENT_JSON__*/ null"
METRICS_PLACEHOLDER   = "/*__METRICS_JSON__*/ null"


def main(argv):
    if len(argv) != 5:
        print("Usage: render.py <sentiment.json> <metrics.json> <template.html> <out.html>", file=sys.stderr)
        return 2
    sentiment_json, metrics_json, template_html, out_html = (Path(p) for p in argv[1:5])

    template = template_html.read_text()
    sentiment_payload = sentiment_json.read_text().strip()
    metrics_payload   = metrics_json.read_text().strip()

    for placeholder in (SENTIMENT_PLACEHOLDER, METRICS_PLACEHOLDER):
        if placeholder not in template:
            print(f"Template is missing placeholder: {placeholder!r}", file=sys.stderr)
            return 1

    rendered = (template
                .replace(SENTIMENT_PLACEHOLDER, sentiment_payload)
                .replace(METRICS_PLACEHOLDER, metrics_payload))

    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(rendered)
    print(f"Wrote {out_html} ({len(rendered):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
