from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.services.registration.api import NewApplication, age_on
from app.services.registration.districts import DISTRICTS

VALID = {
    "name": "Demo Candidate",
    "guardian_name": "Demo Guardian",
    "date_of_birth": "2000-01-15",
    "gender": "female",
    "mobile": "9000000000",
    "email": "candidate@example.com",
    "address": "1 Demo Street",
    "pincode": "500001",
    "home_district": DISTRICTS[0],
    "qualification": "graduate",
    "needs_scribe": True,
    "district_preferences": list(DISTRICTS[:3]),
    "declaration": True,
}


def test_a_complete_application_is_accepted():
    assert NewApplication(**VALID).needs_scribe


@pytest.mark.parametrize(
    "change",
    [
        {"name": "   "},
        {"mobile": "12345"},
        {"email": "not-an-email"},
        {"pincode": "abc"},
        {"home_district": "Elsewhere"},
        {"district_preferences": [DISTRICTS[0], DISTRICTS[0], DISTRICTS[1]]},
        {"district_preferences": [DISTRICTS[0], DISTRICTS[1], "Elsewhere"]},
        {"declaration": False},
    ],
)
def test_an_incomplete_or_wrong_application_is_refused(change):
    with pytest.raises(ValidationError):
        NewApplication(**{**VALID, **change})


def test_age_counts_the_birthday_itself():
    assert age_on(date(2008, 12, 5), date(2026, 12, 4)) == 17
    assert age_on(date(2008, 12, 5), date(2026, 12, 5)) == 18


def test_web_app_and_backend_list_the_same_districts():
    web = Path(__file__).parents[2] / "frontend" / "src" / "districts.ts"
    if not web.exists():
        pytest.skip("frontend sources are not in the backend test image")
    listed = [line.strip(' ",') for line in web.read_text().splitlines() if line.startswith('  "')]
    assert listed == list(DISTRICTS)
