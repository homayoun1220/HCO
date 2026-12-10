"""Generation and verification for every challenge family."""

import base64
import io
import math

import pytest
from PIL import Image

from challenges import attention, biometric, perceptual, reasoning

GENERATORS = {
    "perceptual": perceptual,
    "reasoning": reasoning,
    "attention": attention,
    "biometric": biometric,
}

EXPECTED_DELTA_RESP = {"perceptual": 8.0, "reasoning": 12.0, "attention": 15.0, "biometric": 10.0}
PRIVATE_KEYS = {
    "perceptual": {"correct_index"},
    "reasoning": {"correct_answer"},
    "attention": {"stop_position"},
}


@pytest.mark.parametrize("family", list(GENERATORS))
def test_public_data_has_deadline_and_hides_answer(family):
    public, private = GENERATORS[family].generate_challenge()
    assert public["delta_resp"] == EXPECTED_DELTA_RESP[family]
    for key in PRIVATE_KEYS.get(family, set()):
        assert key in private
        assert key not in public


# --- perceptual -------------------------------------------------------------

def _decode(b64):
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    img.load()
    return img


def test_perceptual_images_are_valid_pngs():
    public, private = perceptual.generate_challenge()
    assert len(public["options"]) == 4
    assert 0 <= private["correct_index"] <= 3
    for b64 in [public["original_b64"], *public["options"]]:
        img = _decode(b64)
        assert img.format == "PNG"
        assert img.size == (perceptual.IMAGE_SIZE, perceptual.IMAGE_SIZE)


def test_perceptual_correct_index_is_uniform_enough():
    seen = {perceptual.generate_challenge()[1]["correct_index"] for _ in range(60)}
    assert seen == {0, 1, 2, 3}


def test_perceptual_verify():
    challenge = {"correct_index": 2}
    assert perceptual.verify_response(challenge, {"selected_index": 2})
    assert not perceptual.verify_response(challenge, {"selected_index": 1})
    assert not perceptual.verify_response(challenge, {"selected_index": "2"})
    assert not perceptual.verify_response(challenge, {})


# --- attention --------------------------------------------------------------

def test_attention_path_and_stop_are_consistent():
    for _ in range(200):
        public, private = attention.generate_challenge()
        waypoints = public["waypoints"]
        times = [w["t"] for w in waypoints]
        assert times == sorted(times)
        assert times[0] == 0.0
        assert 0 < public["stop_time"] <= times[-1] <= 10.0 + 1e-9
        for w in waypoints:
            assert attention.MARGIN <= w["x"] <= attention.CANVAS_W - attention.MARGIN
            assert attention.MARGIN <= w["y"] <= attention.CANVAS_H - attention.MARGIN
        stop = private["stop_position"]
        assert attention.MARGIN <= stop["x"] <= attention.CANVAS_W - attention.MARGIN
        assert attention.MARGIN <= stop["y"] <= attention.CANVAS_H - attention.MARGIN


def test_attention_stop_position_is_interpolated_on_path():
    public, private = attention.generate_challenge()
    t = public["stop_time"]
    wps = public["waypoints"]
    for a, b in zip(wps, wps[1:]):
        if a["t"] <= t <= b["t"]:
            frac = (t - a["t"]) / (b["t"] - a["t"]) if b["t"] != a["t"] else 0
            expected = (a["x"] + (b["x"] - a["x"]) * frac, a["y"] + (b["y"] - a["y"]) * frac)
            assert math.isclose(private["stop_position"]["x"], expected[0])
            assert math.isclose(private["stop_position"]["y"], expected[1])
            return
    pytest.fail("stop_time not inside any path segment")


@pytest.mark.parametrize(
    "offset, ok",
    [((0, 0), True), ((39.9, 0), True), ((28, 28), True), ((40.1, 0), False), ((30, 30), False)],
)
def test_attention_verify_radius(offset, ok):
    challenge = {"stop_position": {"x": 200.0, "y": 200.0}}
    click = {"x": 200.0 + offset[0], "y": 200.0 + offset[1]}
    assert attention.verify_response(challenge, {"click": click}) is ok


def test_attention_verify_missing_click_fails():
    assert not attention.verify_response({"stop_position": {"x": 200, "y": 200}}, {})


# --- biometric --------------------------------------------------------------

def test_biometric_phrase_comes_from_list():
    public, private = biometric.generate_challenge()
    assert public["phrase"] in biometric.PHRASES
    assert private == {}  # nothing secret: the phrase is shown


@pytest.mark.parametrize("length, ok", [(0, False), (499, False), (500, True), (5000, True)])
def test_biometric_verify_is_length_only(length, ok):
    # Documents current behaviour: only the presence of a recording is checked.
    assert biometric.verify_response({}, {"audio_b64": "A" * length}) is ok


def test_biometric_verify_missing_audio_fails():
    assert not biometric.verify_response({}, {})
