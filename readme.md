# MacBook Battery Management

Manage charging limits and run supervised battery cycle tests on an Apple Silicon MacBook. You'll need Python 3.9 or later and a running `batt` daemon. The commands below target `batt` v0.8.0.

The script uses only the Python standard library. You can run it with just `main.py`. The other files are optional.

## Quick start

From the extracted project directory, run these checks. They leave your power settings unchanged. The last command runs the tests included in `test_main.py`.

```sh
python3 main.py
batt status
python3 -m unittest
```

If `batt status` cannot connect to the daemon, check the [batt installation and service instructions](https://github.com/charlie0129/batt). The script expects the executable at `/opt/homebrew/bin/batt`.

Use `sudo` only after reviewing the script and confirming that you trust the project directory. When you run the script with `sudo`, any new CSV log it creates belongs to `root`.

## Everyday use

Record your current limits with `batt status` before applying new ones. The new settings replace the existing limits and remain active after the script exits.

```sh
sudo python3 main.py health
batt status
```

By default, `health` sets an 80% charge limit with a 10-percentage-point gap. This lets `batt` pause charging at 80% and resume when the battery drops below 70%. The script leaves the power adapter enabled.

To remove the charge limit, run `sudo batt limit 100`. The `restore` command only re-enables the power adapter.

## Supervised cycle testing

Keep your MacBook plugged in, awake, and open throughout the test. Check that existing charge limits allow the battery to reach your upper threshold. Cycle mode leaves those limits in place. Avoid running other battery controllers during the test.

```sh
sudo python3 main.py cycle --config config.json
```

By default, the script waits until the battery reaches at least 80%, discharges it to 70% or below, then recharges it to at least 80%. That completes one cycle.

Both `cycle` and `health` accept `--config`. Omit it to use the built-in defaults below. All values must be integers.

| Setting | Default | Description |
|---|---:|---|
| `lower` | 70 | Lower threshold (%). Must be at least 1 and below `upper`. |
| `upper` | 80 | Upper threshold (%), from 10 to 99. |
| `cycles` | 1 | Number of complete cycles, from 1 to 100. |
| `interval` | 30 | Seconds between readings, from 5 to 60. |
| `phase_minutes` | 240 | Maximum minutes per phase, from 1 to 1440. |

### Logging

The script appends readings to `battery.csv`. Use `--log` to specify a different path. Each row records the local timestamp, battery percentage, power source before the action, phase after the decision, completed cycle count, and action taken.

The power source comes from `pmset`. An `AC` reading alone does not confirm that the battery is charging.

### Automatic recovery

Each discharge command sets a three-minute timer to re-enable the adapter. The script renews the timer at the first reading after 90 seconds have elapsed. If Python exits unexpectedly, automatic recovery still depends on a functioning `batt` daemon.

During a discharge it initiated, the script tries to re-enable the adapter after three consecutive failed readings, a phase timeout, or a keyboard interrupt (`Ctrl+C`).

Sleep or heavy system load can delay readings and cause the battery to pass a threshold before the script reacts. The script does not prevent sleep when the lid is closed.

### Manual recovery

If you need to restore external power immediately, stop the test first. Then re-enable the adapter and check the power source and controller status.

```sh
sudo python3 main.py restore
pmset -g batt
batt status
```

If the script is unavailable, run `sudo batt adapter enable` directly. If external power still hasn't returned, check the physical power connection and the `batt` daemon.
