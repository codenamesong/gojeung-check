"""시놉시스의 시기와 경계 연도 모호성을 확인한다."""

from __future__ import annotations

import re

from src.config import load_config
from src.schemas import Clarification, Period


YEAR_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})(?!\d)")
MONTH_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})(?:년\s*(?=\d{1,2}\s*월)|[-./])\s*(1[0-2]|0?[1-9])(?!\d)(?:\s*월)?")
DECADE_RE = re.compile(r"(?<!\d)(18\d0|19\d0|20\d0)\s*년대")
DAY_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})(?:년\s*|[-./])\s*(1[0-2]|0?[1-9])(?:월\s*|[-./])\s*([0-3]?\d)(?!\d)(?:일)?")
SEASON_RE = re.compile(r"(?<!\d)(18\d{2}|19\d{2}|20\d{2})년\s*(봄|여름|가을|겨울)")
SEASON_MONTHS = {"봄": (3, 5), "여름": (6, 8), "가을": (9, 11)}


def resolve_period(synopsis: str, period_hint: str | None = None) -> tuple[Period, list[Clarification]]:
    """명시된 연월을 우선하고 프로토타입 밖·경계 시기는 되묻는다."""
    config = load_config()
    source = period_hint.strip() if period_hint and period_hint.strip() else synopsis
    monthly = [(int(year), int(month)) for year, month in MONTH_RE.findall(source)]
    seasons = [(int(year), name) for year, name in SEASON_RE.findall(source)]
    decades = [int(year) for year in DECADE_RE.findall(source)]
    winter_ambiguous = False
    if decades:
        years = [int(year) for year in YEAR_RE.findall(source)]
        start = f"{min(years):04d}-01"
        end = f"{max([*years, *(year + 9 for year in decades)]):04d}-12"
        precision = "year"
    elif monthly:
        start = f"{min(monthly)[0]:04d}-{min(monthly)[1]:02d}"
        end = f"{max(monthly)[0]:04d}-{max(monthly)[1]:02d}"
        precision = "month"
    elif seasons and all(name in SEASON_MONTHS for _, name in seasons):
        start_year, start_month = min((year, SEASON_MONTHS[name][0]) for year, name in seasons)
        end_year, end_month = max((year, SEASON_MONTHS[name][1]) for year, name in seasons)
        start, end = f"{start_year:04d}-{start_month:02d}", f"{end_year:04d}-{end_month:02d}"
        precision = "month"
    else:
        winter_ambiguous = any(name == "겨울" for _, name in seasons)
        years = [int(year) for year in YEAR_RE.findall(source)]
        if not years:
            return (
                Period(start=config.period_start, end=config.period_end, precision="unknown"),
                [Clarification(field="period", question="배경 연도는 언제인가요?", why_it_matters="시기를 알아야 자료를 제한할 수 있습니다.")],
            )
        start, end = f"{min(years):04d}-01", f"{max(years):04d}-12"
        precision = "year"

    period = Period(start=start, end=end, precision=precision)
    questions: list[Clarification] = []
    if winter_ambiguous:
        questions.append(Clarification(
            field="month", question="겨울 배경이 1~2월인가요, 12월인가요?",
            why_it_matters="겨울은 두 해에 걸쳐 사건·제도의 적용 시기가 달라질 수 있습니다.",
        ))
    if outside_scope(period):
        return period, []
    if start < config.period_start or end > config.period_end:
        questions.append(Clarification(
            field="month", question="경계 연도의 몇 월인가요?",
            why_it_matters="1910년 8월 이전이나 1945년 8월 이후는 현재 검증 범위 밖입니다.",
        ))
    elif start == "1910-08" and not any(year == "1910" and int(month) == 8 for year, month, _ in DAY_RE.findall(source)):
        questions.append(Clarification(
            field="day", question="1910년 8월 며칠인가요?",
            why_it_matters="8월 29일 전후로 통치 제도와 국호가 달라집니다.",
        ))
    elif start == "1945-08" and not any(year == "1945" and int(month) == 8 for year, month, _ in DAY_RE.findall(source)):
        questions.append(Clarification(
            field="day", question="1945년 8월 며칠인가요?",
            why_it_matters="8월 15일 전후로 통치 주체가 달라집니다.",
        ))
    if re.search(r"(?:어느|어떤)\s+단체", synopsis):
        questions.append(Clarification(
            field="organization", question="어느 단체를 말하나요?",
            why_it_matters="단체마다 창립 시기와 활동이 다릅니다.",
        ))
    return period, questions


def outside_scope(period: Period) -> bool:
    config = load_config()
    return period.end < config.period_start or period.start > config.period_end
