from cron_time import convert_time, duration_seconds, handle, next_runs


def test_next_runs_basic():
    r = next_runs("*/15 9-10 * * mon-fri", "UTC", 3, "2026-11-20T08:50:00+00:00")  # a Friday
    assert r == ["2026-11-20T09:00:00+00:00", "2026-11-20T09:15:00+00:00", "2026-11-20T09:30:00+00:00"]
    assert next_runs("0 0 1 1 *", "UTC", 1, "2026-11-20T00:00:00+00:00") == ["2027-01-01T00:00:00+00:00"]
    assert next_runs("@daily", "UTC", 1, "2026-11-20T10:00:00+00:00") == ["2026-11-21T00:00:00+00:00"]


def test_dst_and_zones():
    # US spring forward 2027-03-14: 02:30 local does not exist in New York
    r = next_runs("30 2 * * *", "America/New_York", 2, "2027-03-13T12:00:00-05:00")
    assert r[0].startswith("2027-03-13T02:30") is False and r[0].startswith("2027-03-15T02:30")
    assert convert_time("2026-11-20T12:00:00Z", "Asia/Tokyo") == "2026-11-20T21:00:00+09:00"


def test_dom_or_dow_rule_and_errors():
    r = next_runs("0 12 1 * mon", "UTC", 2, "2026-11-25T00:00:00+00:00")  # 1st of month OR Monday
    assert r == ["2026-11-30T12:00:00+00:00", "2026-12-01T12:00:00+00:00"]
    assert duration_seconds("PT1H30M") == 5400 and duration_seconds("P1DT1S") == 86401
    for bad in ({"cron": "61 * * * *"}, {"cron": "* * *"}, {"cron": "* * * * *", "tz": "Mars/Base"},
                {"op": "duration", "duration": "P1Y"}):
        assert handle(bad)["ok"] is False, bad
