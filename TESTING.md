# Testing

## How to verify it works

```bash
uv sync                      # installs the exact versions in uv.lock
uv run pytest                # all automated tests (takes a few seconds)
uv run sva-sim --all --check # every built-in preset must settle; exit code 1 if not
```

GitHub Actions runs the same commands on every push to `main` and every pull request, on both
Linux and Windows (`.github/workflows/ci.yml`), using `uv sync --locked` so CI installs exactly the
pinned versions.

## Why the results are reproducible

- **Pinned dependencies:** `uv.lock` records the exact version and hash of every package.
- **Seeded noise:** sensor noise comes from `numpy.random.default_rng(seed)`, so the same seed
  gives the same run every time (`test_noisy_runs_are_repeatable_with_the_same_seed`).
- **No hidden state:** the simulator has no clocks, network calls or global variables. The same
  inputs always give the same outputs.

## What the tests prove

| File | What it checks |
|---|---|
| `test_physics.py` | Motor constants match WPILib's formulas; flywheel spin-up matches the analytic exponential within 1%; an unpowered elevator falls at g; the ideal kG holds it still; stiction holds; hard stops are never crossed; current limit works; bad mechanism values are reported |
| `test_controller.py` | Feedforward formulas for elevator/arm/flywheel; P output; no derivative kick on the first call; integrator clamp; output saturates at battery voltage; dropout holds the last correction and then goes to feedforward-only; no derivative kick when the sensor comes back; negative/NaN/infinite gains rejected |
| `test_profile.py` | Profile never exceeds max velocity/acceleration and ends exactly at the goal (up and down); short moves become triangles; position is continuous; bad limits raise |
| `test_sim.py` | Every built-in preset settles; ideal feedforward alone tracks the profile (physics and FF math agree); feedforward beats PID-only by more than 10x; seeded noise is repeatable; **sensor dropout causes no current spike**; a tired battery saturates an aggressive profile; a 1 ms loop tames a high-kP flywheel that oscillates at 20 ms; out-of-range goals are clamped with a warning; bad inputs raise clear errors; runaway is detected |
| `test_metrics.py` | Settling time, rise time, overshoot, peak current and saturation on hand-built responses with known answers |
| `test_config.py` | Presets round-trip through TOML unchanged; typos get "did you mean" hints; wrong types, broken TOML, missing sections, unknown motors and impossible values all give readable errors |
| `test_form.py` | The dashboard's degree/RPM/cm conversions don't change the physics; every form problem is reported at once |
| `test_export.py` | WPILib code contains the tuned gains; Phoenix 6 gains are converted to mechanism rotations and volts are left alone |
| `test_cli.py` | `--check` exit codes, bad preset exits with code 2 and a hint, CSV export |
| `test_dashboard.py` | Drives the real Streamlit app headlessly: loads, switches presets, fills feedforward, shows an error (not a crash) for bad input, warns about safe mode, shows baseline deltas, and **runs with every outside network connection blocked** |

## Competition failure scenarios

Each one can be reproduced in the dashboard under **Competition problems**, and each has an automated test.

| Scenario | How to reproduce | What happens | Test |
|---|---|---|---|
| No wifi at the venue | Turn off wifi, run the dashboard | Works normally: no network calls, and Streamlit usage stats are turned off in `.streamlit/config.toml` | `test_runs_with_no_network` |
| Encoder dropout (loose CAN wire) | Sensor dropout on, start 0.5 s, lasts 0.4 s | Holds the last correction for 0.1 s, then runs feedforward only; tracking error stays under 1 cm; warning shown; shaded on the chart | `test_sensor_dropout_does_not_cause_a_current_spike` |
| Tired battery | Battery voltage 9 V, fast profile | Output saturates (shown on the Saturated tile); tracking error grows | `test_tired_battery_saturates_an_aggressive_profile` |
| Noisy sensor | Sensor noise 0.3 cm | Measured line appears on the chart; the same seed gives the same run | `test_noisy_runs_are_repeatable_with_the_same_seed` |
| Typo or bad number in a preset | Load a file with `kp = 40` | Error: "unknown key 'kp' (did you mean 'kP'?)" | `test_typo_in_a_key_suggests_the_right_one` |
| Impossible input in the dashboard | Set kP to -1 or max height below min height | Red message explaining what to fix; the app keeps running | `test_bad_input_shows_a_message_instead_of_crashing` |
| Goal past a hard stop | Elevator goal 3 m | Clamped to 1.4 m, with a warning | `test_out_of_range_goal_is_clamped_with_a_warning` |

## Bugs found and fixed

These were found while building the dashboard with an AI assistant on 2026-12-13
(see AI_LOG.md). Each now has a regression test so it can't come back.

### 1. Sensor dropout made the controller push harder, then slam the current limit

- **Found:** running the elevator preset with a 0.4 s encoder dropout. Peak current jumped from
  32 A to the 80 A limit, and tracking error went from 0.6 cm to 2.75 cm.
- **Understood:** printing the controller output tick by tick showed that during the dropout, PID
  kept comparing the *moving* profile to the *frozen* last reading. The error grew by 2 cm every tick,
  so feedback climbed from 0.06 V to 4.6 V and pushed the elevator ahead of the profile. When the
  reading came back, the D term compared it to the stale error from before the gap and kicked
  -3.2 V (-4.3 V total feedback), which hit -80 A.
- **Fixed:** during a dropout the controller now repeats its last *correction* instead of re-running
  PID on a stale reading, and clears its derivative memory so there's no kick on recovery
  (`controller.py`, `SVAPIDController`). Peak current is back to 32 A and tracking error to 0.6 cm.
- **Tests:** `test_sensor_dropout_does_not_cause_a_current_spike`, `test_no_derivative_kick_when_sensor_returns`.

### 2. Flywheel dashboard crashed on the second click

- **Found:** headless dashboard test: switch to the flywheel preset, then click any button →
  `KeyError: st.session_state has no key "gain.kG"`.
- **Understood:** kG isn't shown for flywheels, and Streamlit deletes the stored value of any widget
  that isn't drawn during a run.
- **Fixed:** re-save every form value at the top of each run (the workaround Streamlit's docs recommend).
- **Test:** `test_flywheel_survives_a_second_interaction`.

### 3. The "did you mean" hint missed capitalization typos

- **Found:** `test_typo_in_a_key_suggests_the_right_one` failed: `kp` got no hint.
- **Understood:** `difflib` compares case-sensitively, and `kp`/`kP` only score 0.5 (cutoff 0.6).
- **Fixed:** check for a case-insensitive match first (`config.py`).

### 4. The "no network" test failed on Windows

- **Found:** running `uv run pytest` on my Windows laptop (2026-12-13): 98 passed, 1 failed:
  `FAILED tests/test_dashboard.py::test_runs_with_no_network - OSError: network disabled for this test`.
  It had passed on Linux, which is where it was written.
- **Understood:** the test blocked *every* network connection. Windows has no built-in
  `socketpair`, so Python's event loop (which Streamlit uses) fakes one by connecting to
  `127.0.0.1`, the laptop itself. The test blocked that too, so the app couldn't even start. The
  dashboard was fine; the test was too strict. Diagnosed with Claude by reproducing Windows'
  behavior on Linux.
- **Fixed:** the test now blocks only connections that leave the computer, and first checks that
  reaching `example.com` really is blocked, so it can't pass by accident (`tests/test_dashboard.py`).
  CI now runs on Windows as well as Linux, so a Windows-only failure shows up on the PR.
- **Test:** `test_runs_with_no_network`, on both CI machines.

## Manual tests

Automated tests can't tell us whether a person can actually set it up and use it.

### Setup test on my Windows laptop (2026-12-13)

I followed the setup steps on my Windows laptop, which did not have Git yet: install uv, unzip,
`uv sync`, `uv run pytest`, `uv run sva-sim --all --check`, open the dashboard, then install Git and
push to GitHub.

| Step | Result | What I changed because of it |
|---|---|---|
| `uv run pytest` | 98 passed, **1 failed** (`test_runs_with_no_network`) | Bug 4 above: fixed the test, and CI now runs on Windows too |
| Opening PowerShell in the right folder | Took several tries; `dir` first showed my whole Downloads folder; the zip had extracted to a folder inside a folder | README now says to `cd` into the folder that contains `pyproject.toml` and warns about nested folders |
| First `streamlit run` | Streamlit asked for an email; I typed the word "enter", then a whole command, into that prompt | README Troubleshooting: just press Enter |
| PowerShell looked frozen | The title said "Select": a click had paused it | README Troubleshooting: press Esc |
| `git --version` | Git wasn't installed | README setup now installs Git with `winget` |
| After fixes | 99 passed, three `[PASS]` lines, dashboard opened in the browser | |

### Teammate test (not yet run)

**Status at v1.0: not run yet.** Protocol for the first Robot subteam member who tries it: give them
the README only, say nothing, and time them.

1. Install and launch the dashboard from the README.
2. Load the arm preset, change the mass to 5 kg, fill feedforward from physics, and get it to settle within 1°.
3. Turn on a 0.3 s sensor dropout and say whether it still settles.
4. Copy the WPILib code out of the Export tab.

Record: date, tester, finished or not, time taken, where they got stuck, and what was changed.
