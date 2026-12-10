# Accessibility

Scope: the public self-test (`/test`, results, leaderboard) and the embeddable
widget (`/embed`). **Study pages are unchanged**: the keyboard hints, digit
shortcuts and settings appear only inside `A11yProvider`. Theme colours became
CSS variables whose defaults are the original colours, and the screen-reader
labels are invisible.

## What a person can do

| Need | How |
|---|---|
| Keyboard | Choice tasks: digit keys `1`–`9`, or Tab + Enter. Tap boards (visual search, track the dots): arrow keys move a crosshair (Shift = fine steps), Enter or Space taps. Sequence memory: each cell is a button. Reaction: Space or Enter. Focus moves into each new task. Focus rings are always visible. Keyboard taps use the same `taps` answer format as pointer taps, so they are scored the same way. |
| Screen reader | Boards are labelled with the task prompt and a hint. Image options read "Option n of N". The timer graphic is hidden and the result ("Correct"/"Miss") is announced through a polite live region. The "I use a screen reader" option schedules text tasks only (number sequences). The widget offers **"Use a text puzzle instead"** when the site allows `reasoning`. |
| Colour vision | "Colour-blind-safe colours" swaps the accent, go and danger colours for the Okabe-Ito blue/orange. Meaning never depends on colour alone: the stop cue is a square with a ×, cued dots get a white ring, and feedback is written text. Stroop is left out of the schedule. |
| Motion | "Reduce motion" follows `prefers-reduced-motion` unless changed. It turns off CSS transitions and animations and framer-motion animation, and leaves out track the dots. The widget follows the device setting and never stores anything. |

Preferences are stored in `localStorage` (`hco_a11y`) on the public pages only.
The options are sent with `POST /api/session/start` as
`accessibility: {reduced_motion, color_safe, screen_reader}`. The server leaves
out the families that do not meet them and returns `excluded_families`.

## Families that cannot be made accessible

Each family declares `accessibility` metadata (`challenges/base.py`), served
by `/api/families` and `/v1/families`:

| Family | Keyboard | Screen reader | Colour-independent | Motion-free | Notes |
|---|---|---|---|---|---|
| reasoning (number sequences) | ✓ | ✓ | ✓ | ✓ | The only fully accessible family. |
| odd_one_out, shape_count, mental_rotation, brief_exposure, visual_search | ✓ | ✗ | ✓ | ✓ | Visual by design. |
| sequence_memory | ✓ | ✗ | ✓ | ✓ | Flashes in brightness, not colour. |
| reaction | ✓ | ✗ | ✓* | ✓ | *Shape cue in the colour-safe palette. |
| **stroop** | ✓ | ✗ | **✗** | ✓ | **Cannot be made accessible to colour-blind people:** naming the ink colour is the task. |
| **mot** (track the dots) | ✓ | ✗ | ✓ | **✗** | **Cannot be made accessible with reduced motion or without sight:** tracking motion is the task. |
| attention (study) | ✗ | ✗ | ✓ | ✗ | Study only; unchanged. |
| perceptual (study) | ✓ | ✗ | ✓ | ✓ | Study only; unchanged. |
| biometric (study) | ✓ | ✓ | ✓ | ✓ | Needs a microphone and speech. |

## Security trade-off

A text-only schedule (screen-reader option, widget text puzzle) rests on the
family that is **easiest for language models** (see the solver baseline). An
attacker can pick the accessible path. Operators who need strong bot
resistance can restrict a widget's families. There is no accessible
alternative with the same strength: that is an open question, not a solved one.

## Tests

- `backend/tests/test_accessibility.py`: metadata on every family; exclusions; screen-reader schedules; the session option.
- `frontend/src/a11yPrefs.test.js` and `components/tasks/keyboardCursor.test.js`.
- A manual Playwright run (keyboard only, `reduced_motion=reduce`, colour-safe) completed 12 tasks across all non-excluded families with keyboard input alone; every submit was accepted.
