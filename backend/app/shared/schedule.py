"""When each shift sits. The dates are made up: the brief gives three shifts over two days."""

from datetime import date, datetime, time, timedelta

FIRST_DAY = date(2027, 1, 16)
# shift: (days after the first day, start)
SHIFTS = {1: (0, time(10, 0)), 2: (0, time(14, 30)), 3: (1, time(10, 0))}
REPORT_BEFORE = timedelta(minutes=60)


def sitting(shift: int) -> dict[str, str]:
    days, start = SHIFTS[shift]
    begins = datetime.combine(FIRST_DAY + timedelta(days=days), start)
    return {
        "exam_date": f"{begins.day} {begins:%B %Y}",
        "reporting_time": f"{begins - REPORT_BEFORE:%H:%M}",
        "start_time": f"{begins:%H:%M}",
    }
