"""명령줄에서 시놉시스 고증 결과 JSON을 출력한다."""

from __future__ import annotations

import argparse
import sys

from src.api import check


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("synopsis")
    parser.add_argument("--period-hint")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(check(args.synopsis, args.period_hint).model_dump_json(indent=2))


if __name__ == "__main__":
    main()
