# AI Log

One entry per meaningful AI use: date, tool, what I asked for, what happened, and what I kept,
changed or rejected (and why).

> This entry was drafted by Claude at my request on 2026-12-14, from our chat and the repo's
> commit history, so the details below are what actually happened.

## 2026-12-13 to 2026-12-14: Building and testing the tuning dashboard with Claude

**Tool:** Claude (Anthropic), in the Claude app. Claude could run code and tests in its own cloud
workspace (Linux). With my permission it could also read and write files in my project folder on my
Windows laptop. On 2026-12-14 I connected my GitHub account so it could push to this repo.

**What I asked for:** a tuning dashboard for my SVA-PID simulator that follows the final-project
rubric, the code for the repo (laid out like a reference repo I had a screenshot of), and
step-by-step instructions for testing it and getting it onto GitHub.

**What Claude produced:**
- the `sva_pid_sim` package: physics, controller, simulation, metrics, presets, code export,
  `sva-sim` command and the Streamlit dashboard
- 99 pytest tests
- GitHub Actions CI
- drafts of the README, DESIGN, TESTING and this log

**Who did what:**
- **Me:** I ran everything on my own Windows laptop in PowerShell (uv, pytest, the dashboard, Git).
  I made the commits for PRs #6, #7 and #8, and opened PRs #6 to #8 and merged #6 and #7 on GitHub.
- **Claude:** it wrote the code, tests and docs. With my permission, it replaced one file on my
  laptop. On 2026-12-14 it merged PR #8 and pushed the docs PRs, which list Claude as co-author.

---

## The main problem: a test failed when I ran it in PowerShell

This is the bug I found myself, by running the test suite on my own machine. It's also bug 4 in
TESTING.md.

### What I ran

In PowerShell, from the project folder (`C:\Users\miket\Downloads\frc-sva-pid-sim\frc-sva-pid-sim`),
after `uv sync`:

```powershell
uv run pytest
```

### What I saw

```
tests\test_dashboard.py ........F                                     [ 39%]
...
FAILED tests/test_dashboard.py::test_runs_with_no_network - OSError: network disabled for this test
=============================== 1 failed, 98 passed in 12.81s ===============================
```

Below that was a long warning ending in:

```
AttributeError: 'ProactorEventLoop' object has no attribute '_ssock'
```

98 of 99 tests passed. The one that failed is the test that proves the dashboard works with **no
internet**, which matters because venue wifi is unreliable.

### How I identified the cause

1. **I narrowed it down to one test.** The other 98 passed, including every physics, controller and
   simulation test, so the project itself worked. Only `test_runs_with_no_network` was broken.
2. **I reported the full output.** I copied everything PowerShell printed and pasted it into the
   chat, instead of just saying "it failed."
3. **The test's own code showed what it did.** It replaced Python's `socket.connect` with a function
   that always raises `OSError("network disabled for this test")`. So *any* network connection
   during the test would fail it, even one that never leaves the laptop.
4. **The traceback showed where the connection came from.** The full output from my second run
   showed the chain:
   ```
   streamlit AppTest  →  asyncio.new_event_loop()
     →  ProactorEventLoop.__init__  →  _make_self_pipe()
     →  socket.socketpair()  →  _fallback_socketpair()
     →  csock.connect(('127.0.0.1', 51869))        ← blocked by the test
   ```
   `127.0.0.1` is the laptop itself, not the internet.
5. **Why only Windows:** Windows has no built-in `socketpair`, so Python fakes one by connecting
   to its own laptop over `127.0.0.1`. Linux has a real `socketpair` that never calls `connect`. The
   test had only ever been run on Linux, in Claude's workspace, so the problem never showed up there.
   The `_ssock` warning was a side effect: the event loop failed halfway through being built, and
   then failed again while being cleaned up.
6. **Claude confirmed it by reproducing the failure on Linux.** It swapped in the same
   connect-to-127.0.0.1 version of `socketpair` that Windows uses. The test then failed with my
   exact error, which proved the cause.

**Conclusion:** the dashboard didn't use the internet. The test was too strict. It blocked the
connection Windows makes to itself, not just connections to the internet.

### What I did to solve it

1. **Fixed the test.** It now blocks only connections that leave the computer, and allows
   `127.0.0.1`, `::1` and `localhost`:
   ```python
   local_hosts = {"127.0.0.1", "::1", "localhost"}

   def connect(self, address, *args, **kwargs):
       if isinstance(address, tuple) and address[0] not in local_hosts:
           raise OSError(f"network disabled for this test (tried to reach {address[0]})")
       return real_connect(self, address, *args, **kwargs)
   ```
   It also blocks DNS lookups for outside hosts (`socket.getaddrinfo`).
2. **Made sure the test can't pass by accident.** Before running the app, it now checks that
   reaching `example.com` really fails:
   ```python
   with pytest.raises(OSError, match="network disabled"):
       socket.create_connection(("example.com", 443), timeout=1)
   ```
3. **Put the fixed file on my laptop, which took two tries.**
   - First I downloaded `test_dashboard.py` and tried to move it into `tests\`, then ran
     `uv run pytest` again. **Same failure.** The new output still showed the old code
     (`def refuse(*args, **kwargs)`), so the new file never replaced the old one.
   - Then I gave Claude permission to access my project folder. It confirmed the laptop still had
     the old 2,637-byte file, replaced it with the 3,722-byte fixed version, and read it back to
     check that it matched exactly.
4. **Re-ran the tests in PowerShell:**
   ```
   ==================================== 99 passed in 8.62s ====================================
   ```
   The `_ssock` warning was gone too.
5. **Stopped it from happening again.** CI ran only on Linux, which is why this slipped through. I
   ran `uv run python update_ci.py` in PowerShell to switch the GitHub Actions workflow to run on
   both systems:
   ```yaml
   strategy:
     fail-fast: false
     matrix:
       os: [ubuntu-latest, windows-latest]
   ```
   Since then, every PR has passed on both `ubuntu-latest` and `windows-latest` (PRs #7, #8, #9).

### What I learned

- A test that passes on one computer isn't proof. Running it on my own Windows laptop found a
  problem that the Linux test runs never could.
- When something fails, paste the **whole** output. The useful clue (`connect(('127.0.0.1', ...))`)
  was deep in the traceback, not in the one-line summary.
- After "fixing" something, rerun the check and read the output. My second run proved the fix
  hadn't actually been applied yet.
- A "no internet" test has to tell the difference between *this computer* and *the internet*.

---

## Dashboard issues found and fixed during the build

Claude found these on 2026-12-13, through its own headless dashboard tests and by taking screenshots
of the running dashboard. Each was fixed before the code reached GitHub, and each fix is in the
merged code.

### 1. The flywheel dashboard crashed on the second click

- **Problem:** after switching to the flywheel preset, clicking any button crashed the app with
  `KeyError: st.session_state has no key "gain.kG"`.
- **How it was found:** a headless test (Streamlit's `AppTest`) switched to the flywheel and clicked
  **Fill kS/kV/kA/kG from physics**.
- **Cause:** kG and the motion-profile limits are hidden for flywheels. Streamlit deletes the stored
  value of any widget that isn't drawn during a run, so the next run couldn't find it.
- **Fix:** `dashboard.py` re-saves every form value at the top of each run, which is the workaround
  Streamlit's docs recommend.
- **Guarded by:** `test_flywheel_survives_a_second_interaction`.

### 2. Sensor dropout caused an 80 A current spike (visible on the Current tab)

- **Problem:** with a 0.4 s encoder dropout on the elevator, peak current jumped from 32 A to the
  80 A current limit, and tracking error went from 0.6 cm to 2.75 cm.
- **How it was found:** a fault-scenario simulation run, then printing the controller output tick by
  tick through the dropout.
- **Cause:** during the dropout, PID kept comparing the *moving* profile to a *frozen* reading. The
  error grew 2 cm per tick, and feedback climbed from 0.06 V to 4.6 V. When the reading came back,
  the derivative term compared it to the stale error and kicked -3.2 V.
- **Fix:** `controller.py` now holds the last *correction* for up to 0.1 s, then runs feedforward only
  ("safe mode"), and clears derivative memory on recovery. Peak current is back to 32 A.
- **Guarded by:** `test_sensor_dropout_does_not_cause_a_current_spike` and
  `test_no_derivative_kick_when_sensor_returns`.

### 3. The metric tiles were unreadable for the elevator

- **Problem:** small errors were shown in meters (`0.000785 m`), and the tiles cut them off as
  "0.000…". Long labels like "Steady-state e…" were cut off too.
- **How it was found:** a screenshot of the running dashboard.
- **Fix:**
  - Errors, tolerance and sensor noise now use finer units: cm for the elevator, degrees for the
    arm, RPM for the flywheel (`units.py`, `form.py`).
  - Labels were shortened ("Final error," "Saturated," "Tracking error"), with the full explanation
    in each tile's hover help.
- **Guarded by:** `test_friendly_units` (the elevator tolerance shows as 1 cm).

### 4. "No change" showed up as a red warning arrow

- **Problem:** right after **Pin as baseline**, unchanged metrics showed "+0.00 s" with a red arrow,
  as if they'd gotten worse.
- **How it was found:** a screenshot after pinning a baseline.
- **Fix:** a change that rounds to zero now shows no arrow at all.
- **Guarded by:** `test_pinning_a_baseline_shows_deltas`. It checks that there are no arrows right
  after pinning, and an arrow once kP is lowered.

### 5. The total-voltage line was hidden on the Voltage chart

- **Problem:** the **Total** line was drawn underneath **Feedforward**, so you couldn't see it.
- **How it was found:** a screenshot of the Voltage tab.
- **Fix:** the series are drawn in the order Feedforward, Feedback, Total, so Total is on top
  (`charts.py`).

---

## What I kept, changed or rejected, and why

- **Kept:** all the generated code and tests. I didn't edit the Python by hand. I verified it by
  running the full test suite, the preset check and the dashboard on my own Windows laptop, and by
  checking that CI passed on Linux and Windows.
- **Changed because of my own testing:**
  - the no-network test
  - CI now runs on Windows as well as Linux
- **Rejected:** nothing from the feature set.
- **Not done yet, and stated honestly in the docs:**
  - no Robot subteam member has run the teammate test (TESTING.md)
  - the exported Java hasn't been compiled in the team's robot project (DESIGN.md, criterion 7)

## Checked against sources

- Motor constants were copied from WPILib's `DCMotor.java` (current Kraken X60 values: 7.157 N·m,
  374.4 A, 6065 RPM).
- The Phoenix 6 method names (`withKG`, `withGravityType`, `GravityTypeValue.Arm_Cosine`) were checked
  against CTRE's API documentation.
