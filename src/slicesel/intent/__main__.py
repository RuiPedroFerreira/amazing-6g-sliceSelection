"""Translate an English service request read from standard input."""
import argparse
from datetime import datetime, timezone
import json
import sys
from urllib.error import URLError

from slicesel.intent import ollama_translator, rules_parser


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("rules", "ollama", "auto"), default="auto",
                        help="auto can use rules on model failure; a request for clarification is returned to the user")
    parser.add_argument("--at", help="request time as an ISO 8601 timestamp with a time zone")
    args = parser.parse_args()
    text = sys.stdin.read()
    try:
        now = datetime.fromisoformat(args.at) if args.at else datetime.now(timezone.utc)
        if now.tzinfo is None:
            raise ValueError("The request time must include a time zone")
        engine = args.engine
        if engine == "auto":
            request, engine = ollama_translator.translate_with_fallback(text, now=now)
        elif engine == "rules":
            request = rules_parser.translate(text, now=now)
        else:
            request = ollama_translator.translate(text, now=now)
    except (ValueError, KeyError, URLError, TimeoutError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps({"engine": engine, "request": request.model_dump(mode="json", exclude_none=True)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
