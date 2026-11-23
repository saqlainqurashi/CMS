from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.core.exceptions import Conflict, Unprocessable
from app.domain.rules import check_transition, next_time, render, validate_address, validate_template


@pytest.mark.parametrize(
    "text", ["{account.__class__}", "{customer_display_name[secret]}", "{account_masked!r}", "{account_masked:>100000000}", "{cnic}", "{"]
)
def test_unsafe_template_variables(text):
    with pytest.raises(Unprocessable):
        validate_template("", text, "", ["account_masked"])


@pytest.mark.parametrize(
    "subject,html",
    [("Subject\r\nBcc: victim@evil.com", ""), ("", "<script>alert(1)</script>"), ("", '<p onclick="x">X</p>'), ("", '<img src="https://evil">')],
)
def test_html_and_header_injection(subject, html):
    with pytest.raises(Unprocessable):
        validate_template(subject, "text", html, [])


def test_html_escaping_and_missing_variables():
    v = SimpleNamespace(
        subject="", body="{customer_display_name}", html_body="<p>{customer_display_name}</p>", allowed_variables=["customer_display_name"]
    )
    assert "&lt;img" in render(v, {"customer_display_name": "<img src=x>"})["html_body"]
    with pytest.raises(Unprocessable):
        render(v, {})
    with pytest.raises(Unprocessable):
        render(v, {"customer_display_name": "safe", "cnic": "forbidden"})


@pytest.mark.parametrize("channel,address", [("SMS", "+92-000-1234567"), ("EMAIL", "person@example.invalid"), ("EMAIL", "person@example.com")])
def test_synthetic_recipients_only_sandbox(channel, address):
    assert validate_address(channel, address)
    with pytest.raises(Unprocessable):
        validate_address(channel, address, external=True)


def test_state_machine():
    check_transition("ACCEPTED", "DELIVERED")
    with pytest.raises(Conflict):
        check_transition("QUEUED", "DELIVERED")
    with pytest.raises(Conflict):
        check_transition("DELIVERED", "SENT")


def test_holiday_weekend_calendar():
    s = SimpleNamespace(
        business_timezone="Asia/Karachi", contact_start_hour=9, contact_end_hour=18, contact_days=[0, 1, 2, 3, 4], holidays=["2026-11-09"]
    )
    saturday = datetime(2026, 11, 7, 6, tzinfo=UTC)
    assert next_time(s, saturday).isoformat() == "2026-11-10T09:00:00+05:00"
