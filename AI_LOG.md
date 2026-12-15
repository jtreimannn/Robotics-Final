# AI Log

One entry per meaningful AI use: date, tool, what I asked for, what I kept, changed or rejected, and why.

> These entries were drafted by Claude at my request on 2026-12-14, from our chat and the repo's
> commit history, so the details below are what actually happened.

| # | Date | Tool | What I used it for |
|---|---|---|---|
| 1 | 2026-12-13 | Claude (Anthropic) | Building the simulator, the tuning dashboard and the tests |
| 2 | 2026-12-13 | Claude (Anthropic) | **Fixing the test that failed when I ran it in PowerShell** (the main problem) |
| 3 | 2026-12-13 | Claude (Anthropic) | Step-by-step instructions for testing with uv and committing with Git |
| 4 | 2026-12-14 | Claude (Anthropic), with my GitHub connected | Finishing the upload and writing the documentation |

**About the tool:** Claude ran in the Claude app. It could run code and tests in its own cloud
workspace, which runs Linux. With my permission it could read and write files in my project folder on
my Windows laptop. From entry 4 on, it could also push to this repo through the GitHub connection I
set up.

---

## Entry 1 (2026-12-13): Building the simulator and the dashboard

**What I asked for:** I asked it to help me create a dashboard, and it gave me various prompts using
the grading rubric. I modeled the dashboard on them and created a new FRC SVA-PID Physics Simulator,
laid out like a reference repo I had a screenshot of (`src/`, `tests/`, `pyproject.toml`, `uv.lock`,
`README.md`, `DESIGN.md`, `AI_LOG.md`).

**What it produced:**
- the `sva_pid_sim` package: motor model with WPILib's constants, elevator/arm/flywheel physics,
  trapezoid profile, SVA feedforward + PID controller, simulation with fault injection, metrics,
  TOML presets, WPILib/Phoenix 6 code export, the `sva-sim` command, and the Streamlit dashboard
- 99 pytest tests
- GitHub Actions CI
- first drafts of the README, DESIGN and TESTING docs

### Dashboard problems found and fixed during the build

Claude found these itself, through headless dashboard tests and by taking screenshots of the running
dashboard. All were fixed before the code reached GitHub.

**1. The flywheel dashboard crashed on the second click**
- **What the problem was:** after switching to the flywheel preset, clicking any button crashed the
  app with `KeyError: st.session_state has no key "gain.kG"`. kG and the motion-profile limits are
  hidden for flywheels, and Streamlit deletes the stored value of any widget that isn't drawn during a
  run, so the next run couldn't find it.
- **How it was found:** a headless test (Streamlit's `AppTest`) switched to the flywheel and clicked
  **Fill kS/kV/kA/kG from physics**.
- **How it was solved:** `dashboard.py` re-saves every form value at the top of each run, which is the
  workaround Streamlit's docs recommend. `test_flywheel_survives_a_second_interaction` guards it.

**2. Sensor dropout caused an 80 A current spike (visible on the Current tab)**
- **What the problem was:** with a 0.4 s encoder dropout on the elevator:
  - peak current jumped from 32 A to the 80 A limit
  - tracking error went from 0.6 cm to 2.75 cm

  During the dropout, PID kept comparing the *moving* profile to a *frozen* reading. Feedback climbed
  from 0.06 V to 4.6 V. When the reading came back, the derivative term kicked -3.2 V.
- **How it was found:** a fault-scenario simulation run, then printing the controller output tick by
  tick through the dropout.
- **How it was solved:** `controller.py` now holds the last *correction* for up to 0.1 s, then runs
  feedforward only ("safe mode"), and clears derivative memory on recovery. Peak current is back to
  32 A. `test_sensor_dropout_does_not_cause_a_current_spike` and
  `test_no_derivative_kick_when_sensor_returns` guard it.

**3. The metric tiles were unreadable for the elevator**
- **What the problem was:** small errors were shown in meters (`0.000785 m`), and the tiles cut them
  off as "0.000…". Labels like "Steady-state e…" were cut off too.
- **How it was found:** a screenshot of the running dashboard.
- **How it was solved:**
  - Errors, tolerance and noise now use cm for the elevator, degrees for the arm, and RPM for the
    flywheel (`units.py`, `form.py`).
  - Labels were shortened ("Final error," "Saturated," "Tracking error"), with full explanations in
    the hover help.
  - `test_friendly_units` guards it.

**4. "No change" showed up as a red warning arrow**
- **What the problem was:** right after **Pin as baseline**, unchanged metrics showed "+0.00 s" with
  a red arrow, as if they'd gotten worse.
- **How it was found:** a screenshot after pinning a baseline.
- **How it was solved:** a change that rounds to zero now shows no arrow.
  `test_pinning_a_baseline_shows_deltas` checks that there are no arrows right after pinning, and an
  arrow once kP is lowered.

**5. The total-voltage line was hidden**
- **What the problem was:** on the Voltage tab, the **Total** line was drawn under **Feedforward**,
  so you couldn't see it.
- **How it was found:** a screenshot of the Voltage tab.
- **How it was solved:** the series are now drawn Feedforward, Feedback, Total, so Total is on top
  (`charts.py`).

**What I kept, changed or rejected, and why:**
- **Kept:** all the code and tests. I didn't edit the Python by hand. I checked it by running it on my
  own laptop (entry 2).
- **Changed:** the project plan. Claude first assumed my repo already had code and a `master` branch,
  based on the reference screenshot. My repo was actually empty, so we made the first commit
  straight to `main` instead of renaming a branch.

---

## Entry 2 (2026-12-13): Fixing the test that failed when I ran it in PowerShell

**What I asked for:** help with a failing test. I pasted the full PowerShell output and asked
"what do i do," then "it failed again please problem solve."

This is the main bug of the project, and I found it myself by running the tests on my own machine.
It's also bug 4 in TESTING.md.

### 1. What the problem was

One of the 99 tests, `test_runs_with_no_network`, failed on my Windows laptop. It had passed every
time on Linux.

That test proves the dashboard works with **no internet**, which matters because venue wifi is
unreliable. To do that, it replaced Python's `socket.connect` with a function that always raises
`OSError("network disabled for this test")`. So **any** network connection during the test made it
fail, even one that never leaves the laptop.

On Windows, Python's event loop (which Streamlit uses to run the app) needs a "socketpair" to talk to
itself:
- Linux has a built-in `socketpair` that never calls `connect`.
- Windows doesn't, so Python fakes one by **connecting to its own laptop at `127.0.0.1`**.

The test blocked that local connection, so the app couldn't even start. **The dashboard never used
the internet; the test was too strict.** It couldn't tell "this computer" apart from "the internet."
The problem only showed up on Windows, and every earlier run had been on Linux in Claude's workspace.

### 2. How I found it

**Step 1: I ran the full test suite in PowerShell** from the project folder
(`C:\Users\miket\Downloads\frc-sva-pid-sim\frc-sva-pid-sim`), after `uv sync`:

```powershell
uv run pytest
```

**Step 2: I read the result.**

```
tests\test_dashboard.py ........F                                     [ 39%]
...
FAILED tests/test_dashboard.py::test_runs_with_no_network - OSError: network disabled for this test
=============================== 1 failed, 98 passed in 12.81s ===============================
```

Below the summary was a long warning ending in:

```
AttributeError: 'ProactorEventLoop' object has no attribute '_ssock'
```

**Step 3: I narrowed it down.** 98 of 99 passed, including every physics, controller, simulation and
dashboard-behavior test. So the project itself worked; only this one test was broken.

**Step 4: I reported the whole output.** I copied everything PowerShell printed into the chat, not
just "it failed." That mattered, because the useful clue was deep in the traceback.

**Step 5: I traced where the connection came from.** The full traceback (from my second run, step 3
of the solution below) showed the chain of calls that ended at the blocked connection:

```
streamlit AppTest  →  asyncio.new_event_loop()
  →  ProactorEventLoop.__init__  →  _make_self_pipe()
  →  socket.socketpair()  →  _fallback_socketpair()
  →  csock.connect(('127.0.0.1', 51869))          ← blocked by the test
```

`127.0.0.1` is the laptop itself. `_fallback_socketpair` is the Windows-only fake socketpair. The
`_ssock` warning was a side effect: the event loop failed halfway through being built, then failed
again while Python cleaned it up.

**Step 6: Claude confirmed the cause by reproducing it.** It made Linux behave like Windows by
swapping in the same connect-to-127.0.0.1 `socketpair`. The test then failed with my exact error,
which proved this was the cause and not something else on my laptop.

### 3. How I solved it

**Step 1: Fixed the test so it blocks only the internet.** It now lets `127.0.0.1`, `::1` and
`localhost` through:

```python
local_hosts = {"127.0.0.1", "::1", "localhost"}

def connect(self, address, *args, **kwargs):
    if isinstance(address, tuple) and address[0] not in local_hosts:
        raise OSError(f"network disabled for this test (tried to reach {address[0]})")
    return real_connect(self, address, *args, **kwargs)
```

It also blocks DNS lookups (`socket.getaddrinfo`) for any outside host.

**Step 2: Made sure the test can't pass by accident.** Before running the app, it now checks that
reaching a real website really fails:

```python
with pytest.raises(OSError, match="network disabled"):
    socket.create_connection(("example.com", 443), timeout=1)
```

**Step 3: Got the fixed file onto my laptop, which took two tries.**
- **First try:** I downloaded the fixed `test_dashboard.py` and moved it toward the `tests\` folder,
  then ran `uv run pytest` again. **Same failure.** The new output still showed the old code
  (`def refuse(*args, **kwargs)`), which told me the new file never replaced the old one.
- **Second try:** I gave Claude permission to access my project folder. It confirmed my laptop still
  had the old file (2,637 bytes), replaced it with the fixed version (3,722 bytes), then read it back
  and checked that it matched exactly.

**Step 4: Re-ran the tests in PowerShell to confirm the fix:**

```
==================================== 99 passed in 8.62s ====================================
```

All 99 passed, and the `_ssock` warning was gone.

**Step 5: Stopped it from happening again.** This slipped through because CI only ran on Linux. I
ran `uv run python update_ci.py` in PowerShell, which changed the GitHub Actions workflow to test on
both operating systems. (`update_ci.py` was a one-time helper Claude put in my project folder, because
it couldn't edit the `.github` folder on my laptop remotely. It deleted itself after running, which
is why it isn't in the repo.) The new setting:

```yaml
strategy:
  fail-fast: false
  matrix:
    os: [ubuntu-latest, windows-latest]
```

Since then, every PR has passed on both `ubuntu-latest` and `windows-latest` (PRs #7 to #10).

### What I learned

- Passing on one computer isn't proof. Running the tests on my own Windows laptop found a bug that
  every Linux run missed.
- Paste the whole error, not just the summary line. The real clue was
  `connect(('127.0.0.1', ...))`, deep in the traceback.
- After a fix, rerun the check and read the output. My second run proved the fix hadn't been applied
  yet.
- A "no internet" test has to tell the difference between *this computer* and *the internet*.

**What I kept, changed or rejected, and why:**
- **Rejected:** Claude's original no-network test, because it was wrong on Windows.
- **Kept:** the corrected test and the fix.
- **Changed:** CI now runs on Windows as well as Linux, so a Windows-only failure shows up on the PR.
- **Rejected:** my first way of applying the fix (downloading and moving the file myself), because
  the rerun proved it didn't work. I let Claude place the file directly instead.

---

## Entry 3 (2026-12-13): Instructions for testing with uv and committing with Git

**What I asked for:** step-by-step instructions for installing uv, running the tests, opening
PowerShell in the right folder, installing Git, and getting the code onto GitHub through pull
requests.

**What it produced:**
- copy-paste command blocks for each step, with what I should see after each one
- a plan of small commits on feature branches:
  - PR #6: 4 commits
  - PR #7: 4 commits
  - PR #8: 2 commits
- PR descriptions that link each issue with "Closes #N"

**What I did with it:** I ran every block in PowerShell on my laptop and made all the commits for
PRs #6 to #8 myself. I opened those three PRs on GitHub, and merged #6 and #7 with merge commits
(not squash) after CI passed.

**What I kept, changed or rejected, and why:**
- **Rejected:** the first versions of the instructions. They assumed I already knew PowerShell and Git,
  so I asked for simpler versions, step by step, until I could follow them.
- **Rejected:** a separate planning document. I asked for the instructions directly in the chat
  instead.
- **Changed:** instructions that mixed commands with "you should see" lines. Pasting an output line
  into PowerShell caused harmless errors, so after that I pasted only the command blocks.

---

## Entry 4 (2026-12-14): Finishing the upload and the documentation

**What I asked for:**
- for Claude to upload the rest of the project to GitHub, check it against the rubric, and write
  this log in detail
- then for the log to focus on the test failure and the dashboard fixes

**What it did:** I connected my GitHub account to Claude and installed the Claude GitHub App on this
repo. Claude then:
- merged PR #8 (no review comments had been posted), which closed issue #4
- wrote the docs and opened and merged PR #9 (closing issue #5), PR #10 and the follow-up PRs for
  this log, each after CI passed on Linux and Windows
- checked the repo against the rubric from a fresh clone: `uv sync --locked`, 99 tests passed, every
  preset passed, and no secrets were found

Those commits list Claude as co-author.

**What I kept, changed or rejected, and why:**
- **Changed:** I asked Claude to rewrite this log to focus on the test failure and the dashboard fixes
  instead of my setup problems, and to use one entry per AI use, the way the rubric asks.
- **Rejected:** a sentence in an earlier draft that said the layout came from "my repo." It came from
  a screenshot of someone else's reference repo, so it was corrected.
- **Not done yet, and stated honestly in the docs:**
  - no Robot subteam member has run the teammate test (TESTING.md)
  - the exported Java hasn't been compiled in the team's robot project (DESIGN.md, criterion 7)

---

## Checked against sources

- Motor constants were copied from WPILib's `DCMotor.java` (current Kraken X60 values: 7.157 N·m,
  374.4 A, 6065 RPM).
- The Phoenix 6 method names (`withKG`, `withGravityType`, `GravityTypeValue.Arm_Cosine`) were checked
  against CTRE's API documentation.
