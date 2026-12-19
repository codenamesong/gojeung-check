"""한글 질의의 한자 표제어 확장을 확인한다."""

from src.term_aliases import hanja_aliases, normalize_hanja


def test_longest_historical_terms_first() -> None:
    mapping = {"형평사": "衡平社", "형평사청년": "衡平社靑年", "신간회": "新幹會"}
    assert hanja_aliases("진주 형평사청년과 신간회", mapping) == ["衡平社靑年", "新幹會", "衡平社", "晋州"]


def test_hanja_normalization_preserves_original_source() -> None:
    original = "衡平社가 晋州에서 조직되다."
    assert normalize_hanja(original).startswith("형평사가 진주에서")
    assert original.startswith("衡平社")


def test_verified_short_core_terms_have_hanja_aliases() -> None:
    assert set(hanja_aliases("양반집 노비 남자")) == {"兩班", "奴婢"}
    assert {"通譯官", "通譯"}.issubset(hanja_aliases("조선총독부 엘리트 통역관"))
    assert {"通譯生", "通譯"}.issubset(hanja_aliases("통역생"))
    assert "國民學校令" in hanja_aliases("1940년 국민학교령 공포")
