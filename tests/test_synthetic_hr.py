from sandbox.synthetic_hr import Event, WeekSpec, from_csv, generate_week, to_csv


def test_week_has_2016_rows_and_is_deterministic():
    spec = WeekSpec(seed=1)
    rows = generate_week(spec)
    assert len(rows) == 7 * 288
    assert rows == generate_week(spec)
    assert rows[0]["timestamp"] == "2026-03-02T00:00"


def test_gap_event_produces_missing_values():
    rows = generate_week(WeekSpec(seed=1, events=(Event("gap", 1, 8, 60),)))
    tue_8am = [r for r in rows if r["timestamp"].startswith("2026-03-03T08")]
    assert all(r["bpm"] is None for r in tue_8am)


def test_csv_round_trip():
    rows = generate_week(WeekSpec(seed=2, events=(Event("gap", 0, 0, 30),)))
    assert from_csv(to_csv(rows)) == rows
