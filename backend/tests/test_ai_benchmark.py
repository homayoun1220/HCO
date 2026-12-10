"""AI benchmark harness: dry runs, safety gates, parsing; no network, no keys."""

import csv
import socket
import sys
import time
import types
from pathlib import Path

import pytest

ANALYSIS = Path(__file__).resolve().parents[2] / "analysis"
sys.path.insert(0, str(ANALYSIS))

import ai_benchmark  # noqa: E402
import ai_views  # noqa: E402

import challenges  # noqa: E402


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY",
              "HCO_AI_BENCHMARK_LIVE", "HCO_AI_MODELS"):
        monkeypatch.delenv(k, raising=False)


def _rows(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def test_benchmarkable_families():
    fams = ai_benchmark.benchmarkable()
    assert "reaction" not in fams and "biometric" not in fams
    assert {"stroop", "mot", "visual_search", "sequence_memory", "shape_count", "reasoning"} <= set(fams)


def test_dry_run_oracle_passes_everything(tmp_path):
    out = tmp_path / "dry.csv"
    ai_benchmark.main(["-n", "2", "--difficulties", "1,5", "--solvers", "oracle", "--output", str(out)])
    rows = _rows(out)
    assert list(rows[0]) == ai_benchmark.COLUMNS
    assert len(rows) == 2 * 2 * len(ai_benchmark.benchmarkable())
    assert all(r["dry_run"] == "1" and r["passed"] == "1" and r["error"] == "" for r in rows)


def test_dry_run_random_is_mostly_wrong(tmp_path):
    out = tmp_path / "rand.csv"
    ai_benchmark.main(["-n", "4", "--solvers", "random", "--families", "mot,sequence_memory,visual_search",
                       "--output", str(out)])
    rows = _rows(out)
    assert sum(r["passed"] == "1" for r in rows) <= len(rows) // 4


def test_seeds_are_reproducible(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    for p in (a, b):
        ai_benchmark.main(["-n", "2", "--solvers", "random", "--families", "stroop", "--output", str(p)])
    assert [r["seed"] for r in _rows(a)] == [r["seed"] for r in _rows(b)]
    assert [r["reply"] for r in _rows(a)] == [r["reply"] for r in _rows(b)]


def test_never_overwrites_and_never_touches_solver_results(tmp_path):
    out = tmp_path / "exists.csv"
    out.write_text("keep")
    with pytest.raises(SystemExit, match="overwrite"):
        ai_benchmark.main(["--output", str(out)])
    assert out.read_text() == "keep"
    with pytest.raises(SystemExit, match="collected data"):
        ai_benchmark.main(["--output", str(ANALYSIS / "solver_results.csv")])


def test_default_dry_run_filename_is_ignored_by_the_app(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_benchmark, "ROOT", tmp_path)
    (tmp_path / "analysis").mkdir()
    path = ai_benchmark.output_path(None, dry_run=True)
    assert "dryrun" in path.name and not path.name.startswith("ai_benchmark_results")
    assert ai_benchmark.output_path(None, dry_run=False).name.startswith("ai_benchmark_results_")


def test_live_requires_env_gate(tmp_path):
    with pytest.raises(SystemExit, match="HCO_AI_BENCHMARK_LIVE"):
        ai_benchmark.main(["--live", "--output", str(tmp_path / "x.csv")])
    assert not (tmp_path / "x.csv").exists()


def test_live_requires_models_and_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("HCO_AI_BENCHMARK_LIVE", "1")
    with pytest.raises(SystemExit, match="empty"):
        ai_benchmark.main(["--live", "--output", str(tmp_path / "x.csv")])
    monkeypatch.setenv("HCO_AI_MODELS", "openai:some-model")
    with pytest.raises(SystemExit, match="Missing API key"):
        ai_benchmark.main(["--live", "--output", str(tmp_path / "x.csv")])


def test_parse_models():
    assert ai_benchmark.parse_models("openai:a, anthropic:b,google:c") == [
        ("openai", "a"), ("anthropic", "b"), ("google", "c")]
    with pytest.raises(SystemExit):
        ai_benchmark.parse_models("mystery:x")
    with pytest.raises(SystemExit):
        ai_benchmark.parse_models("openai:")


def test_live_call_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("HCO_AI_BENCHMARK_LIVE", "1")

    class Fake:
        provider, model = "fake", "fake"

        def answer(self, family, stored, parts):
            raise AssertionError("must not be called")

    with pytest.raises(SystemExit, match="max-calls"):
        ai_benchmark.main(["--live", "-n", "50", "--max-calls", "10", "--output", str(tmp_path / "x.csv")],
                          solvers=[Fake()])


class Canned:
    """Mock model: replies via a function of the challenge."""

    provider = "mock"

    def __init__(self, model, fn):
        self.model, self.fn = model, fn

    def answer(self, family, stored, parts):
        assert parts and all(k in ("text", "image") for k, _ in parts)
        return self.fn(family, stored)


def test_mock_model_results_and_errors(tmp_path):
    def wrong(family, stored):
        return "I think it is option 99"

    def boom(family, stored):
        raise RuntimeError("rate limited")

    out = tmp_path / "mock.csv"
    ai_benchmark.main(["-n", "1", "--families", "stroop,odd_one_out", "--difficulties", "2", "--output", str(out)],
                      solvers=[Canned("wrong", wrong), Canned("boom", boom)])
    rows = _rows(out)
    assert all(r["passed"] == "0" for r in rows)
    assert all(r["error"] == "" for r in rows if r["model"] == "wrong")
    assert all(r["error"].startswith("RuntimeError: rate limited") for r in rows if r["model"] == "boom")


def test_slow_model_fails_the_deadline(tmp_path, monkeypatch):
    def slow_correct(family, stored):
        time.sleep(0.05)
        return ai_views.reference_text(family, stored, challenges.get(family).reference_answer(stored))

    monkeypatch.setattr(challenges.get("stroop"), "deadlines", (0.01,) * 5)
    out = tmp_path / "slow.csv"
    ai_benchmark.main(["-n", "1", "--families", "stroop", "--difficulties", "1", "--output", str(out)],
                      solvers=[Canned("slow", slow_correct)])
    (row,) = _rows(out)
    assert row["correct"] == "1" and row["passed"] == "0"


def test_timeout_is_recorded():
    class Hang:
        provider, model = "mock", "hang"

        def answer(self, *a):
            time.sleep(1)
            return "0"

    row = ai_benchmark.run_one(Hang(), "stroop", 1, 7, dry_run=False, timeout=0.05)
    assert row["error"] == "timeout" and row["passed"] == 0


@pytest.mark.parametrize("family", ai_views.VIEWS)
def test_views_are_built_from_the_public_payload_only(family):
    fam = challenges.get(family)
    ch = fam.generate(5, fam.max_difficulty)
    assert not set(ch.private) & set(ch.public)
    parts = ai_views.VIEWS[family](ch.public)  # raises KeyError if a view needed private data
    assert any(k == "text" for k, _ in parts)
    if family == "mot":  # targets only appear as green dots in the first image
        text = " ".join(v for k, v in parts if k == "text")
        assert ", ".join(str(i + 1) for i in ch.private["targets"]) not in text


def test_parsers():
    ch = challenges.get("odd_one_out").generate(1, 1).stored
    assert ai_views.parse("odd_one_out", "Option 3.", ch) == {"choice": 3}
    rot = challenges.get("mental_rotation").generate(1, 1).stored
    assert ai_views.parse("mental_rotation", "It is mirrored", rot) == {"choice": 1}
    vs = challenges.get("visual_search").generate(1, 1).stored
    assert ai_views.parse("visual_search", "(120, 45.5)", vs)["taps"][0] == {"t": 0, "x": 120.0, "y": 45.5}
    assert ai_views.parse("visual_search", "no idea", vs) == {"taps": []}
    mot = challenges.get("mot").generate(1, 1).stored
    taps = ai_views.parse("mot", "2, 5, 99, 7", mot)["taps"]
    assert len(taps) == 2 and taps[0]["x"] == mot["frames"][-1][1][0]  # 99 dropped, capped at select=3


def _fake_sdk(monkeypatch, name, attr, make):
    mod = types.ModuleType(name)
    setattr(mod, attr, make)
    monkeypatch.setitem(sys.modules, name, mod)


def test_openai_and_anthropic_request_format(monkeypatch):
    sent = {}

    class FakeOpenAI:
        def __init__(self, api_key):
            sent["openai_key"] = api_key
            self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

        def create(self, **kw):
            sent["openai"] = kw
            msg = types.SimpleNamespace(content="1")
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    class FakeAnthropic:
        def __init__(self, api_key):
            self.messages = types.SimpleNamespace(create=self.create)

        def create(self, **kw):
            sent["anthropic"] = kw
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="0")])

    _fake_sdk(monkeypatch, "openai", "OpenAI", FakeOpenAI)
    _fake_sdk(monkeypatch, "anthropic", "Anthropic", FakeAnthropic)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    ch = challenges.get("mental_rotation").generate(2, 1)
    parts = ai_views.VIEWS["mental_rotation"](ch.public)
    assert ai_benchmark.LiveSolver("openai", "m-o").answer("mental_rotation", ch.stored, parts) == "1"
    assert ai_benchmark.LiveSolver("anthropic", "m-a").answer("mental_rotation", ch.stored, parts) == "0"
    o = sent["openai"]["messages"][0]["content"]
    assert sent["openai"]["model"] == "m-o" and sum(p["type"] == "image_url" for p in o) == 2
    a = sent["anthropic"]["messages"][0]["content"]
    assert sent["anthropic"]["model"] == "m-a" and sum(p["type"] == "image" for p in a) == 2
