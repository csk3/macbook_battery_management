"""MacBook battery controller. No arguments = read-only status."""
import argparse
import csv
from datetime import datetime
import fcntl
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

BATT = "/opt/homebrew/bin/batt"
DEFAULTS = dict(lower=70, upper=80, cycles=1, interval=30, phase_minutes=240)


def settings(path=None):
    data = json.loads(Path(path).read_text()) if path else {}
    if not isinstance(data, dict) or data.keys() - DEFAULTS.keys():
        raise ValueError("Unknown configuration keys or invalid JSON object")
    cfg = {**DEFAULTS, **data}
    if any(type(v) is not int for v in cfg.values()):
        raise ValueError("All settings must be integers")
    if not (0 < cfg["lower"] < cfg["upper"] < 100 and cfg["upper"] >= 10
            and 1 <= cfg["cycles"] <= 100 and 5 <= cfg["interval"] <= 60
            and 1 <= cfg["phase_minutes"] <= 1440):
        raise ValueError("Invalid limits, cycles, interval or phase_minutes")
    return cfg


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=10)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"Command failed: {args}")
    return result.stdout.strip()


def battery():
    output = run("/usr/bin/pmset", "-g", "batt")
    level = re.search(r"InternalBattery[^\n]*?([0-9]+)%", output)
    source = re.search(r"'(AC|Battery) Power'", output)
    if not level or not source or not 0 <= int(level[1]) <= 100:
        raise ValueError("Cannot read internal battery or power source")
    return int(level[1]), source[1]


def batt(*args):
    return run(BATT, *args)


def cycle(cfg, log, read=battery, command=batt, sleep=time.sleep, clock=time.time):
    """Count upper -> lower -> upper trips. Renew a short adapter timer."""
    phase = "prepare"
    completed = failures = 0
    started = clock()
    renew = None
    try:
        while True:
            try:
                level, source = read()
                failures = 0
            except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                failures += 1
                print(f"Read failure {failures}: {exc}", file=sys.stderr)
                if failures >= 3:
                    raise RuntimeError("Lost battery telemetry") from exc
                sleep(5)
                continue

            now = clock()
            if not 0 <= now - started < cfg["phase_minutes"] * 60:
                raise RuntimeError(f"Timeout or clock change during {phase}")
            event = ""
            if phase == "discharge":
                if level <= cfg["lower"]:
                    command("adapter", "enable")
                    phase, started, renew = "recharge", now, None
                    event = "enable"
                elif source != "Battery":
                    raise RuntimeError("Discharge interrupted or timer expired")
            elif source != "AC":
                raise RuntimeError("Expected AC power. Check the cable and batt status.")
            elif level >= cfg["upper"]:
                if phase == "recharge":
                    completed += 1
                phase = "done" if completed == cfg["cycles"] else "discharge"
                started = now

            if phase == "discharge" and (renew is None or now >= renew):
                # Mark ownership before sending: a timeout may follow a successful write.
                renew = now + 90
                command("adapter", "disable", "--for=3m")
                event = "timed_disable"

            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            csv.writer(log).writerow([stamp, level, source, phase, completed, event])
            log.flush()
            print(f"{stamp} {level}% {source} -> {phase} ({completed}/{cfg['cycles']})",
                  flush=True)
            if phase == "done":
                return
            sleep(cfg["interval"])
    finally:
        if renew is not None:
            try:
                command("adapter", "enable")
            except Exception as exc:
                raise RuntimeError("Restore failed! Check cable and run sudo batt adapter enable") from exc


def stop(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="status",
                        choices=["status", "health", "cycle", "restore"])
    parser.add_argument("--config", help="JSON overrides for health or cycle")
    parser.add_argument("--log", default="battery.csv")
    args = parser.parse_args()
    if args.mode == "status":
        level, source = battery()
        print(f"{level}% | {source} Power")
        return
    if args.mode == "restore":
        batt("adapter", "enable")
        print("Adapter enable command accepted. Check power with pmset -g batt.")
        return

    cfg = settings(args.config)
    with Path(__file__).open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.mode == "health":
            batt("limit", str(cfg["upper"]))
            try:
                batt("lower-limit-delta", str(cfg["upper"] - cfg["lower"]))
            except Exception as exc:
                raise RuntimeError("Upper limit applied, delta failed. Check batt status.") from exc
            print("Persistent limits submitted. Verify with batt status.")
            return

        if "--for" not in batt("adapter", "disable", "--help"):
            raise RuntimeError("Timed adapter control required")
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, stop)
        with open(args.log, "a", newline="", encoding="utf-8") as log:
            if log.tell() == 0:
                csv.writer(log).writerow(["time", "percent", "source_before", "phase_after",
                                          "completed", "action"])
            cycle(cfg, log)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Stopped. Verify AC power with pmset -g batt.")
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Error: {error}")
