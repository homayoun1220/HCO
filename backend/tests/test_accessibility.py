"""Accessibility metadata of challenge families and self-test schedules that
leave out families a person cannot do."""

import random

import pytest

import challenges
import selftest

KEYS = {"keyboard", "screen_reader", "color_independent", "motion_free", "note"}


@pytest.mark.parametrize("name", challenges.names())
def test_every_family_declares_accessibility(name):
    acc = challenges.get(name).metadata()["accessibility"]
    assert set(acc) == KEYS
    assert all(isinstance(acc[k], bool) for k in KEYS - {"note"})
    assert acc["note"]


def test_families_that_cannot_be_made_accessible_are_marked():
    acc = {n: challenges.get(n).accessibility for n in challenges.names()}
    assert acc["stroop"]["color_independent"] is False
    assert acc["mot"]["motion_free"] is False
    assert acc["attention"]["motion_free"] is False and acc["attention"]["keyboard"] is False
    assert [n for n in challenges.for_mode("self_test") if acc[n]["screen_reader"]] == ["reasoning"]
    # Every self-test family can be done from the keyboard.
    assert all(acc[n]["keyboard"] for n in challenges.for_mode("self_test"))


def test_metadata_is_served(client):
    fams = {f["name"]: f for f in client.get("/api/families").json()["families"]}
    assert fams["stroop"]["accessibility"]["color_independent"] is False


@pytest.mark.parametrize("options,excluded", [
    (None, []),
    ({"reduced_motion": True}, ["mot"]),
    ({"color_safe": True}, ["stroop"]),
    ({"reduced_motion": True, "color_safe": True}, ["mot", "stroop"]),
    ({"keyboard": True}, []),
])
def test_excluded_families(options, excluded):
    assert selftest.excluded_families(options) == excluded


def test_screen_reader_schedule_is_text_only():
    excluded = selftest.excluded_families({"screen_reader": True})
    assert "reasoning" not in excluded
    schedule = selftest.make_schedule(random.Random(1), exclude=excluded)
    assert set(schedule) == {"reasoning"} and len(schedule) == selftest.SCHEDULE_LENGTH


@pytest.mark.parametrize("seed", range(20))
def test_schedules_respect_exclusions(seed):
    excluded = ["mot", "stroop"]
    schedule = selftest.make_schedule(random.Random(seed), exclude=excluded)
    assert not set(schedule) & set(excluded)
    assert len(set(schedule)) == selftest.FAMILIES_PER_SESSION
    assert all(a != b for a, b in zip(schedule, schedule[1:]))


def test_session_start_applies_options(client):
    r = client.post("/api/session/start", json={"mode": "self_test", "accessibility": {"reduced_motion": True, "color_safe": True}})
    body = r.json()
    assert body["excluded_families"] == ["mot", "stroop"]
    assert not {"mot", "stroop"} & set(body["block_order"])
    plain = client.post("/api/session/start", json={"mode": "self_test"}).json()
    assert plain["excluded_families"] == []


def test_v1_families_carry_accessibility(client, admin_headers):
    key = client.post("/api/admin/api-clients", json={"name": "a"}, headers=admin_headers).json()["api_key"]
    fams = client.get("/v1/families", headers={"X-API-Key": key}).json()["families"]
    assert all("accessibility" in f for f in fams)
