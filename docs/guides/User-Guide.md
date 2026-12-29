# User Guide

## CLI mode

```bash
./monitor.sh
```

```
==============================
  Process Monitor & Manager
==============================
  Inspect
    1. System Summary
    2. Show Process Info
    3. Show Process Tree
    4. Search Process
    5. Show Alerts (High CPU/MEM)
    6. Live Dashboard
  Control
    7. Kill Process
    8. Suspend Process
    9. Resume Process
  More
   10. Export to CSV
   11. Credits
    0. Exit
==============================
```

- **1 — System Summary.** CPU, memory, swap, load, uptime, task counts, and the top CPU and memory processes. Takes about half a second, because CPU use is measured between two readings.
- **2 — Show Process Info.** Top processes sorted by CPU, color-coded: red ≥50%, yellow ≥20%, green below.
- **3 — Show Process Tree.** Full hierarchy via `pstree -p`.
- **4 — Search Process.** Prompts for a PID or any part of a command line, and lists the matches.
- **5 — Show Alerts.** Lists every process currently at or above the CPU/MEM threshold.
- **6 — Live Dashboard.** Launches `modules/dashboard.py` — see below.
- **7/8/9 — Kill / Suspend / Resume.** Prompts for a PID, then sends `SIGTERM` / `SIGSTOP` / `SIGCONT`.
- **10 — Export to CSV.** Writes the current process table to `process_snapshot_<timestamp>.csv` in the working directory.
- **11 — Credits.** Contributors, the GitHub repository link, and contact emails.
- **0 — Exit.** `q` works too.

The numbers changed in `v6.0.0`; the [release notes](../releases/v6.0.0.md) list the old and new ones.

## Command-line options

| Option | Action |
|--------|--------|
| `-g`, `--gui` | Open the Zenity GUI |
| `-d`, `--dashboard` | Open the Live Dashboard |
| `-s`, `--summary` | Print the system summary and exit |
| `-v`, `--version` | Print the version and exit |
| `-h`, `--help` | Print the options and exit |

## GUI mode

```bash
./monitor.sh --gui
```

A Zenity radiolist offers the same actions as the CLI menu, in the same order — with a few differences from the CLI:

- **Kill / Suspend / Resume pick a process from a list** instead of asking you to type a PID. "Resume" only lists processes that are currently suspended.
- **No color coding.** Zenity's text widget can't render ANSI colors, so GUI output is plain text — `PMM_HIGH_THRESHOLD` still controls what counts as an alert, but `PMM_MED_THRESHOLD` has no effect in GUI mode.
- **Every dialog shows the project icon** (`assets/icon.svg`) as its window icon.

### Getting around

Every action opens a dialog and returns you to the main menu when you're done:

- **Back** — in any sub-dialog (process pickers, the search prompt, Credits, and report views), returns to the main menu without doing anything.
- **Exit** — pick "Exit" from the menu, click the menu's **Exit** button, or just close the window with **X**.
- **"Credits" has a GitHub button for each contributor**, which opens their profile in your browser via `xdg-open` or `wslview`.

"Live Dashboard" opens the dashboard in a detected terminal emulator (`xterm`, `gnome-terminal`, `konsole`, or `xfce4-terminal` — install one if none is found).

## Live Dashboard

```bash
./monitor.sh --dashboard
```

```
Process Monitor - Live Dashboard
CPU  [####----------------]  21.4%                  ▁▁▂▂▃▂
MEM  [######--------------]  31.0%  4.7/15.3 GiB    ▃▃▃▃▃▃
Tasks: 212 total, 2 running, 1 suspended, 0 zombie   Load: 0.84 0.61 0.40
Filter: (none)   Sort: cpu   Showing: 212   Refresh: 2s
PID     PPID    STATE CMD                                      %MEM   %CPU
```

It refreshes every 2 seconds and uses the same colors as the CLI. The graphs beside CPU and MEM show recent readings, newest on the right.

| Key | Action |
|-----|--------|
| `Up` / `Down` | Select a process |
| `PgUp` / `PgDn` | Move one page |
| `Home` / `End` | First / last process |
| `g` | Go to a PID |
| `k` | Kill the selected process — asks first (`y` = yes, `f` = force) |
| `s` | Suspend the selected process |
| `r` | Resume the selected process |
| `/` | Search by command or PID (empty clears it) |
| `o` | Cycle sort order — CPU → MEM → PID |
| `Space` | Pause / continue refreshing |
| `e` | Export the current (filtered/sorted) view to CSV |
| `?` | Help |
| `q` | Quit |

- **Nothing is selected at first.** Press an arrow key, or `g` and a PID.
- **The selection follows the process**, even when the list reorders. If the process exits or is filtered out, the selection clears.
- **STATE** is the process state from `ps`. It starts with `R` for running, `S` for sleeping, `T` for suspended, and `Z` for zombie.
- **Force kill** sends `SIGKILL`, which the process can't handle or clean up after. Try a normal kill first.

## Configuring alert/color thresholds

`PMM_HIGH_THRESHOLD` (default `50`) controls what counts as an alert everywhere (CLI, GUI, dashboard) and shows red in the CLI and dashboard. `PMM_MED_THRESHOLD` (default `20`) controls the yellow cutoff in the CLI and dashboard only — the GUI never color-codes, so it has no effect there.

**One-off**, via environment variable (highest precedence):
```bash
PMM_HIGH_THRESHOLD=80 PMM_MED_THRESHOLD=40 ./monitor.sh
PMM_HIGH_THRESHOLD=80 ./monitor.sh --dashboard
```

**Persistent**, via config file (used when no environment variable is set):
```bash
mkdir -p ~/.config/process-monitor-manager
cp config/process-monitor-manager.example ~/.config/process-monitor-manager/config
```
Edit the copied file's `PMM_HIGH_THRESHOLD=`/`PMM_MED_THRESHOLD=` lines. Both the Bash modules and `dashboard.py` read it.

## Example: finding and stopping a runaway process

```bash
./monitor.sh --dashboard
```

The list is sorted by CPU, so the process is usually at the top. Press `Down` to select it, `k` to kill it, then `y` to confirm.

Or from the CLI menu:

```bash
./monitor.sh
# 5  → Show Alerts, note the PID of the offending process
# 7  → Kill Process, enter that PID
```

## Example: exporting a filtered snapshot

In the Live Dashboard, press `/` and search first, then `e`. The export contains only the processes that match the search. "Export to CSV" in the CLI and GUI always writes the full list.
