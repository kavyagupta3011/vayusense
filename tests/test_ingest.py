import json
import sqlite3
from types import SimpleNamespace

import pytest

import ingest
from ingest import on_message, open_db, parse_message

TOPIC = "vayusense/bengaluru/north/48743"
GOOD = {"sensor_id": 48743, "area": "north", "ts": "2022-07-01T00:00:00+05:30",
        "pm25_a": 8.5, "pm25_b": 9.3, "humidity": 62.0, "temperature": 79.0, "mode": "real"}


def payload(**changes):
    # Change some fields of the good message. A field set to ... is left out
    message = {**GOOD, **changes}
    return json.dumps({k: v for k, v in message.items() if v is not ...})


# parse_message

def test_good_message_is_accepted():
    r = parse_message(TOPIC, payload())
    assert r["sensor_id"] == 48743
    assert r["area"] == "north"
    assert r["pm25_a"] == 8.5
    assert r["ts"] == "2022-07-01T00:00:00+05:30"


def test_bad_json_is_rejected():
    with pytest.raises(ValueError, match="not valid JSON"):
        parse_message(TOPIC, b"hello")


def test_json_that_is_not_an_object_is_rejected():
    with pytest.raises(ValueError, match="not a JSON object"):
        parse_message(TOPIC, "[1, 2, 3]")


def test_missing_fields_are_rejected():
    with pytest.raises(ValueError, match="missing fields: ts, pm25_a"):
        parse_message(TOPIC, payload(ts=..., pm25_a=...))


@pytest.mark.parametrize("changes", [{"sensor_id": 32289}, {"area": "west"}])
def test_topic_must_match_message(changes):
    # A sensor cannot post data as another sensor
    with pytest.raises(ValueError, match="topic does not match message"):
        parse_message(TOPIC, payload(**changes))


@pytest.mark.parametrize("ts, reason", [("yesterday", "bad timestamp"),
                                        ("2022-07-01T00:00:00", "timestamp has no timezone")])
def test_bad_timestamp_is_rejected(ts, reason):
    with pytest.raises(ValueError, match=reason):
        parse_message(TOPIC, payload(ts=ts))


@pytest.mark.parametrize("value", ["high", True])
def test_value_that_is_not_a_number_is_rejected(value):
    with pytest.raises(ValueError, match="pm25_a is not a number"):
        parse_message(TOPIC, payload(pm25_a=value))


def test_nan_is_stored_as_none():
    r = parse_message(TOPIC, '{"sensor_id": 48743, "area": "north", "ts": "2022-07-01T00:00:00+05:30", '
                             '"pm25_a": NaN, "pm25_b": 9.3, "humidity": null, "temperature": 79}')
    assert r["pm25_a"] is None
    assert r["humidity"] is None


def test_odd_values_are_kept_for_the_trust_gate():
    # The ingest only checks the format. Judging values is the trust gate's job
    assert parse_message(TOPIC, payload(pm25_a=-5))["pm25_a"] == -5
    assert parse_message(TOPIC, payload(pm25_a=3272))["pm25_a"] == 3272


# Saving to the database

@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "DB_PATH", str(tmp_path / "test.db"))
    db = open_db()
    yield db
    db.close()


def send(db, body, topic=TOPIC):
    on_message(None, db, SimpleNamespace(topic=topic, payload=body))


def count(db):
    return db.execute("SELECT COUNT(*) FROM readings").fetchone()[0]


def test_good_message_is_saved(db):
    send(db, payload())
    row = db.execute("SELECT sensor_id, area, ts, pm25_a, mode FROM readings").fetchone()
    assert row == (48743, "north", "2022-07-01T00:00:00+05:30", 8.5, "real")


def test_same_reading_twice_is_saved_once(db, capsys):
    send(db, payload())
    send(db, payload())
    assert count(db) == 1
    assert '"event": "duplicate"' in capsys.readouterr().out


def test_bad_message_is_logged_and_not_saved(db, capsys):
    send(db, b"hello")
    assert count(db) == 0
    assert '"event": "rejected"' in capsys.readouterr().out


def test_database_uses_wal(db):
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_open_db_twice_keeps_data(db):
    send(db, payload())
    again = sqlite3.connect(ingest.DB_PATH)
    assert again.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 1
    again.close()
