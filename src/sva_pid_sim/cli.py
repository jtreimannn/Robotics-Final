"""Command line: run presets without the dashboard (for CI and quick checks).

    uv run sva-sim elevator                 # a built-in preset
    uv run sva-sim my_arm.toml --csv out.csv
    uv run sva-sim --all --check            # exit 1 if any preset fails to settle

Exit codes: 0 ok, 1 a run didn't settle (only with --check), 2 a preset couldn't be loaded.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import ConfigError, Preset, builtin_presets, load_preset
from .metrics import compute_metrics
from .sim import SimulationError, run_simulation
from .units import DISPLAY


def _resolve(name: str, builtins: dict[str, Preset]) -> Preset:
    if name in builtins:
        return builtins[name]
    if Path(name).suffix == ".toml" or Path(name).exists():
        return load_preset(name)
    raise ConfigError(f"'{name}' is not a built-in preset ({', '.join(builtins)}) or a .toml file")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sva-sim", description="Run SVA-PID simulations.")
    parser.add_argument("presets", nargs="*", help="built-in preset name or path to a .toml file")
    parser.add_argument("--all", action="store_true", help="run every built-in preset")
    parser.add_argument("--csv", type=Path, help="write the (single) run's time series to this CSV")
    parser.add_argument("--check", action="store_true", help="exit with code 1 if any run fails to settle")
    args = parser.parse_args(argv)

    builtins = builtin_presets()
    names = list(builtins) if args.all else args.presets
    if not names:
        parser.error("give at least one preset, or --all")
    if args.csv and len(names) != 1:
        parser.error("--csv works with exactly one preset")

    failures = errors = 0
    for name in names:
        try:
            preset = _resolve(name, builtins)
            result = run_simulation(preset.mechanism, preset.gains, preset.scenario, preset.faults)
        except (ConfigError, SimulationError) as exc:
            print(f"{name}: ERROR - {exc}", file=sys.stderr)
            errors += 1
            continue

        m = compute_metrics(result)
        units = DISPLAY[preset.mechanism.kind]
        status = "PASS" if m.settled else "FAIL"
        settle = f"{m.settling_time:.3f} s" if m.settling_time is not None else "never"
        final_error = f"{m.steady_state_error * units.error_scale:.2g} {units.error_unit}"
        print(f"[{status}] {preset.name}: settled {settle}, overshoot {m.overshoot_pct:.1f}%, "
              f"final error {final_error}, peak current {m.peak_current:.0f} A/motor")
        for warning in result.warnings:
            print(f"    warning: {warning}")
        if not m.settled:
            failures += 1
        if args.csv:
            result.to_frame().to_csv(args.csv, index=False)
            print(f"    wrote {args.csv}")

    if errors:
        return 2  # bad input is always an error, with or without --check
    return 1 if (args.check and failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
