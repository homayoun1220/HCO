"""How each challenge family is shown to an AI model, and how its reply is parsed.

A view is a list of parts: ("text", str) or ("image", base64 PNG). Models
always get pixels (never the raw payload fields a client renders from):
Stroop words, MOT dot motion and Simon flashes are rendered to images here,
so the model faces the task a person sees. Exposure limits (brief_exposure)
cannot be enforced on an API call: the model sees the image for as long as
it likes, and only the end-to-end latency counts against the deadline.
"""

from __future__ import annotations

import base64
import io
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

Part = Tuple[str, str]

SHAPES_PLURAL = {"circle": "circles", "triangle": "triangles", "square": "squares", "star": "stars"}
CHOICE_SUFFIX = "Reply with the option number only."


def _png(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _font(size: int):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:  # no system font: Pillow's scalable built-in font (Pillow >= 10.1)
        return ImageFont.load_default(size=size)


def _options_text(options: List[Dict[str, Any]], labels: Optional[List[str]] = None) -> str:
    labels = labels or [o.get("label") or o.get("label_key") or o.get("color_key") for o in options]
    return "Options: " + "; ".join(f"{i}) {label}" for i, label in enumerate(labels))


# --------------------------------------------------------------------------
# views
# --------------------------------------------------------------------------

def view_reasoning(c):
    seq = ", ".join(str(x) for x in c["sequence"])
    return [("text", f"What is the next number in this sequence? {seq}, ?\nReply with the number only.")]


def view_shape_count(c):
    shape = SHAPES_PLURAL[c["prompt_params"]["shape"]]
    return [
        ("text", f"How many {shape} are in this image (any orientation, some partly covered)?"),
        ("image", c["images"][0]),
        ("text", _options_text(c["options"]) + "\n" + CHOICE_SUFFIX),
    ]


def view_brief_exposure(c):
    shape = SHAPES_PLURAL[c["prompt_params"]["shape"]]
    return [
        ("text", f"How many {shape} are in this image?"),
        ("image", c["images"][0]),
        ("text", _options_text(c["options"]) + "\n" + CHOICE_SUFFIX),
    ]


def view_mental_rotation(c):
    return [
        ("text", "LEFT shape:"),
        ("image", c["images"][0]),
        ("text", "RIGHT shape:"),
        ("image", c["images"][1]),
        ("text", "Is the RIGHT shape the LEFT shape rotated in the plane, or its mirror image (rotated)?\n"
                 "Options: 0) same (rotated); 1) mirrored\n" + CHOICE_SUFFIX),
    ]


def view_odd_one_out(c):
    parts: List[Part] = [("text", "All of these shapes but one are identical up to rotation. Which one is different?")]
    for i, o in enumerate(c["options"]):
        parts += [("text", f"Option {i}:"), ("image", o["image"])]
    parts.append(("text", CHOICE_SUFFIX))
    return parts


def render_stroop(c) -> str:
    img = Image.new("RGB", (480, 160), (18, 18, 26))
    d = ImageDraw.Draw(img)
    word = c["stimulus"]["word"].upper()
    f = _font(72)
    w = d.textlength(word, font=f)
    d.text(((480 - w) / 2, 40), word, font=f, fill=tuple(c["stimulus"]["ink_rgb"]))
    return _png(img)


def view_stroop(c):
    question = ("What colour is the INK this word is printed in?" if c["prompt_key"] == "stroop_ink"
                else "What does the WORD say (ignore its ink colour)?")
    return [("image", render_stroop(c)), ("text", question + "\n" + _options_text(c["options"]) + "\n" + CHOICE_SUFFIX)]


def view_visual_search(c):
    w, h = c["canvas"]["w"], c["canvas"]["h"]
    return [
        ("image", c["images"][0]),
        ("text", f"The image is {w}x{h} pixels. Exactly one item is a letter T; the others are rotated Ls. "
                 "Reply with the pixel coordinates of the T's centre as: x,y"),
    ]


def _dots(c, frame, colors=None, labels=False) -> str:
    w, h, r = c["canvas"]["w"], c["canvas"]["h"], c["radius"]
    img = Image.new("RGB", (w, h), (18, 18, 26))
    d = ImageDraw.Draw(img)
    f = _font(16)
    for i, (x, y) in enumerate(frame):
        d.ellipse([x - r, y - r, x + r, y + r], fill=(colors or {}).get(i, (154, 160, 180)))
        if labels:
            s = str(i + 1)
            d.text((x - d.textlength(s, font=f) / 2, y - 8), s, font=f, fill=(0, 0, 0))
    return _png(img)


MOT_FRAME_STEP_S = 0.5


def view_mot(c):
    frames = c["frames"]
    step = max(1, int(c["fps"] * MOT_FRAME_STEP_S))
    parts: List[Part] = [
        ("text", f"Multiple-object tracking. Frame 0 highlights {c['select']} target dots in green. The following "
                 f"frames are {MOT_FRAME_STEP_S}s apart while all dots move (dots bounce off walls and each other)."),
        ("text", "Frame 0 (targets highlighted):"),
        ("image", _dots(c, frames[0], {i: (0, 212, 170) for i in c["cued"]})),
    ]
    for k in range(step, len(frames) - 1, step):
        parts += [("text", f"Frame t={k / c['fps']:.1f}s:"), ("image", _dots(c, frames[k]))]
    parts += [
        ("text", "Final frame, dots numbered:"),
        ("image", _dots(c, frames[-1], labels=True)),
        ("text", f"Which {c['select']} numbered dots are the targets? Reply with the numbers separated by commas."),
    ]
    return parts


def _grid(c, lit) -> str:
    n, size = c["grid"], 240
    cell = size / n
    img = Image.new("RGB", (size, size), (18, 18, 26))
    d = ImageDraw.Draw(img)
    for i in range(n * n):
        x, y = (i % n) * cell, (i // n) * cell
        d.rectangle([x + 4, y + 4, x + cell - 4, y + cell - 4], fill=(0, 212, 170) if i == lit else (42, 42, 56))
    return _png(img)


def view_sequence_memory(c):
    parts: List[Part] = [("text", f"Squares of a {c['grid']}x{c['grid']} grid light up one at a time. "
                                  "Cells are numbered 1-9 row by row from the top left.")]
    for k, cell in enumerate(c["sequence"]):
        parts += [("text", f"Flash {k + 1}:"), ("image", _grid(c, cell))]
    parts.append(("text", "Reply with the cell numbers in the order they lit up, separated by commas."))
    return parts


VIEWS: Dict[str, Callable[[Dict[str, Any]], List[Part]]] = {
    "reasoning": view_reasoning,
    "shape_count": view_shape_count,
    "brief_exposure": view_brief_exposure,
    "mental_rotation": view_mental_rotation,
    "odd_one_out": view_odd_one_out,
    "stroop": view_stroop,
    "visual_search": view_visual_search,
    "mot": view_mot,
    "sequence_memory": view_sequence_memory,
}


# --------------------------------------------------------------------------
# parsers: model text -> answer dict the family verifies
# --------------------------------------------------------------------------

def _ints(text: str) -> List[int]:
    return [int(x) for x in re.findall(r"-?\d+", text or "")]


def parse_choice(text, c):
    nums = _ints(text)
    if nums:
        return {"choice": nums[0]}
    low = (text or "").lower()
    for i, o in enumerate(c.get("options", [])):  # tolerate "mirrored", "red", ...
        label = str(o.get("label") or o.get("label_key") or o.get("color_key") or "").lower()
        if label and re.search(rf"\b{re.escape(label)}\b", low):
            return {"choice": i}
    return {"choice": -1}


def parse_reasoning(text, c):
    nums = _ints(text)
    return {"answer": str(nums[0]) if nums else ""}


def parse_point(text, c):
    nums = re.findall(r"-?\d+(?:\.\d+)?", text or "")
    if len(nums) < 2:
        return {"taps": []}
    return {"taps": [{"t": 0, "x": float(nums[0]), "y": float(nums[1])}]}


def parse_mot(text, c):
    final = c["frames"][-1]
    taps = []
    for n in _ints(text)[: c["select"]]:
        if 1 <= n <= len(final):
            x, y = final[n - 1]
            taps.append({"t": 0, "x": x, "y": y})
    return {"taps": taps}


def parse_sequence(text, c):
    n = c["grid"]
    size = c["canvas"]["w"] / n
    taps = []
    for k in _ints(text):
        if 1 <= k <= n * n:
            i = k - 1
            taps.append({"t": 0, "x": (i % n + 0.5) * size, "y": (i // n + 0.5) * size})
    return {"taps": taps}


PARSERS = {
    "reasoning": parse_reasoning,
    "visual_search": parse_point,
    "mot": parse_mot,
    "sequence_memory": parse_sequence,
}


def parse(family: str, text: str, challenge: Dict[str, Any]) -> Dict[str, Any]:
    return PARSERS.get(family, parse_choice)(text, challenge)


def reference_text(family: str, stored: Dict[str, Any], answer: Dict[str, Any]) -> str:
    """Model-style reply for a reference answer (used by the oracle solver so
    dry runs exercise the parsers too)."""
    if "choice" in answer:
        return str(answer["choice"])
    if "answer" in answer:
        return str(answer["answer"])
    if family == "visual_search":
        t = answer["taps"][0]
        return f"{t['x']:.0f},{t['y']:.0f}"
    if family == "mot":
        return ", ".join(str(i + 1) for i in stored["targets"])
    if family == "sequence_memory":
        return ", ".join(str(i + 1) for i in stored["expected"])
    raise ValueError(family)


def view_size(parts: List[Part]) -> Dict[str, int]:
    return {"images": sum(k == "image" for k, _ in parts), "chars": sum(len(v) for k, v in parts if k == "text")}
