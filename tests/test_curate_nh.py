"""붙여넣기 쪽 경계가 잘못 합쳐져 출처가 바뀌지 않는지 확인한다."""

from __future__ import annotations

import pytest

from src.curate_nh import split_manual_pages


def test_manual_pages_ignore_front_matter_and_keep_page_boundaries() -> None:
    text = (
        "목 차\n개 요 ··· 1\n"
        "1\n개 요\n" + "첫 쪽 본문. " * 20
        + "\n2 청일전쟁과 갑오개혁\n" + "둘째 쪽 본문. " * 20
        + "\n개 요 3\n" + "셋째 쪽 본문. " * 20
    )
    pages = split_manual_pages(text, range(1, 4), "청일전쟁과 갑오개혁")
    assert set(pages) == {1, 2, 3}
    assert "목 차" not in pages[1]
    assert "둘째 쪽" not in pages[1]
    assert "셋째 쪽" not in pages[2]
    assert "셋째 쪽" in pages[3]


def test_manual_pages_reject_missing_page() -> None:
    with pytest.raises(ValueError, match="2쪽 머리말"):
        split_manual_pages("1\n개 요\n" + "본문 " * 30, range(1, 3), "예시")
