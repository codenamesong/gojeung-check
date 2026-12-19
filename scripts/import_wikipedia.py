"""명시된 한국어 위키백과 문서만 API로 가져와 보조 자료로 저장한다."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from src.config import PROJECT_ROOT


API_URL = "https://ko.wikipedia.org/w/api.php"
USER_AGENT = "gojeung-check/0.1 (https://github.com/codenamesong)"
TITLES = ("일제강점기", "3·1 운동", "대한민국 임시정부", "신간회", "한국의 독립운동")
OUTPUT = PROJECT_ROOT / "data" / "raw" / "reference" / "wikipedia.jsonl"
LICENSE = "CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)"


def fetch_article(title: str) -> dict[str, object]:
    params = urlencode({
        "action": "query", "prop": "extracts|revisions", "explaintext": "1",
        "exsectionformat": "wiki", "rvprop": "ids|timestamp", "redirects": "1",
        "titles": title, "format": "json", "formatversion": "2", "maxlag": "5",
    })
    request = Request(f"{API_URL}?{params}", headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.load(response)
            if "error" in data:
                raise ValueError(f"위키백과 API 오류: {data['error'].get('code', 'unknown')}")
            page = data["query"]["pages"][0]
            if page.get("missing") or not page.get("extract") or not page.get("revisions"):
                raise ValueError(f"문서 본문이나 판본을 찾을 수 없습니다: {title}")
            revision = page["revisions"][0]
            revision_id = revision["revid"]
            history_url = f"https://ko.wikipedia.org/w/index.php?title={quote(page['title'])}&action=history"
            return {
                "title": page["title"], "text": page["extract"],
                "url": f"https://ko.wikipedia.org/w/index.php?oldid={revision_id}",
                "source_type": "wikipedia", "evidence_type": "retrospective",
                "event_date_start": None, "event_date_end": None,
                "valid_from": None, "valid_to": None, "published_at": None,
                "region": None, "topic": [], "license": LICENSE,
                "attribution": f"위키백과 기여자 · 편집 이력: {history_url}",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "revision_id": revision_id, "revision_timestamp": revision["timestamp"],
            }
        except HTTPError as exc:
            if exc.code not in {429, 503} or attempt == 2:
                raise
            time.sleep(min(int(exc.headers.get("Retry-After", "2")), 30))
    raise RuntimeError("위키백과 응답을 받지 못했습니다")


def main() -> None:
    documents = []
    for title in TITLES:
        documents.append(fetch_article(title))
        print(f"가져옴: {title} (판본 {documents[-1]['revision_id']})")
        time.sleep(0.5)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".jsonl.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for document in documents:
            stream.write(json.dumps(document, ensure_ascii=False) + "\n")
    temporary.replace(OUTPUT)
    print(f"{len(documents)}건 저장: {OUTPUT}")


if __name__ == "__main__":
    main()
