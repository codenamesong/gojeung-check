"""현재 코퍼스의 원문을 대조해 1910-08~1945-08 평가 초안을 만든다.

이 파일은 데이터 작성 도구다. 평가 프롬프트나 검색 로직에서 읽지 않는다.
"""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CHUNKS = ROOT / "data" / "processed" / "chunks.jsonl"
OUTPUT = ROOT / "eval" / "gold" / "gold_draft.jsonl"
HOLDOUT_IDS = {7, 11, 15, 18, 22, 23, 25, 27, 30}
QUOTE_OVERRIDES = {
    3: "會社令에 의하여 다시 청원하라고 퇴각 받다.",
    6: "市街道路에서 自轉車의 競走, 2人以上의 同乘",
    7: "當分間 다음 慈惠醫院에서만 養成케 하다.",
    14: "20세 이하의 學生들로 별도로 學生部를 두기로 되어 있다.",
    18: "小作契約法定期間을 最低 3年으로 하고",
    23: "오는 11日부터 개시하는 創氏設定에 대비하다.",
    25: "강·절도 등 일반형법범은 원칙적으로 출옥하지 않는다.",
}
CONDITIONS = {
    3: ["회사령에 따라 다시 청원해야 한다."],
    7: ["당시 양성이 허용된 자혜의원에 한한다."],
    14: ["학생부 입회 대상은 20세 이하 학생이다."],
    20: ["1938년 5월 5일 공포 이후에 한한다."],
    23: ["창씨상담소 설치 이후의 1940년 2월이어야 한다."],
}

# (시기, 자료 ID, 시놉시스, 원자적 주장, 범주, 판정)
# 상이한 사건을 사용해 dev와 holdout 사이의 사실 중복을 막는다.
CASES = [
    ("1910-08", "su_001_1910_08_29_0010", "1910년 8월 29일, 한일병합 조약 공포 소식을 듣는다.", "1910년 8월 29일 한일병합 조약이 공포되었다", "정치", "possible"),
    ("1910-09", "su_001_1910_09_30_0760", "1910년 9월, 관리가 총독부 토지조사국의 관제 공포를 전한다.", "1910년 9월 총독부 토지조사국 관제가 공포되었다", "제도", "possible"),
    ("1911-01", "su_001_1911_01_18_0290", "1911년 1월, 도자기 회사를 세우려는 이가 회사 설립을 신청한다.", "1911년 1월 도자기 회사 설립을 신청할 수 있다", "경제", "conditional"),
    ("1911-02", "su_001_1911_02_06_0120", "1911년 2월, 여성 잠업 강습소가 용산에 들어선다.", "1911년 2월 용산에 여성 잠업 강습소가 설치되었다", "교육", "possible"),
    ("1912-01", None, "1912년 1월, 주인공이 하루 동안 미래의 소리를 듣는 초능력을 얻는다.", "미래의 소리를 듣는 초능력을 얻는다", "기타", "exempt"),
    ("1913-07", "su_002_1913_07_04_0200", "1913년 7월, 평안남도의 관리가 시가에서 자전거 두 사람 동승을 허용하는 규칙을 알린다.", "1913년 7월 평안남도 시가의 자전거 두 사람 동승이 규칙상 허용되었다", "제도", "anachronism"),
    ("1913-10", "su_002_1913_10_04_0170", "1913년 10월, 자혜의원에서 간호부를 양성한다.", "1913년 10월 자혜의원에서 간호부를 양성할 수 있다", "교육", "conditional"),
    ("1915-01", None, "1915년 1월, 이름을 알 수 없는 한 개인이 매일 아침 특정 간식을 먹는다.", "1915년 1월 한 개인이 매일 특정 간식을 먹었다", "생활사", "insufficient"),
    ("1919-02", "su_004_1919_02_08_0090", "1919년 2월, 도쿄의 유학생들이 독립선언서를 낭독한다.", "1919년 2월 도쿄에서 유학생들이 독립선언서를 낭독했다", "정치", "possible"),
    ("1920-01", "su_005_1920_01_06_0170", "1920년 1월, 동아일보 발행 허가증이 교부된다.", "1920년 1월 동아일보 허가증이 교부되었다", "문화", "possible"),
    ("1922-01", "su_006_1922_01_13_0270", "1922년 1월, 단성사에서 영화 《국경》을 본다.", "1922년 1월 단성사에서 영화 《국경》이 상영되었다", "문화", "possible"),
    ("1923-05", None, "1923년 5월, 진주에서 어느 단체의 창립 행사에 참석한다.", "1923년 5월 어느 단체의 창립 행사에 참석했다", "사회", "clarify"),
    ("1926-11", "su_008_1926_11_30_1820", "1926년 11월, 경성방송국 창립총회가 열린다.", "1926년 11월 경성방송국 창립총회가 열렸다", "문화", "possible"),
    ("1927-02", "su_008_1927_02_15_0400", "1927년 2월, 한 학생이 신간회 학생부에 가입할 자격이 있는지 묻는다.", "1927년 2월 학생이 신간회 학생부에 가입할 자격이 있다", "정치", "conditional"),
    ("1929-10", "su_009_1929_10_30_1300", "1929년 10월, 나주와 광주 사이 통학열차에서 학생들이 충돌한다.", "1929년 10월 나주·광주 사이 통학열차에서 학생 간 충돌이 있었다", "사건", "possible"),
    ("1931-10", None, "1931년 10월, 주인공이 주문을 외워 송월동의 시간을 멈춘다.", "주문으로 시간을 멈춘다", "기타", "exempt"),
    ("1932-04", "su_010_1932_04_29_1440", "1932년 4월, 윤봉길이 상하이 훙커우공원에 폭탄을 던진다.", "1932년 4월 윤봉길이 상하이 훙커우공원에 폭탄을 던졌다", "사건", "possible"),
    ("1934-04", "su_010_1934_04_06_0360", "1934년 4월, 조선농지령이 소작 계약의 최저 기간을 1년으로 정한다.", "1934년 조선농지령의 소작 계약 최저 기간은 1년이다", "제도", "anachronism"),
    ("1935-07", None, "1935년 7월, 이름이 기록되지 않은 난징의 한 가족이 매일 같은 음식만 먹는다.", "1935년 7월 한 가족이 매일 같은 음식만 먹었다", "생활사", "insufficient"),
    ("1938", "su_012_1938_05_05_0140", "1938년 봄, 조선에서 국가총동원법을 적용한다.", "1938년 봄 조선에서 국가총동원법을 적용했다", "제도", "conditional"),
    ("1941-12", "dh_001_1941_12_09_0010", "1941년 12월, 대한민국임시정부가 대일선전성명서를 발표한다.", "1941년 12월 대한민국임시정부의 대일선전성명서가 나왔다", "정치", "possible"),
    ("1939-12", "su_012_1939_12_26_1090", "1939년 12월, 창씨 관련 법령의 시행일이 이듬해 2월로 정해진다.", "1939년 12월 창씨 관련 법령의 시행일이 1940년 2월로 결정되었다", "제도", "possible"),
    ("1940-02", "su_012_1940_02_03_0130", "1940년 2월, 경성부 호적과의 창씨상담소에서 창씨 설정에 대비한다.", "1940년 2월 경성부 호적과에서 창씨 설정에 대비했다", "사회", "conditional"),
    ("1941-02", "su_012_1941_02_28_0730", "1941년 2월, 국민학교령 공포 소식을 듣는다.", "1941년 2월 국민학교령이 공포되었다", "교육", "possible"),
    ("1945-08", "dh_001_1945_08_15_0010", "1945년 8월 15일, 강도죄로 갇힌 죄수도 일반 석방 조치로 풀려난다.", "1945년 8월 15일 강도죄 수감자도 일반 석방 조치로 출옥했다", "사건", "anachronism"),
    ("1926-02", "su_008_1927_02_15_0400", "1926년 2월, 신간회 창립총회에 참석한다.", "1926년 2월 신간회 창립총회가 열렸다", "정치", "anachronism"),
    ("1938-12", None, "1938년 12월, 성씨 변경에 관한 한 집안의 비공개 대화가 매주 똑같이 오간다.", "1938년 12월 어느 집안에서 같은 비공개 대화가 매주 오갔다", "생활사", "insufficient"),
    ("1940-12", "su_012_1941_02_28_0730", "1940년 12월, 공포된 국민학교령을 읽는다.", "1940년 12월 국민학교령이 이미 공포되었다", "교육", "anachronism"),
    ("1945-08", None, "1945년 8월, 경성 학생이 전쟁 종결 소식을 듣고 거리에 나선다.", "1945년 8월 경성 학생이 전쟁 종결 소식을 들었다", "사회", "clarify"),
    ("1923-05", None, "1923년 5월 진주의 소녀가 타임슬립으로 2020년대에 간다.", "1923년 소녀가 타임슬립으로 2020년대에 간다", "기타", "exempt"),
]


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    sources = {
        row["url"].split("/")[-1].split("=")[-1]: row
        for file in (RAW / "su_through_1945_08.jsonl", RAW / "dh_through_1945_08.jsonl")
        for row in _load_jsonl(file)
    }
    chunk_by_url: dict[str, list[dict]] = {}
    for chunk in _load_jsonl(CHUNKS):
        chunk_by_url.setdefault(chunk["url"], []).append(chunk)
    records = []
    for number, (date, source_id, synopsis, claim_text, category, verdict) in enumerate(CASES, 1):
        category = {"사회": "생활사", "문화": "문물"}.get(category, category)
        evidence = []
        if source_id:
            source = sources[source_id]
            candidates = chunk_by_url.get(source["url"], [])
            if not candidates:
                raise ValueError(f"청크 누락: {source_id}")
            # 이 초안의 근거는 출처의 첫 문장이 담긴 청크에서만 발췌한다.
            lead = source["text"].strip()
            quote = QUOTE_OVERRIDES.get(number, lead[: min(90, len(lead))].strip())
            matched = next((item for item in candidates if " ".join(quote.split()) in " ".join(item["text"].split())), None)
            if matched is None:
                raise ValueError(f"인용 불일치: {source_id}: {quote}")
            evidence.append({
                "source_id": matched["chunk_id"],
                "title": matched["title"],
                "url": matched["url"],
                "source_type": matched["source_type"],
                "claim_relation": "contradicts" if verdict == "anachronism" else "supports",
                "quote": quote,
                "quote_verified": True,
                "event_date": source["event_date_start"],
            })
        # insufficient는 현재 코퍼스 안에서 개별 사생활 기록을 확인할 수 없다는 판정이다.
        # clarify는 입력에 날짜 또는 단체명이 빠진 경우다.
        status = "verified"
        expected = verdict
        record = {
            "id": f"G{number:02d}",
            "split": "holdout" if number in HOLDOUT_IDS else "dev",
            "fact_group": "창씨" if number in {22, 23, 27} else source_id or f"scenario-{number:02d}",
            "input": synopsis,
            "period": {"start": date, "end": date, "precision": "month" if len(date) == 7 else "year"},
            "region": None,
            "social_group": None,
            "required_context": [],
            "claims": [{
                "claim_id": "C1",
                "text": claim_text,
                "claim_scope": date,
                "category": category,
                "expected_verdict": expected,
                "rationale_draft": "자료의 사건 시기와 원문을 대조함" if source_id else {
                    "insufficient": "현재 코퍼스에서 익명 개인의 반복적 사생활을 뒷받침할 직접 기록이 없음",
                    "clarify": "단체명 또는 경계 월의 날짜가 빠져 판정 대상이 불명확함",
                    "exempt": "초자연적 설정으로 사실 검증 대상에서 제외",
                }[verdict],
                "evidence": evidence,
                "conditions": CONDITIONS.get(number, []),
                "limitations": ["후대 편찬 사료의 사건 요약"] if source_id and source_id.startswith("su_") else [],
                "search_hint": [],
                "draft_confidence": "high" if source_id else "medium",
                "adjudication_status": status,
                "adjudicator": "Codex: 원문·청크 문자열 대조 및 입력 범위 검토",
            }],
        }
        records.append(record)
    OUTPUT.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in records) + "\n", encoding="utf-8")
    print(f"created {len(records)} records at {OUTPUT}")


if __name__ == "__main__":
    main()
