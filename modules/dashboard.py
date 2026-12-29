#!/usr/bin/env python3
# ==============================================================================
# Live Curses TUI Dashboard (modules/dashboard.py)
# @author: Muhammad Sufiyan Aasim (@SufiyanAasim) <sufiyanaasim@outlook.com>
# Responsibilities: Auto-refreshing curses process view, row selection, system
# CPU/memory gauges with history, interactive sorting, search filtering, CSV
# export, color-coded CPU/MEM thresholds, and signal dispatch
# (kill/suspend/resume) with PID validation.
# ==============================================================================
"""Live process dashboard: auto-refreshing, searchable, color-coded by CPU/MEM."""

import collections
import curses
import datetime
import locale
import os
import subprocess
import time


def _config_file_path():
    config_home = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    return os.path.join(config_home, "process-monitor-manager", "config")


def _load_threshold(key, default):
    """Environment variable > config file (KEY=VALUE lines) > default."""
    env_value = os.environ.get(key)
    if env_value is not None:
        return float(env_value)

    path = _config_file_path()
    if os.path.isfile(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line.startswith(f"{key}="):
                    value = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if value:
                        return float(value)

    return float(default)


class Process:
    # Everything on a row except CMD, which stretches to fill the window.
    FIXED_WIDTH = 8 + 8 + 6 + 6 + 7
    MIN_CMD_WIDTH = 10

    def __init__(self, pid, ppid, cmd, mem, cpu, state=""):
        self.pid = pid
        self.ppid = ppid
        self.cmd = cmd
        self.mem = mem
        self.cpu = cpu
        self.state = state

    @classmethod
    def cmd_width(cls, width):
        return max(cls.MIN_CMD_WIDTH, width - cls.FIXED_WIDTH - 1)

    @classmethod
    def header(cls, width=80):
        cmd = cls.cmd_width(width)
        return f"{'PID':<8}{'PPID':<8}{'STATE':<6}{'CMD':<{cmd}}{'%MEM':>6}{'%CPU':>7}"

    def row(self, width=80):
        cmd = self.cmd_width(width)
        return (f"{self.pid:<8}{self.ppid:<8}{self.state:<6}"
                f"{self.cmd:<{cmd}.{cmd}}{self.mem:>6}{self.cpu:>7}")


class SystemStats:
    """System-wide CPU, memory, and load readings from /proc.

    Each reading is None when its /proc file is missing or unreadable, so the
    dashboard shows "n/a" instead of failing.
    """

    HISTORY = 60

    def __init__(self):
        self.cpu = None
        self.mem = None
        self.mem_used_gib = 0.0
        self.mem_total_gib = 0.0
        self.load = None
        self.cpu_history = collections.deque(maxlen=self.HISTORY)
        self.mem_history = collections.deque(maxlen=self.HISTORY)
        self._last_sample = None

    @staticmethod
    def parse_cpu(text):
        """Return (idle, total) ticks from the first line of /proc/stat."""
        fields = [int(v) for v in text.splitlines()[0].split()[1:9]]
        return fields[3] + fields[4], sum(fields)

    @staticmethod
    def parse_mem(text):
        """Return (used_kib, total_kib) from /proc/meminfo."""
        values = {}
        for line in text.splitlines():
            key, _, rest = line.partition(":")
            if key in ("MemTotal", "MemAvailable"):
                values[key] = int(rest.split()[0])
        return values["MemTotal"] - values["MemAvailable"], values["MemTotal"]

    @staticmethod
    def cpu_percent(before, after):
        """CPU use between two (idle, total) samples, or None if no time passed."""
        total = after[1] - before[1]
        if total <= 0:
            return None
        busy = total - (after[0] - before[0])
        # iowait can tick backwards, which would push this outside 0-100.
        return min(100.0, max(0.0, 100.0 * busy / total))

    def update(self):
        try:
            with open("/proc/stat") as f:
                sample = self.parse_cpu(f.read())
            if self._last_sample is not None:
                percent = self.cpu_percent(self._last_sample, sample)
                if percent is not None:
                    self.cpu = percent
                    self.cpu_history.append(percent)
            self._last_sample = sample
        except (OSError, ValueError, IndexError):
            self.cpu = None

        try:
            with open("/proc/meminfo") as f:
                used, total = self.parse_mem(f.read())
            self.mem = 100.0 * used / total
            self.mem_used_gib = used / 1024 ** 2
            self.mem_total_gib = total / 1024 ** 2
            self.mem_history.append(self.mem)
        except (OSError, ValueError, IndexError, KeyError, ZeroDivisionError):
            self.mem = None

        try:
            self.load = os.getloadavg()
        except OSError:
            self.load = None


def gauge(percent, width=20):
    """A fixed-width text bar, e.g. [#####---------------]."""
    filled = int(round(min(100.0, max(0.0, percent)) * width / 100.0))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


def sparkline(values, unicode_ok=True):
    """One character per value (0-100), taller for higher readings."""
    levels = "▁▂▃▄▅▆▇█" if unicode_ok else "_.:-=+*#"
    top = len(levels) - 1
    return "".join(levels[min(top, max(0, int(v * len(levels) / 100.0)))] for v in values)


class ProcessManager:
    def fetch(self):
        # ps cuts CMD to 27 characters unless it is given a width, which would
        # hide the rest from the search and the CSV export too.
        result = subprocess.run(
            ["ps", "-eo", "pid,ppid,stat,cmd:1024,%mem,%cpu", "--sort=-%cpu"],
            capture_output=True, text=True, errors="replace", check=True,
        )
        processes = []
        for line in result.stdout.strip().splitlines()[1:]:
            parts = line.split()
            if len(parts) < 6:
                continue
            # PID/PPID/STAT are always the first three tokens and %MEM/%CPU the
            # last two; CMD is everything in between and may contain spaces.
            pid, ppid, state = parts[:3]
            mem, cpu = parts[-2], parts[-1]
            cmd = " ".join(parts[3:-2])
            processes.append(Process(pid, ppid, cmd, mem, cpu, state))
        return processes

    def filter(self, processes, query):
        if not query:
            return processes
        query = query.lower()
        return [p for p in processes if query in p.cmd.lower() or query in p.pid]

    SORT_FIELDS = ("cpu", "mem", "pid")

    def sort(self, processes, field):
        if field == "pid":
            return sorted(processes, key=lambda p: int(p.pid) if p.pid.isdigit() else 0)
        if field == "mem":
            return sorted(processes, key=lambda p: float(p.mem or 0), reverse=True)
        return sorted(processes, key=lambda p: float(p.cpu or 0), reverse=True)

    def send_signal(self, pid, sig):
        try:
            subprocess.run(["kill", f"-{sig}", str(pid)], check=True,
                            capture_output=True, text=True)
            return True
        except subprocess.CalledProcessError:
            return False

    def export_csv(self, processes):
        """Write a CSV snapshot to the working directory.

        Returns the filename, or None if it couldn't be written — an
        unwritable directory must not take the whole dashboard down with it.
        """
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"process_snapshot_{timestamp}.csv"
        try:
            with open(filename, "w", newline="") as f:
                f.write("PID,PPID,CMD,%MEM,%CPU\n")
                for p in processes:
                    cmd = p.cmd.replace('"', '""')
                    f.write(f'{p.pid},{p.ppid},"{cmd}",{p.mem},{p.cpu}\n')
        except OSError:
            return None
        return filename


class Dashboard:
    REFRESH_SECONDS = 2
    HIGH_THRESHOLD = _load_threshold("PMM_HIGH_THRESHOLD", 50)
    MED_THRESHOLD = _load_threshold("PMM_MED_THRESHOLD", 20)

    # Title, CPU, memory, tasks, view settings, column header.
    TOP_ROWS = 6

    HINT = "Up/Down select   k kill   s suspend   r resume   / search   ? help   q quit"
    HELP = (
        "Live Dashboard - keys",
        "",
        "  Up / Down        Select a process",
        "  PgUp / PgDn      Move one page",
        "  Home / End       First / last process",
        "  g                Go to a PID",
        "",
        "  k                Kill the selected process (asks first)",
        "  s                Suspend the selected process",
        "  r                Resume the selected process",
        "",
        "  /                Search by name or PID (empty clears it)",
        "  o                Cycle sort order: CPU, MEM, PID",
        "  Space            Pause / continue refreshing",
        "  e                Export this view to CSV",
        "  ?                This help",
        "  q                Quit",
        "",
        "Press any key to go back.",
    )

    def __init__(self, manager, unicode_ok=False):
        self.manager = manager
        self.stats = SystemStats()
        self.unicode_ok = unicode_ok
        self.query = ""
        self.message = ""
        self.sort_field = "cpu"
        self.paused = False
        self.all_processes = []
        self.visible = []
        # The selection is a PID, not a row number: rows reorder on every
        # refresh, and a row number would silently point at another process.
        self.selected_pid = None
        self.offset = 0
        self.page = 1

    def color_for(self, cpu):
        try:
            value = float(cpu)
        except ValueError:
            value = 0.0
        if value >= self.HIGH_THRESHOLD:
            return curses.color_pair(1)
        if value >= self.MED_THRESHOLD:
            return curses.color_pair(2)
        return curses.color_pair(3)

    # --- data -------------------------------------------------------------

    def refresh(self):
        self.stats.update()
        self.all_processes = self.manager.fetch()
        self.apply_view()

    def apply_view(self):
        """Re-filter and re-sort what was last fetched."""
        self.visible = self.manager.sort(
            self.manager.filter(self.all_processes, self.query), self.sort_field)
        if self.selected_pid is not None and self.selected_index() is None:
            # Drop the selection rather than sliding it to a neighbour, so a
            # keypress can never hit a process the user didn't pick.
            self.message = f"PID {self.selected_pid} is no longer in this view"
            self.selected_pid = None

    # --- selection --------------------------------------------------------

    def selected_index(self):
        for i, proc in enumerate(self.visible):
            if proc.pid == self.selected_pid:
                return i
        return None

    def selected(self):
        index = self.selected_index()
        return None if index is None else self.visible[index]

    def select_index(self, index):
        if not self.visible:
            self.selected_pid = None
            return
        index = min(len(self.visible) - 1, max(0, index))
        self.selected_pid = self.visible[index].pid
        self.message = ""

    def move(self, delta):
        index = self.selected_index()
        # The first press selects the top row on screen instead of skipping it.
        self.select_index(self.offset if index is None else index + delta)

    def go_to(self, pid):
        if any(p.pid == pid for p in self.visible):
            self.selected_pid = pid
            self.message = ""
        else:
            self.message = f"PID {pid or '(none)'} is not in this view"

    def _scroll_to_selection(self, rows):
        self.page = max(1, rows)
        index = self.selected_index()
        if index is not None:
            if index < self.offset:
                self.offset = index
            elif index >= self.offset + self.page:
                self.offset = index - self.page + 1
        self.offset = min(self.offset, max(0, len(self.visible) - self.page))

    # --- signals ----------------------------------------------------------

    def _validate_pid(self, pid):
        if not pid or not pid.isdigit():
            return False, f"Invalid PID: '{pid}' (must be a positive number)"
        if pid in (str(os.getpid()), str(os.getppid())):
            return False, f"Refusing to signal PID {pid} - that's this dashboard's own process"
        return True, ""

    def _apply_signal(self, pid, sig, verb, done):
        valid, error = self._validate_pid(pid)
        if not valid:
            return error
        if self.manager.send_signal(pid, sig):
            return f"{done} {pid}"
        return f"Failed to {verb} {pid}"

    def signal_selected(self, stdscr, sig, verb, done):
        proc = self.selected()
        if proc is None:
            self.message = "Select a process first: use Up/Down, or g to go to a PID"
            return
        valid, error = self._validate_pid(proc.pid)
        if not valid:
            self.message = error
            return
        if sig == "TERM":
            answer = self.ask(stdscr, f"Kill {proc.pid} ({proc.cmd[:30]})?  "
                                      "y = yes   f = force   any other key = no")
            if answer == ord("f"):
                sig, done = "KILL", "Force killed"
            elif answer != ord("y"):
                self.message = "Kill cancelled"
                return
        result = self._apply_signal(proc.pid, sig, verb, done)
        if sig in ("TERM", "KILL"):
            self.selected_pid = None
        # Show the new state now, even while paused.
        self.all_processes = self.manager.fetch()
        self.apply_view()
        self.message = result

    # --- drawing ----------------------------------------------------------

    @staticmethod
    def _addstr(stdscr, y, x, text, attr=0):
        """Write text clipped to the window's *current* size.

        Deliberately re-reads getmaxyx() on every call rather than trusting
        curses.LINES/curses.COLS: those are captured at initscr and go stale
        the moment the terminal is resized, so writing rows based on them
        lands past the new last row and raises curses.error — killing the
        whole dashboard. The try/except is a backstop for the same reason,
        and also covers command lines the terminal's encoding can't show.
        """
        height, width = stdscr.getmaxyx()
        if y < 0 or y >= height or x < 0 or x >= width:
            return
        clipped = text[:max(0, width - x - 1)]
        if not clipped:
            return
        try:
            stdscr.addstr(y, x, clipped, attr)
        except (curses.error, UnicodeEncodeError, ValueError):
            pass

    def _bottom_line(self, stdscr, text):
        height, width = stdscr.getmaxyx()
        self._addstr(stdscr, height - 1, 0, " " * width)
        self._addstr(stdscr, height - 1, 0, text, curses.A_BOLD)
        stdscr.refresh()

    def prompt(self, stdscr, label):
        # Wait for as long as the user needs. The main loop's refresh timeout
        # also applies to getstr(), which gives up on the whole line when it
        # expires — and the rest of the typing then runs as shortcut keys.
        stdscr.timeout(-1)
        curses.echo()
        try:
            self._bottom_line(stdscr, label)
            height, _ = stdscr.getmaxyx()
            return stdscr.getstr(height - 1, len(label)).decode("utf-8", "replace").strip()
        except curses.error:
            return ""
        finally:
            # Leaving echo on would corrupt every later keypress.
            curses.noecho()

    def ask(self, stdscr, question):
        """Show a question on the bottom line and return the key pressed."""
        stdscr.timeout(-1)
        while True:
            self._bottom_line(stdscr, question)
            key = stdscr.getch()
            if key != curses.KEY_RESIZE:
                return key

    def show_help(self, stdscr):
        stdscr.timeout(-1)
        while True:
            stdscr.erase()
            for i, line in enumerate(self.HELP):
                self._addstr(stdscr, i, 0, line, curses.A_BOLD if i == 0 else 0)
            stdscr.refresh()
            if stdscr.getch() != curses.KEY_RESIZE:
                return

    def _draw_gauge(self, stdscr, y, label, percent, detail, history):
        if percent is None:
            self._addstr(stdscr, y, 0, f"{label}  n/a")
            return
        text = f"{label}  {gauge(percent)} {percent:5.1f}%  {detail:<16}"
        self._addstr(stdscr, y, 0, text, self.color_for(percent))
        _, width = stdscr.getmaxyx()
        room = max(0, width - len(text) - 2)
        recent = list(history)[-room:] if room else []
        self._addstr(stdscr, y, len(text), sparkline(recent, self.unicode_ok),
                     self.color_for(percent))

    def draw(self, stdscr, processes):
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        stats = self.stats

        self._addstr(stdscr, 0, 0, "Process Monitor - Live Dashboard"
                     + ("   [PAUSED]" if self.paused else ""), curses.A_BOLD)
        self._draw_gauge(stdscr, 1, "CPU", stats.cpu, "", stats.cpu_history)
        self._draw_gauge(stdscr, 2, "MEM", stats.mem,
                         f"{stats.mem_used_gib:.1f}/{stats.mem_total_gib:.1f} GiB",
                         stats.mem_history)

        states = [p.state[:1] for p in self.all_processes]
        load = " ".join(f"{v:.2f}" for v in stats.load) if stats.load else "n/a"
        self._addstr(stdscr, 3, 0,
                     f"Tasks: {len(states)} total, {states.count('R')} running, "
                     f"{states.count('T')} suspended, {states.count('Z')} zombie   Load: {load}")
        self._addstr(stdscr, 4, 0,
                     f"Filter: {self.query or '(none)'}   Sort: {self.sort_field}   "
                     f"Showing: {len(processes)}   Refresh: {self.REFRESH_SECONDS}s")
        self._addstr(stdscr, 5, 0, Process.header(width), curses.A_UNDERLINE)

        # max(0, ...) matters: a terminal shorter than the header would
        # otherwise make this negative, and a negative slice end silently drops
        # rows from the end instead of showing none.
        rows = max(0, height - self.TOP_ROWS - 1)
        self._scroll_to_selection(rows)
        for i, proc in enumerate(processes[self.offset:self.offset + rows]):
            attr = self.color_for(proc.cpu)
            if proc.pid == self.selected_pid:
                attr |= curses.A_REVERSE
            self._addstr(stdscr, self.TOP_ROWS + i, 0, proc.row(width), attr)

        self._addstr(stdscr, height - 1, 0, self.message or self.HINT,
                     curses.A_BOLD if self.message else curses.A_DIM)
        stdscr.refresh()

    # --- input ------------------------------------------------------------

    def handle_key(self, stdscr, key):
        """Act on one keypress. Returns False when the user quits."""
        if key == ord("q"):
            return False
        if key == curses.KEY_UP:
            self.move(-1)
        elif key == curses.KEY_DOWN:
            self.move(1)
        elif key == curses.KEY_PPAGE:
            self.move(-self.page)
        elif key == curses.KEY_NPAGE:
            self.move(self.page)
        elif key == curses.KEY_HOME:
            self.select_index(0)
        elif key == curses.KEY_END:
            self.select_index(len(self.visible) - 1)
        elif key == ord("g"):
            self.go_to(self.prompt(stdscr, "Go to PID: "))
        elif key == ord("/"):
            self.query = self.prompt(stdscr, "Search: ")
            self.message = ""
            self.offset = 0
            self.apply_view()
        elif key == ord("o"):
            fields = ProcessManager.SORT_FIELDS
            self.sort_field = fields[(fields.index(self.sort_field) + 1) % len(fields)]
            self.message = f"Sorting by {self.sort_field}"
            self.apply_view()
        elif key == ord(" "):
            self.paused = not self.paused
            self.message = "Paused - press Space to continue" if self.paused else ""
        elif key == ord("e"):
            filename = self.manager.export_csv(self.visible)
            self.message = (f"Exported to {filename}" if filename
                            else "Export failed - working directory is not writable")
        elif key == ord("k"):
            self.signal_selected(stdscr, "TERM", "kill", "Killed")
        elif key == ord("s"):
            self.signal_selected(stdscr, "STOP", "suspend", "Suspended")
        elif key == ord("r"):
            self.signal_selected(stdscr, "CONT", "resume", "Resumed")
        elif key == ord("?"):
            self.show_help(stdscr)
        return True

    def run(self, stdscr):
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_RED, -1)
        curses.init_pair(2, curses.COLOR_YELLOW, -1)
        curses.init_pair(3, curses.COLOR_GREEN, -1)

        # Refresh on a clock, not on every keypress: moving the selection must
        # not re-run ps, and CPU use needs a steady interval to be meaningful.
        next_refresh = time.monotonic()
        running = True
        while running:
            if not self.paused and time.monotonic() >= next_refresh:
                self.refresh()
                next_refresh = time.monotonic() + self.REFRESH_SECONDS
            self.draw(stdscr, self.visible)

            if self.paused:
                stdscr.timeout(-1)
            else:
                stdscr.timeout(max(1, int((next_refresh - time.monotonic()) * 1000)))
            running = self.handle_key(stdscr, stdscr.getch())


def main():
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    unicode_ok = "UTF" in locale.getpreferredencoding(False).upper()
    dashboard = Dashboard(ProcessManager(), unicode_ok)
    try:
        curses.wrapper(dashboard.run)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
