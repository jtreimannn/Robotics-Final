# AI Log

One entry per meaningful AI use: date, tool, what I asked for, what happened, and what I kept,
changed or rejected (and why).

> This entry was drafted by Claude at my request on 2026-12-14, from our chat and the repo's
> commit history, so the details below are what actually happened.

## 2026-12-13 to 2026-12-14: Building, testing and submitting the project with Claude

**Tool:** Claude (Anthropic), in the Claude app. Claude could run code and tests in its own cloud
workspace. With my permission it could also read and write files in my project folder on my laptop.
On 2026-12-14 I connected my GitHub account so it could push to this repo.

### What I asked for

1. **2026-12-13, 9:17 pm:** "Create a dashboard for my robotics project." I gave it the final-project
   rubric and a screenshot of a reference repo whose layout I wanted to follow (`src/`, `tests/`,
   `pyproject.toml`, `uv.lock`, `README.md`, `DESIGN.md`, `AI_LOG.md`). I also asked for a list of
   what I'd need to do for full credit.
2. Step-by-step instructions for testing with uv, installing uv, opening PowerShell, and getting the
   code onto GitHub. I asked for these several times in simpler words until I could follow them.
3. Help fixing a test that failed on my laptop.
4. **2026-12-14:** to finish the upload to GitHub and fill in the rubric's documentation, including
   this detailed log.

### What Claude produced

- **Code** (`src/sva_pid_sim/`, about 1,900 lines):
  - motor model with WPILib's motor constants
  - elevator, arm and flywheel physics
  - trapezoid motion profile
  - SVA feedforward + PID controller with sensor-dropout handling
  - simulation loop with fault injection (battery sag, noise, dropout)
  - metrics, TOML presets, WPILib/Phoenix 6 code export
  - the `sva-sim` command and the Streamlit dashboard
- **Tests:** 99 pytest tests, including headless dashboard tests.
- **CI:** a GitHub Actions workflow that runs the tests and checks every preset still settles, on
  Linux and Windows.
- **Docs:** README, DESIGN, TESTING and this log, plus a PR template.
- **Instructions:** the plan of small commits and PRs, and the exact command blocks I pasted into
  PowerShell.

### What I did myself (on my Windows laptop, in PowerShell and on GitHub)

1. **Set up the tools:** installed uv, unzipped the project, and ran `uv sync`.
2. **Ran the checks:** `uv run pytest`, `uv run sva-sim --all --check`, and
   `uv run streamlit run src/sva_pid_sim/dashboard.py`, then opened the dashboard in my browser.
3. **Found and reported a real bug:** the no-network test failed on Windows (problem 1 below).
4. **Updated the CI file:** ran a one-time helper (`uv run python update_ci.py`) that made CI run on
   Windows too.
5. **Installed Git** with `winget install --id Git.Git -e --source winget`.
6. **Set up Git:** `git config` with my GitHub name and email, `git init -b main`, and
   `git remote add origin https://github.com/jtreimannn/Robotics-Final.git`.
7. **Set up GitHub issues:** created the kickoff issue (#1) and four task issues: #2 Simulator core,
   #3 Presets/CLI/CI, #4 Dashboard, #5 Docs.
8. **Committed and pushed from PowerShell:**
   - `c2a01af`: setup, pushed straight to `main` because the repo was empty
   - PR #6: 4 commits (`a6b87a7`, `5512e69`, `6fae2bc`, `d47a1c4`)
   - PR #7: 4 commits (`d4a2ba5`, `3a86907`, `c310faa`, `f0b8390`)
   - PR #8: 2 commits (`3747847`, `7c7709a`)
9. **Handled the PRs on GitHub:** opened PRs #6, #7 and #8 on the website, filled in titles,
   descriptions with "Closes #N" and assignees, and merged #6 and #7 with merge commits (not
   squash) after CI passed on Linux and Windows. PR #8 was left open for teacher feedback.
10. **2026-12-14:** connected GitHub to Claude and installed the Claude GitHub App on this repo.

### What Claude did directly

- **On 2026-12-13, with my permission, it wrote files into my project folder:**
  - replaced `tests/test_dashboard.py` with the fixed version
  - updated `TESTING.md` and `AI_LOG.md`
  - added the one-time `update_ci.py` helper, which deleted itself after running

  Before writing, it checked that none of those files had been edited since I unzipped them.
- **On 2026-12-14, through the GitHub connection:**
  - checked PR #8 (no review comments yet) and merged it with a merge commit; issue #4 closed
    automatically
  - pushed the docs branch with these README, DESIGN, TESTING and AI_LOG updates, and opened the
    docs PR #9 (closes #5)

  Those commits list Claude as co-author.

## Problems I ran into: what happened, how I found it, how I fixed it

### Problem 1: A test failed on my Windows laptop

- **The problem:** `test_runs_with_no_network` failed. The test blocked *every* network connection
  to prove the dashboard doesn't need the internet. But on Windows, Python's event loop (which
  Streamlit uses) connects to `127.0.0.1`, the laptop itself, to talk to itself. The test blocked
  that too, so the app couldn't even start. The dashboard was fine; the test was too strict. It had
  only ever been run on Linux, where this doesn't happen.
- **How I identified it:** I ran `uv run pytest` in PowerShell. It said **98 passed, 1 failed**:
  `FAILED tests/test_dashboard.py::test_runs_with_no_network - OSError: network disabled for this test`,
  followed by a long `_ssock` traceback. I copied the whole output into the chat.
- **What I did to solve it:**
  1. Claude reproduced the Windows behavior on Linux and confirmed the cause from the traceback
     (`socket.socketpair` → `connect(('127.0.0.1', ...))`).
  2. Claude rewrote the test to block only connections that leave the computer. The new test also
     first checks that reaching `example.com` really is blocked, so it can't pass by accident.
  3. I downloaded the fixed file, but my next run showed the old code was still there (problem 2).
     After problem 2 was fixed: **99 passed**.
  4. To stop this happening again, CI now runs on Windows as well as Linux. I applied that change by
     running `uv run python update_ci.py`.

### Problem 2: The fixed test file didn't end up in the right folder

- **The problem:** after downloading `test_dashboard.py`, the test still failed with exactly the same
  error.
- **How I identified it:** I pasted the second failure into the chat. It still showed the old code
  (`def refuse(...)`), so the new file never replaced the old one in `tests\`.
- **What I did to solve it:** I gave Claude permission to access my project folder. It checked that
  `tests\test_dashboard.py` on my laptop was still the old version (2,637 bytes), replaced it, then
  read it back to confirm it matched the fix exactly. My next `uv run pytest` showed 99 passed.

### Problem 3: PowerShell was in the wrong folder

- **The problem:** commands only work from the project folder (the one with `pyproject.toml`). The
  zip had also extracted into a folder inside a folder.
- **How I identified it:** I typed `dir` to check, and it listed my whole Downloads folder instead of
  the project files.
- **What I did to solve it:** ran
  `cd C:\Users\miket\Downloads\frc-sva-pid-sim\frc-sva-pid-sim`, then `dir` again, and saw
  `pyproject.toml`, `src` and `tests`. This is now in the README's Troubleshooting table.

### Problem 4: Commands went into Streamlit's email prompt, and PowerShell looked frozen

- **The problem:** the first time Streamlit runs, it asks for an email. I typed the word "enter",
  and later `uv run python update_ci.py`, into that prompt, so the command never ran. PowerShell's
  title also said "Select," which means a mouse click had paused it.
- **How I identified it:** I sent a screenshot. It showed "That doesn't look like an email :(" after
  each thing I typed, and then the dashboard server starting.
- **What I did to solve it:** pressed **Esc** to leave Select mode, pressed **Ctrl+C** to stop the
  dashboard, waited for the `PS C:\...>` line, then ran `update_ci.py` and the tests again. Both
  worked. The README Troubleshooting table now says to just press Enter at the email prompt.

### Problem 5: Git wasn't installed

- **The problem:** `git --version` gave "The term 'git' is not recognized."
- **How I identified it:** I sent a screenshot of the red error.
- **What I did to solve it:** ran `winget install --id Git.Git -e --source winget`, closed and
  reopened PowerShell, `cd`'d back into the project, and `git --version` then showed
  `git version 2.56.1.windows.2`. The README setup now includes this step.

### Problem 6: I couldn't find the "master" branch to rename

- **The problem:** the plan said to rename `master` to `main`, but there was no branch button. The
  plan had assumed my repo looked like the reference screenshot. Mine was actually empty.
- **How I identified it:** I sent a screenshot of my repo. It showed GitHub's "Quick setup" page,
  which only appears for an empty repo.
- **What I did to solve it:** skipped the rename. I made a first setup commit straight to `main`
  (`git init -b main`, add, commit, `git push -u origin main`), so every later change could go
  through a pull request.

### Problem 7: Authorizing GitHub didn't seem to finish the upload

- **The problem:** I authorized Git in the browser, but my GitHub repo still showed the empty "Quick
  setup" page.
- **How I identified it:** I refreshed the repo page and sent a screenshot. Nothing had been uploaded.
- **What I did to solve it:** ran the upload block again in PowerShell. This time the output ended
  with `* [new branch] main -> main`, and after a refresh the repo showed the 5 setup files. The
  sign-in was saved, so later pushes didn't ask again.

### Problem 8: Red "'*' is not recognized" errors after a push

- **The problem:** I pasted a line of *expected output* (`* [new branch] ...`) into PowerShell as if
  it were a command.
- **How I identified it:** a screenshot showed the push had succeeded *above* the red text.
- **What I did to solve it:** nothing needed fixing. From then on I only pasted the command blocks.

### Problem 9: This log described the wrong repo

- **The problem:** an earlier draft said the layout came from "my repo," but it came from a screenshot
  of someone else's reference repo.
- **How I identified it:** when my repo turned out to be empty (problem 6), the wording was clearly wrong.
- **What I did to solve it:** had Claude correct it to say "a reference repo I had a screenshot of."

### Problems in the AI's code that Claude's own tests caught during the build (2026-12-13)

These were fixed before any code reached GitHub. Details are in TESTING.md, "Bugs found and fixed."

1. **Sensor dropout made the controller push harder.**
   - *Problem:* during a dropout, PID kept comparing the moving profile to a frozen reading. Feedback
     climbed to 4.6 V, then the derivative term kicked and hit the 80 A current limit on recovery.
   - *Found by:* a fault-scenario run (peak current jumped from 32 A to 80 A).
   - *Fix:* hold the last correction, fall back to feedforward only, and clear derivative memory on
     recovery. Regression tests added.
2. **The flywheel dashboard crashed on the second click.**
   - *Problem:* Streamlit deletes the value of a hidden widget (kG is hidden for flywheels).
   - *Found by:* a headless dashboard test.
   - *Fix:* re-save the form values at the top of each run.
3. **The typo hint missed capitalization.**
   - *Problem:* `kp` didn't suggest `kP`.
   - *Found by:* a unit test.
   - *Fix:* check for case-insensitive matches first.

## What I kept, changed or rejected, and why

- **Kept:** all the generated code and tests. I didn't edit the Python by hand. I checked it by
  running the full test suite, the preset check and the dashboard on my own machine, and by watching
  CI pass on Linux and Windows for PRs #7 and #8.
- **Changed because of my own testing:**
  - the no-network test and CI on Windows (problem 1)
  - the README setup steps and Troubleshooting table, built from problems 3 to 5
  - the corrections to the plan and this log (problems 6 and 9)
- **Rejected:** nothing from the feature set. I did ask for the instructions again in simpler words
  several times, because the first versions assumed I already knew PowerShell and Git.
- **Not done yet, and stated honestly in the docs:**
  - no Robot subteam member has run the teammate test (TESTING.md)
  - the exported Java hasn't been compiled in the team's robot project (DESIGN.md, criterion 7)

## Lessons for next time

- Testing on my own laptop early is what found problem 1. The code had only been tested on Linux.
- Setting up Git and connecting GitHub at the start would have saved most of the trouble on the last
  night.
- Paste only commands into the terminal, and when something looks wrong, check where I am with `dir`
  first.
- I need to be able to explain every file myself, so the next step is reading `controller.py`,
  `sim.py` and `dashboard.py` until I can walk through one control tick without notes.

## Checked against sources

- Motor constants were copied from WPILib's `DCMotor.java` (current Kraken X60 values: 7.157 N·m,
  374.4 A, 6065 RPM).
- The Phoenix 6 method names (`withKG`, `withGravityType`, `GravityTypeValue.Arm_Cosine`) were checked
  against CTRE's API documentation.
