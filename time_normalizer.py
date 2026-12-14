import math
import re


NUMBER_WORDS = {
    "mot": 1,
    "một": 1,
    "hai": 2,
    "two": 2,
    "ba": 3,
    "three": 3,
    "bon": 4,
    "bốn": 4,
    "four": 4,
    "nam": 5,
    "năm": 5,
    "five": 5,
    "sau": 6,
    "six": 6,
    "bay": 7,
    "bảy": 7,
    "seven": 7,
    "tam": 8,
    "tám": 8,
    "eight": 8,
    "chin": 9,
    "chín": 9,
    "nine": 9,
    "muoi": 10,
    "mười": 10,
    "ten": 10,
    "muoi hai": 12,
    "mười hai": 12,
    "twelve": 12,
}


def _normalize_ascii(text: str) -> str:
    import unicodedata

    ascii_text = unicodedata.normalize("NFKD", text)
    return "".join(char for char in ascii_text if not unicodedata.combining(char)).lower()


def normalize_time_to_days(text: str) -> str:
    """Convert delivery time expressions in text to an equivalent number of days."""
    normalized = text.strip()

    number_pattern = r"(?:\d+(?:[.,]\d+)?|mot|một|hai|ba|bon|bốn|năm|nam|sau|bay|bảy|tam|tám|chin|chín|muoi|mười|ten|eleven|twelve|one|two|three|four|five|six|seven|eight|nine)"

    def number_value(value: str) -> float:
        value = value.lower().strip().replace(",", ".")
        if value.isdigit() or re.fullmatch(r"\d+\.\d+", value):
            return float(value)
        ascii_value = _normalize_ascii(value)
        return float(NUMBER_WORDS.get(ascii_value, NUMBER_WORDS.get(value, 1)))

    def format_days(value: float) -> str:
        value = max(0, math.ceil(value))
        return str(value)

    unit_patterns = [
        (
            re.compile(rf"\b({number_pattern})\s*(năm|nam|years?|yrs?)\b", re.I),
            365,
        ),
        (
            re.compile(rf"\b({number_pattern})\s*(tháng|thang|months?|mos?)\b", re.I),
            30,
        ),
        (
            re.compile(rf"\b({number_pattern})\s*(tuần|tuan|weeks?|wks?)\b", re.I),
            7,
        ),
        (
            re.compile(rf"\b({number_pattern})\s*(ngày|ngay|days?|d)\b", re.I),
            1,
        ),
        (
            re.compile(rf"\b({number_pattern})\s*(giờ|gio|hours?|hrs?)\b", re.I),
            1 / 24,
        ),
    ]

    for pattern, multiplier in unit_patterns:
        normalized = pattern.sub(
            lambda match: f"{format_days(number_value(match.group(1)) * multiplier)} ngày",
            normalized,
        )

    replacements = [
        (r"\b(hôm nay|hom nay|today|same day|trong ngay|trong ngày|within the day)\b", "1 ngày"),
        (r"\b(tuần này|tuan nay|this week)\b", "7 ngày"),
        (r"\b(tháng sau|thang sau|next month)\b", "30 ngày"),
        (r"\b(tuần sau|tuan sau|next week)\b", "7 ngày"),
        (r"\b(năm sau|nam sau|next year)\b", "365 ngày"),
    ]
    for pattern, replacement in replacements:
        normalized = re.sub(pattern, replacement, normalized, flags=re.I)

    normalized = re.sub(r"\bngày\b", "ngày", normalized, flags=re.I)
    return re.sub(r"\s+", " ", normalized).strip()
