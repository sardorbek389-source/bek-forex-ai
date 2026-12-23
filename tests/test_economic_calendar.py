import asyncio
from datetime import datetime

import pytest

from app.economic_calendar import CalendarDataError, FMPEconomicCalendar


def test_calendar_fails_closed_without_api_key():
    calendar = FMPEconomicCalendar("")
    with pytest.raises(CalendarDataError, match="FMP_API_KEY"):
        asyncio.run(calendar.blackout())


def test_calendar_requires_timezone_aware_clock():
    calendar = FMPEconomicCalendar("test-key")
    with pytest.raises(ValueError, match="timezone-aware"):
        asyncio.run(calendar.blackout(now=datetime(2026, 12, 23)))
