# FRC SVA-PID Physics Simulator

A physics simulator and tuning dashboard for **feedforward (kS, kV, kA, kG) + PID** control of
FRC mechanisms (elevators, arms and shooter flywheels). It lets MorTorq (Team 1515)
tune gains on a laptop before getting robot time, then check that those gains still behave when
things go wrong at competition.

![Dashboard comparing a lower kP against a pinned baseline during a simulated encoder dropout](docs/dashboard.png)

## What it does

- Simulates an **elevator, single-jointed arm or flywheel** driven by real FRC motors (Kraken X60,
  Falcon 500, NEO, NEO Vortex, ...) using the same motor constants as WPILib.
- Runs a **WPILib-style controller**: trapezoid motion profile, feedforward and PID, on either a
  20 ms roboRIO loop or a 1 ms TalonFX onboard loop.
- **Fills in feedforward from physics** (mass, gearing, motor), so you start tuning from a good guess.
- Shows **settling time, overshoot, final error, peak current, saturation and tracking error**, and
  compares any run against a **pinned baseline**.
- Injects **competition problems**: tired battery, noisy sensor, encoder dropout.
- **Exports** the tuned gains as a preset file and as copy-paste Java for WPILib and Phoenix 6.
- **Works with no internet.** Everything runs on the laptop.

## Who uses it, and when

| Who | When | What for |
|---|---|---|
| Robot subteam programmers | Build season, before the mechanism is on a robot | Get gains that are close before the first power-on, so the mechanism doesn't slam into a hard stop |
| Robot subteam programmers | In the pits, after a mechanical change (new gear ratio, added weight) | Re-derive feedforward in a minute and sanity-check gains before redeploying |
| Anyone learning controls | Practice / training | See what kP, kD, kV and kA each actually do, safely |

## Setup

You need **git** and **[uv](https://docs.astral.sh/uv/)** (uv installs the right Python for you).
Type each command into a terminal (**PowerShell** on Windows, **Terminal** on Mac) and press Enter.

1. Install git and uv (one time). Close and reopen the terminal afterwards.
   - Windows (PowerShell): `winget install --id Git.Git -e --source winget`, then
     `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh` (git comes with macOS developer tools)
2. Get the code and install the pinned dependencies:
   ```bash
   git clone https://github.com/jtreimannn/Robotics-Final.git
   cd Robotics-Final
   uv sync
   ```
   > Do `uv sync` **before** the event while you have internet. After that, nothing needs a connection.
3. Check that everything works:
   ```bash
   uv run pytest                  # should end with "99 passed"
   uv run sva-sim --all --check   # should print three [PASS] lines
   ```
4. Start the dashboard:
   ```bash
   uv run streamlit run src/sva_pid_sim/dashboard.py
   ```
   It opens in your browser at http://localhost:8501. Stop it with `Ctrl+C` in the terminal.

### Troubleshooting (found while setting this up on a Windows laptop)

| What you see | What to do |
|---|---|
| `uv` or `git` "is not recognized" | The terminal was opened before the install finished. Close it and open a new one. |
| `No pyproject.toml found` | You're in the wrong folder. `cd` into the folder that contains `pyproject.toml`. On Windows, "Extract All" on a zip often makes a folder inside a folder; use the inner one. |
| Streamlit asks for `Email:` the first time | Just press **Enter** (don't type anything). It only asks once. |
| Windows asks to let Python through the firewall | You can click **Cancel**; the dashboard still works on your own laptop. |
| PowerShell seems frozen and its title says **"Select"** | A click put it in selection mode, which pauses it. Press **Esc**. |
| A command does nothing because the dashboard is still running | Press `Ctrl+C` first; you're ready when the line starts with `PS C:\...>` again. |

## Using the dashboard

1. **Start from preset**: pick the elevator, arm or flywheel closest to your mechanism, then open
   **Mechanism** and enter its real motor, gearing and mass.
2. Click **Fill kS/kV/kA/kG from physics**. The blue *Actual* line should already follow the dashed
   *Reference* line closely.
3. Raise **kP** until the remaining error is gone. Add a little **kD** if it overshoots. Only use
   **kI** for error that friction leaves behind.
4. **Pin as baseline**, change one thing, and read the arrows on the metric tiles.
5. Under **Competition problems**, drop the battery to 10 V, add sensor noise, and turn on a sensor
   dropout. The gains should still settle.
6. In the **Export** tab, download the preset and copy the WPILib or Phoenix 6 code into the robot project.

## Command line

```bash
uv run sva-sim elevator                 # run a built-in preset (elevator, arm, flywheel)
uv run sva-sim my_arm.toml --csv out.csv  # run your own preset and save the time series
uv run sva-sim --all --check            # exit code 1 if any preset fails to settle (used in CI)
```

## Testing

```bash
uv run pytest
```

The tests cover the physics, controller, motion profile, metrics, preset loading, exports, CLI
and the dashboard itself (driven headlessly). See **[TESTING.md](TESTING.md)** for what each test proves,
the competition-failure scenarios, and the bugs found along the way.

## Project layout

```
src/sva_pid_sim/
  motors.py       DC motor model + WPILib motor constants
  mechanisms.py   Elevator, Arm, Flywheel physics; physics-derived feedforward
  profile.py      Trapezoid motion profile
  controller.py   SVA feedforward + PID (WPILib semantics) + sensor-dropout handling
  sim.py          Simulation loop with fault injection
  metrics.py      Settling time, overshoot, peak current, ...
  config.py       Load/save TOML presets with helpful errors
  export.py       WPILib and Phoenix 6 code generation
  units.py        How values are shown to people (m/cm, degrees, RPM)
  form.py         Dashboard <-> preset unit conversion
  charts.py       Altair charts
  dashboard.py    Streamlit app
  cli.py          `sva-sim` command
  presets/        elevator.toml, arm.toml, flywheel.toml
tests/            pytest suite
```

## More

- **[DESIGN.md](DESIGN.md)**: the problem, approaches considered, why this one, known limitations
- **[TESTING.md](TESTING.md)**: how to verify it works
- **[AI_LOG.md](AI_LOG.md)**: how AI tools were used
- **Demo video:** [docs/demo.mp4](docs/demo.mp4) (5 min 24 s): the dashboard on a realistic pit scenario, the bug I hit and how I fixed it, and the full test run. If it doesn't play in the browser, use the download button on that page.
