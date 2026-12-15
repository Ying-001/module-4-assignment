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


def _parse_delivery_days(text: str) -> float | None:
    text = text.lower().strip()
    ascii_text = _normalize_ascii(text)

    range_match = re.search(
        r"(?:t(?:ừ|u)\s*)?(\d+(?:[.,]\d+)?)\s*(?:-|đến|to)\s*(\d+(?:[.,]\d+)?)"
        r"\s*(ngày|ngay|day|days|tuần|tuan|week|weeks|giờ|gio|hour|hours)\b",
        ascii_text,
        re.I,
    )
    if range_match:
        start = float(range_match.group(1).replace(",", "."))
        end = float(range_match.group(2).replace(",", "."))
        unit = range_match.group(3)
        if unit in {"ngay", "day", "days"}:
            return float(end)
        if unit in {"tuần", "tuan", "week", "weeks"}:
            return float(end) * 7
        if unit in {"gio", "hour", "hours"}:
            return float(end) / 24

    single_match = re.search(
        r"\b(\d+(?:[.,]\d+)?)\s*(ngày|ngay|day|days|tuần|tuan|week|weeks|tháng|thang|month|months|năm|nam|year|years|giờ|gio|hour|hours)\b",
        ascii_text,
        re.I,
    )
    if not single_match:
        if re.search(r"\b(hôm nay|hom nay|today|same day|trong ngay|trong ngày|within the day)\b", ascii_text, re.I):
            return 1
        if re.search(r"\b(tuần này|tuan nay|this week)\b", ascii_text, re.I):
            return 7
        if re.search(r"\b(tuần sau|tuan sau|next week)\b", ascii_text, re.I):
            return 7
        if re.search(r"\b(tháng sau|thang sau|next month)\b", ascii_text, re.I):
            return 30
        if re.search(r"\b(năm sau|nam sau|next year)\b", ascii_text, re.I):
            return 365
        return None

    value = float(single_match.group(1).replace(",", "."))
    unit = single_match.group(2)
    if unit in {"ngay", "ngay", "day", "days"}:
        return value
    if unit in {"tuần", "tuan", "week", "weeks"}:
        return value * 7
    if unit in {"tháng", "thang", "month", "months"}:
        return value * 30
    if unit in {"năm", "nam", "year", "years"}:
        return value * 365
    if unit in {"gio", "hour", "hours"}:
        return value / 24
    return None


def priority_from_delivery_days(text: str) -> str | None:
    """Map delivery-time expressions to High, Medium, or Low."""
    days = _parse_delivery_days(text)
    if days is None:
        return None
    if days <= 3:
        return "High"
    if days <= 7:
        return "Medium"
    return "Low"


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

    def format_hours(value: float) -> str:
        if value <= 24:
            return "1"
        return str(max(1, math.ceil(value / 24)))

    def format_weeks(value: float) -> str:
        days = max(0, math.ceil(value))
        if days > 0 and days % 7 == 0:
            return f"{days // 7} tuần"
        return f"{days} ngày"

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

    year_pattern, year_multiplier = unit_patterns[0]
    month_pattern, month_multiplier = unit_patterns[1]
    week_pattern, week_multiplier = unit_patterns[2]
    day_pattern, day_multiplier = unit_patterns[3]
    hour_pattern, hour_multiplier = unit_patterns[4]

    normalized = year_pattern.sub(
        lambda match: f"{format_days(number_value(match.group(1)) * year_multiplier)} ngày",
        normalized,
    )
    normalized = month_pattern.sub(
        lambda match: f"{format_days(number_value(match.group(1)) * month_multiplier)} ngày",
        normalized,
    )
    normalized = week_pattern.sub(
        lambda match: format_weeks(number_value(match.group(1)) * week_multiplier),
        normalized,
    )
    normalized = day_pattern.sub(
        lambda match: format_weeks(number_value(match.group(1)) * day_multiplier),
        normalized,
    )
    normalized = hour_pattern.sub(
        lambda match: f"{format_hours(number_value(match.group(1)))} ngày",
        normalized,
    )

    replacements = [
        (r"\b(hôm nay|hom nay|today|same day|trong ngay|trong ngày|within the day)\b", "1 ngày"),
        (r"\b(tuần này|tuan nay|this week)\b", "1 tuần"),
        (r"\b(tháng sau|thang sau|next month)\b", "30 ngày"),
        (r"\b(tuần sau|tuan sau|next week)\b", "1 tuần"),
        (r"\b(năm sau|nam sau|next year)\b", "365 ngày"),
    ]
    for pattern, replacement in replacements:
        normalized = re.sub(pattern, replacement, normalized, flags=re.I)

    normalized = re.sub(r"\bngày\b", "ngày", normalized, flags=re.I)
    normalized = re.sub(
        r"\b(\d+) ngày\b",
        lambda match: (
            f"{int(match.group(1)) // 7} tuần"
            if int(match.group(1)) > 0 and int(match.group(1)) % 7 == 0
            else match.group(0)
        ),
        normalized,
    )
    return re.sub(r"\s+", " ", normalized).strip()
