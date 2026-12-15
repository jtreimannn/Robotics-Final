# Design

## The problem

Tuning feedforward and PID on the real robot is slow and risky:

- **Robot time is scarce.** The drive team, mechanical fixes and every other subsystem all need the same robot.
- **Bad first guesses break things.** A kP that's 10x too high slams an elevator into its hard stop.
- **Gains go stale at competition.** Change a gear ratio or add weight in the pits, and the old
  gains may no longer work, with maybe 20 minutes before the next match.

Gains that are *close* before the robot ever moves turn on-robot tuning into small adjustments
instead of guesswork.

## Who it's for

The **Robot subteam programmers** who write and tune mechanism code: at the shop before a mechanism
is on the robot, and in the pits after a mechanical change. A secondary use is training newer
members on what each gain does, with no risk to hardware.

## Acceptance criteria

These are the criteria from the kickoff issue (#1), with their status at v1.0.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | A teammate can install and run it from the README without help | **Partly met** | I set it up from scratch on my Windows laptop following the steps; the confusing spots are now in the README's Troubleshooting table. A Robot subteam member hasn't tried it yet (TESTING.md). |
| 2 | Simulates an elevator, arm and flywheel with real FRC motor constants | Met | `motors.py` (WPILib's `DCMotor` values), `mechanisms.py`; `test_physics.py` checks them against analytic answers |
| 3 | Controller gains mean the same thing as in WPILib | Met | `controller.py` uses WPILib's feedforward formulas and PID semantics; `test_controller.py` |
| 4 | Dashboard shows response, voltage and current, plus settling time, overshoot and error | Met | `dashboard.py`, `charts.py`, `metrics.py`; `test_dashboard.py`, `test_metrics.py` |
| 5 | Can compare a change against a baseline | Met | "Pin as baseline" + metric deltas; `test_pinning_a_baseline_shows_deltas` |
| 6 | Simulates sensor dropout, low battery and noise, and handles dropout safely | Met | `sim.py` fault injection, dropout handling in `controller.py`; failure-scenario tests in `test_sim.py` |
| 7 | Exports gains as code we can paste into the robot project | **Mostly met** | WPILib and Phoenix 6 snippets (`export.py`, Export tab, `test_export.py`). Not yet compiled inside the team's actual robot project. |
| 8 | Works with no internet | Met | No network code; `test_runs_with_no_network` passes on Linux and Windows in CI |
| 9 | Automated tests for the core logic, run in CI | Met | 99 pytest tests; GitHub Actions runs them plus the preset check on Linux and Windows for every PR |

## Decisions and the alternatives considered

### 1. Dashboard framework: Streamlit

| Option | Good | Bad for this problem |
|---|---|---|
| **Streamlit (chosen)** | Pure Python, so it calls the simulator directly; one source of truth for the physics. Runs on `localhost`, so no internet needed. Has a headless test harness (`AppTest`). | Reruns the whole script on every change, which needs care with widget state (see the hidden-widget bug in TESTING.md). Less layout control than a custom web app. |
| Static HTML/JS page | No install at all, opens in any browser. | The physics would have to be rewritten in JavaScript, giving two copies of the math that can silently disagree, and the Python tests wouldn't cover the JS copy. |
| Jupyter notebook + widgets | The team already uses Jupyter in the instruction repo. | Hard to test, messy diffs in git, and asking someone in the pits to "run all cells" is fragile. |
| Publish to Elastic via NetworkTables + WPILib sim | It's the team's real competition dashboard. | Needs a robot project running in simulation; far heavier than needed to try gains. Elastic is built for live driving, not for comparing tuning runs. |

### 2. Physics integration: semi-implicit Euler with a step tied to the mechanism

Each control tick is split into small physics steps. The step size is `dt = min(1 ms, tau/10)` where
`tau = kA/kV` is the mechanism's electro-mechanical time constant.

- **Rejected: a fixed 1 ms step.** A light, high-ratio elevator has `tau` around 2 ms, and forward
  Euler goes unstable once `dt > 2*tau`. `test_runaway_is_detected_instead_of_crashing` shows a
  light flywheel blowing up with a fixed step.
- **Rejected: RK4.** More accurate per step, but about 4x the work and harder to explain. Friction
  sticking/slipping and hard stops are discontinuous, which removes most of RK4's advantage.
- **Rejected: WPILib's exact linear discretization (matrix exponential).** Exact for linear systems,
  but the arm (cos gravity), Coulomb friction, current limits and hard stops are all nonlinear.

Accuracy is checked against the analytic flywheel spin-up curve (within 1%) in `test_physics.py`.

### 3. Controller: match WPILib, then convert for Phoenix 6

The controller uses WPILib's formulas and units: derivative on error, `ElevatorFeedforward`,
`ArmFeedforward` (radians), `SimpleMotorFeedforward`, and gains in SI units. Gains tuned here mean
exactly what they mean in a `ProfiledPIDController`. The export tab also converts them to Phoenix 6
units (per mechanism rotation), because TalonFX onboard control is common and getting units wrong
is the most likely way to break a robot with "correct" gains. The 1 ms loop option models the
TalonFX running the loop onboard.

Alternative considered: our own controller design (for example derivative on measurement). That's a
slightly better design on paper, but then the tuned gains wouldn't transfer one-to-one to robot code.

### 4. What to do when the sensor drops out

| Option | Result |
|---|---|
| Cut output to 0 V | An elevator or arm falls. Unsafe. |
| Keep running PID on the last good reading | **Tried first and rejected.** The profile keeps moving, so the error against a frozen reading grows every tick. Feedback ramped to ~4.6 V, then slammed the 80 A current limit when the sensor came back. |
| **Hold the last correction briefly, then feedforward only (chosen)** | Feedforward alone still follows the profile and holds against gravity. Tracking error stayed under 1 cm through a 0.4 s dropout. Derivative memory is cleared on recovery so there's no kick. |

### 5. Presets as TOML

TOML (read with Python's built-in `tomllib`) instead of JSON, because people edit presets by hand
and TOML allows comments, so every number can carry its unit. YAML was rejected because its implicit
typing causes surprises (for example `no` becomes `false`). Writing uses the small `tomli-w` package,
so a preset exported from the dashboard loads back identically (tested).

### 6. Code structure and data structures

- **Frozen dataclasses** for motors, mechanisms, gains, scenarios and faults: they can't be changed
  halfway through a run, they compare by value (easy to test round trips), and they're cheap to copy
  with `dataclasses.replace`.
- **numpy arrays** for time series; **pandas** only at the edges (CSV export, data table).
- **Validation lives in the core classes** (`Mechanism.validate`, `Gains.validate`, ...). The CLI,
  preset loader and dashboard all reject the same bad input with the same message.
- **The UI is thin.** `dashboard.py` only draws widgets. Unit conversion is in `form.py` and charts
  are in `charts.py`, so both can be tested without Streamlit.
- **Python, not Java.** The tool doesn't run on the robot; Python with numpy is faster to iterate on
  and is already in the team curriculum. The output is Java code for the robot.

## Known limitations

- **Simplified physics.** No motor inductance, CAN latency or encoder resolution. Friction is
  Coulomb only (no viscous drag). The arm is a uniform rod with its center of mass at half length
  (the same assumption as WPILib's `SingleJointedArmSim`). A multi-stage elevator is treated as one
  mass.
- **Battery voltage is fixed per run.** A real battery sags as current rises; here you set the sag yourself.
- **Feedforward uses the profile at the current tick.** WPILib's newer `calculate(current, next)`
  accounts for the 20 ms step slightly better.
- **Not yet validated against MorTorq's robot.** Motor constants are WPILib's nominal values, and
  the presets are example mechanisms, not measured ones. Real kS/kG come out higher because of
  friction and cables that aren't modeled.
- **Current spikes at 20 ms are probably overstated.** Without inductance, each voltage step causes
  an instant current jump.

## What I'd do differently / next steps

1. **Validate against real data:** load a WPILib SysId or AdvantageScope log, fit kS/kV/kA/kG, and
   plot sim vs robot on the same chart. This is the most important next step.
2. Model battery internal resistance so voltage sags with current.
3. Add measurement latency, to show why a 1 ms onboard loop tolerates higher gains.
4. Gain sweep: run a grid of kP/kD and show which combinations settle.
