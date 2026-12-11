"""Participant API: sessions, issuing, submitting, deadlines and completion."""

import pytest

import main
from tests.conftest import correct_response, private_challenge, wrong_response

FAMILIES = ["perceptual", "reasoning", "attention", "biometric"]


def start(client, **body):
    r = client.post("/api/session/start", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def issue(client, session_id, family, trial_index=0):
    return client.post(
        "/api/challenge/issue",
        json={"session_id": session_id, "family": family, "trial_index": trial_index},
    )


def submit(client, session_id, challenge_id, response):
    return client.post(
        "/api/challenge/submit",
        json={"session_id": session_id, "challenge_id": challenge_id, "response": response},
    )


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_start_standard_session_shuffles_all_families(client):
    data = start(client, prolific_pid="P1", study_id="S1")
    assert sorted(data["block_order"]) == sorted(FAMILIES)
    assert len(data["participant_id"]) == 32


def test_standard_session_stores_all_prolific_ids(client, admin_headers):
    data = start(client, prolific_pid="PID123", study_id="STUDY456", prolific_session_id="SESS789")
    sessions = client.get("/api/admin/sessions", headers=admin_headers).json()["sessions"]
    row = next(s for s in sessions if s["session_id"] == data["session_id"])
    assert (row["prolific_pid"], row["study_id"], row["prolific_session_id"]) == ("PID123", "STUDY456", "SESS789")


def test_prolific_session_id_is_optional_and_bounded(client):
    assert client.post("/api/session/start", json={"prolific_pid": "P"}).status_code == 200
    r = client.post("/api/session/start", json={"prolific_session_id": "x" * 129})
    assert r.status_code == 422


@pytest.mark.parametrize("family", ["perceptual", "reasoning"])
def test_start_speed_trial(client, family):
    data = start(client, mode="speed_trial", family=family)
    assert data["block_order"] == [family]


@pytest.mark.parametrize(
    "body", [{"mode": "bogus"}, {"mode": "speed_trial", "family": "attention"}, {"mode": "speed_trial"}]
)
def test_start_rejects_bad_mode_or_family(client, body):
    assert client.post("/api/session/start", json=body).status_code == 400


def test_issue_unknown_session_and_family(client):
    assert issue(client, "nope", "reasoning").status_code == 404
    sid = start(client)["session_id"]
    assert issue(client, sid, "telepathy").status_code == 400


@pytest.mark.parametrize("family", FAMILIES)
def test_issue_hides_private_data_and_correct_answer_passes(client, db_path, family):
    sid = start(client)["session_id"]
    r = issue(client, sid, family)
    assert r.status_code == 200
    body = r.json()
    assert body["delta_resp"] == body["challenge_data"]["delta_resp"]
    assert not {"correct_index", "correct_answer", "stop_position"} & set(body["challenge_data"])

    data = private_challenge(db_path, body["challenge_id"])
    result = submit(client, sid, body["challenge_id"], correct_response(family, data)).json()
    assert result.pop("verdict")["payload"]["passed"] is True
    assert result.pop("accepted") is True and result.pop("reason") == "ok"
    assert result == {
        "correct": True,
        "passed": True,
        "latency": result["latency"],
        "latency_fail": False,
        "correctness_fail": False,
    }
    assert 0 <= result["latency"] < body["delta_resp"]


@pytest.mark.parametrize("family", FAMILIES)
def test_wrong_answer_in_time_is_correctness_fail(client, db_path, family):
    sid = start(client)["session_id"]
    cid = issue(client, sid, family).json()["challenge_id"]
    data = private_challenge(db_path, cid)
    result = submit(client, sid, cid, wrong_response(family, data)).json()
    assert result["correct"] is False
    assert result["passed"] is False
    assert result["correctness_fail"] is True
    assert result["latency_fail"] is False


class _Clock:
    def __init__(self, start):
        self.now = start

    def time(self):
        return self.now


@pytest.mark.parametrize("family", FAMILIES)
def test_deadline_expiry(client, db_path, monkeypatch, family):
    clock = _Clock(1_000_000.0)
    monkeypatch.setattr(main.time, "time", clock.time)
    sid = start(client)["session_id"]
    body = issue(client, sid, family).json()
    cid, delta = body["challenge_id"], body["delta_resp"]
    data = private_challenge(db_path, cid)

    clock.now += delta + 0.01  # just past the deadline
    result = submit(client, sid, cid, correct_response(family, data)).json()
    assert result["correct"] is True
    assert result["passed"] is False
    assert result["latency_fail"] is True
    assert result["correctness_fail"] is False  # a late answer is not also "wrong"
    assert result["latency"] == pytest.approx(delta + 0.01)


def test_submit_exactly_at_deadline_passes(client, db_path, monkeypatch):
    clock = _Clock(2_000_000.0)
    monkeypatch.setattr(main.time, "time", clock.time)
    sid = start(client)["session_id"]
    body = issue(client, sid, "reasoning").json()
    data = private_challenge(db_path, body["challenge_id"])
    clock.now += body["delta_resp"]
    result = submit(client, sid, body["challenge_id"], correct_response("reasoning", data)).json()
    assert result["passed"] is True


def test_late_wrong_answer_is_latency_fail_only(client, db_path, monkeypatch):
    clock = _Clock(3_000_000.0)
    monkeypatch.setattr(main.time, "time", clock.time)
    sid = start(client)["session_id"]
    body = issue(client, sid, "reasoning").json()
    data = private_challenge(db_path, body["challenge_id"])
    clock.now += 60
    result = submit(client, sid, body["challenge_id"], wrong_response("reasoning", data)).json()
    assert (result["latency_fail"], result["correctness_fail"], result["passed"]) == (True, False, False)


def test_submit_errors(client, db_path):
    sid = start(client)["session_id"]
    other = start(client)["session_id"]
    cid = issue(client, sid, "reasoning").json()["challenge_id"]
    data = private_challenge(db_path, cid)

    assert submit(client, sid, "missing", {}).status_code == 404
    assert submit(client, other, cid, {}).status_code == 403
    assert submit(client, sid, cid, correct_response("reasoning", data)).status_code == 200
    assert submit(client, sid, cid, correct_response("reasoning", data)).status_code == 409


def _run_full_session(client, db_path, sid, order, pass_every=1):
    passed = 0
    n = 0
    for family in order:
        for t in range(main.TRIALS_PER_FAMILY):
            cid = issue(client, sid, family, t).json()["challenge_id"]
            data = private_challenge(db_path, cid)
            ok = n % pass_every == 0
            response = correct_response(family, data) if ok else wrong_response(family, data)
            submit(client, sid, cid, response)
            passed += ok
            n += 1
    return passed


def test_full_session_completion_and_lockout(client, db_path):
    session = start(client, prolific_pid="P", study_id="S")
    sid = session["session_id"]
    passed = _run_full_session(client, db_path, sid, session["block_order"], pass_every=2)

    # 20 submitted trials: no further challenges, even before /complete
    assert issue(client, sid, "reasoning", 99).status_code == 409

    r = client.post("/api/session/complete", json={"session_id": sid})
    assert r.status_code == 200
    assert r.json()["completion_code"] == main.COMPLETION_CODE
    assert r.json()["score"] == {"total": 20, "passed": passed}

    assert issue(client, sid, "reasoning", 0).status_code == 409
    assert client.post("/api/session/complete", json={"session_id": "nope"}).status_code == 404


def test_speed_trial_is_not_capped_at_20(client, db_path):
    sid = start(client, mode="speed_trial", family="reasoning")["session_id"]
    for i in range(main.TOTAL_TRIALS + 2):
        cid = issue(client, sid, "reasoning", i).json()["challenge_id"]
        data = private_challenge(db_path, cid)
        submit(client, sid, cid, correct_response("reasoning", data))
    assert issue(client, sid, "reasoning", 99).status_code == 200
