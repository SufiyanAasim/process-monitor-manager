#!/bin/bash
# ==============================================================================
# Process Monitoring & Reporting Module (modules/monitor_module.sh)
# @author: Muhammad Sufiyan Aasim (@SufiyanAasim) <sufiyanaasim@outlook.com>
# Responsibilities: System summary, process inspection, searching, alerting, tree
# views, CSV export, and threshold-based CPU/MEM colorization.
# ==============================================================================

# The one place the version lives in code. tests/smoke_test.sh checks that the
# README, CHANGELOG, and release notes agree with it.
# shellcheck disable=SC2034  # used by monitor.sh, which sources this file
readonly PMM_VERSION="6.0.0" PMM_CODENAME="Arc"

# Config file precedence: explicit environment variable > config file > default.
# Capture any env vars the caller already set before the config file can touch them.
_ENV_PMM_HIGH_THRESHOLD="${PMM_HIGH_THRESHOLD:-}"
_ENV_PMM_MED_THRESHOLD="${PMM_MED_THRESHOLD:-}"

readonly PMM_CONFIG_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/process-monitor-manager/config"
if [[ -f "$PMM_CONFIG_FILE" ]]; then
    # shellcheck disable=SC1090
    source "$PMM_CONFIG_FILE"
fi

[[ -n "$_ENV_PMM_HIGH_THRESHOLD" ]] && PMM_HIGH_THRESHOLD="$_ENV_PMM_HIGH_THRESHOLD"
[[ -n "$_ENV_PMM_MED_THRESHOLD" ]] && PMM_MED_THRESHOLD="$_ENV_PMM_MED_THRESHOLD"

readonly HIGH_THRESHOLD="${PMM_HIGH_THRESHOLD:-50}"
readonly MED_THRESHOLD="${PMM_MED_THRESHOLD:-20}"

readonly COLOR_RED=$'\033[1;31m'
readonly COLOR_YELLOW=$'\033[1;33m'
readonly COLOR_GREEN=$'\033[0;32m'
readonly COLOR_RESET=$'\033[0m'

# Colors a ps output line by its %CPU value (last whitespace-separated field)
colorize_line() {
    local line="$1"
    local cpu
    cpu=$(awk '{print $NF}' <<< "$line")
    cpu=${cpu%%.*}
    cpu=${cpu//[^0-9]/}
    cpu=${cpu:-0}

    if (( cpu >= HIGH_THRESHOLD )); then
        printf '%s%s%s\n' "$COLOR_RED" "$line" "$COLOR_RESET"
    elif (( cpu >= MED_THRESHOLD )); then
        printf '%s%s%s\n' "$COLOR_YELLOW" "$line" "$COLOR_RESET"
    else
        printf '%s%s%s\n' "$COLOR_GREEN" "$line" "$COLOR_RESET"
    fi
}

# Prints "<idle> <total>" CPU ticks since boot.
_cpu_ticks() {
    awk '/^cpu /{ for (i = 2; i <= 9; i++) total += $i; printf "%.0f %.0f\n", $5 + $6, total; exit }' /proc/stat
}

# System-wide CPU use in percent. The counters only ever grow, so this takes
# two readings half a second apart and compares them.
cpu_usage() {
    local idle1 total1 idle2 total2
    read -r idle1 total1 < <(_cpu_ticks)
    sleep 0.5
    read -r idle2 total2 < <(_cpu_ticks)
    LC_ALL=C awk -v idle="$((idle2 - idle1))" -v total="$((total2 - total1))" 'BEGIN {
        used = (total > 0 ? 100 * (total - idle) / total : 0)
        if (used < 0) used = 0
        if (used > 100) used = 100
        printf "%.1f\n", used
    }'
}

# Draws a 20-character bar for a percentage, e.g. [#####---------------]
usage_bar() {
    LC_ALL=C awk -v pct="$1" 'BEGIN {
        filled = int(pct / 5 + 0.5)
        if (filled < 0) filled = 0
        if (filled > 20) filled = 20
        for (i = 1; i <= 20; i++) bar = bar (i <= filled ? "#" : "-")
        print "[" bar "]"
    }'
}

# Prints "<used GiB> <total GiB> <percent>" for "Mem" or "Swap".
_memory_usage() {
    LC_ALL=C awk -v kind="$1" '
        { value[$1] = $2 }
        END {
            total = value[kind "Total:"]
            free = (kind == "Mem" ? value["MemAvailable:"] : value["SwapFree:"])
            used = total - free
            printf "%.1f %.1f %.1f\n", used / 1048576, total / 1048576, (total > 0 ? 100 * used / total : 0)
        }' /proc/meminfo
}

# Plain-text system overview, shared by the CLI and the GUI. Each usage line
# ends in its percentage so the CLI can pass it through colorize_line.
system_summary() {
    local cpu used total pct load
    cpu=$(cpu_usage)
    printf 'CPU      %s %s%%\n' "$(usage_bar "$cpu")" "$cpu"

    read -r used total pct < <(_memory_usage Mem)
    printf 'Memory   %s %s of %s GiB  %s%%\n' "$(usage_bar "$pct")" "$used" "$total" "$pct"

    read -r used total pct < <(_memory_usage Swap)
    if [[ "$total" == "0.0" ]]; then
        echo "Swap     none"
    else
        printf 'Swap     %s %s of %s GiB  %s%%\n' "$(usage_bar "$pct")" "$used" "$total" "$pct"
    fi

    load=$(cut -d' ' -f1-3 /proc/loadavg)
    echo "Load     $load ($(nproc) cores)"
    echo "Uptime   $(uptime -p | sed 's/^up //')"
    ps -eo stat --no-headers | awk '
        /^R/ { running++ } /^T/ { stopped++ } /^Z/ { zombie++ }
        END { printf "Tasks    %d total, %d running, %d suspended, %d zombie\n", NR, running, stopped, zombie }'
    ps -eo pid,%cpu,comm --sort=-%cpu --no-headers | awk 'NR == 1 { pid = $1; pct = $2; $1 = $2 = ""; sub(/^ +/, ""); printf "Top CPU  %s (PID %s, %s%%)\n", $0, pid, pct }'
    ps -eo pid,%mem,comm --sort=-%mem --no-headers | awk 'NR == 1 { pid = $1; pct = $2; $1 = $2 = ""; sub(/^ +/, ""); printf "Top MEM  %s (PID %s, %s%%)\n", $0, pid, pct }'
}

show_system_summary() {
    echo -e "\nSystem Summary:"
    system_summary | while IFS= read -r line; do
        if [[ "$line" == *"["*"]"*"%" ]]; then
            colorize_line "$line"
        else
            echo "$line"
        fi
    done
}

show_process_info() {
    echo -e "\nPID\tPPID\tCMD\t\t%MEM\t%CPU"
    ps -eo pid,ppid,cmd,%mem,%cpu --sort=-%cpu | tail -n +2 | head -15 | while IFS= read -r line; do
        colorize_line "$line"
    done
}

show_process_tree() {
    echo -e "\nProcess Hierarchy (Tree View):"
    pstree -p
}

# Prints the process table rows whose command line or PID contains $1.
# Matches against "args" as the last column because ps only prints the full
# command line there; anywhere else it is cut to 27 characters.
find_processes() {
    local pids
    # shellcheck disable=SC2009  # pgrep can't match a literal, non-regex string
    pids=$(ps -eo pid,args --no-headers | grep -iF -- "$1" | awk '{ print $1 }' | paste -sd, -)
    [[ -n "$pids" ]] || return 1
    ps -o pid,ppid,cmd,%mem,%cpu --sort=-%cpu --no-headers -p "$pids"
}

search_process() {
    read -rp "Enter process name or PID to search: " query
    if [[ -z "$query" ]]; then
        echo "Search query cannot be empty."
        return
    fi

    local matches
    matches=$(find_processes "$query")

    if [[ -z "$matches" ]]; then
        echo "No matching processes found for '$query'."
        return
    fi

    echo -e "\nPID\tPPID\tCMD\t\t%MEM\t%CPU"
    while IFS= read -r line; do
        colorize_line "$line"
    done <<< "$matches"
}

show_alerts() {
    local alerts
    alerts=$(ps -eo pid,ppid,cmd,%mem,%cpu --sort=-%cpu | tail -n +2 | awk -v t="$HIGH_THRESHOLD" '$(NF)+0 >= t || $(NF-1)+0 >= t')

    if [[ -z "$alerts" ]]; then
        echo -e "\nNo processes currently exceed the ${HIGH_THRESHOLD}% CPU/MEM threshold."
        return
    fi

    echo -e "\nProcesses above ${HIGH_THRESHOLD}% CPU or MEM:"
    echo -e "PID\tPPID\tCMD\t\t%MEM\t%CPU"
    while IFS= read -r line; do
        colorize_line "$line"
    done <<< "$alerts"
}

# Writes a CSV snapshot of the current process list to the current directory.
# On success prints the filename and returns 0; on failure (an unwritable
# directory, most likely) prints nothing and returns 1 — callers must check,
# or they'll report success for a file that was never written.
# Only the filename is printed so both the CLI and the GUI can word their own
# message around it.
export_csv() {
    local outfile
    outfile="process_snapshot_$(date +%Y%m%d_%H%M%S).csv"

    # Deliberately an if/else rather than `if ! { ... } > "$outfile"`: when the
    # redirection itself fails, bash returns 1 for the whole construct and the
    # `!` does not invert it, so the negated form silently never fires.
    if {
        echo "PID,PPID,CMD,%MEM,%CPU"
        ps -eo pid,ppid,cmd:1024,%mem,%cpu --sort=-%cpu | tail -n +2 | awk '{
            cmd = ""
            for (i = 3; i <= NF - 2; i++) cmd = cmd (i > 3 ? " " : "") $i
            gsub(/"/, "\"\"", cmd)
            printf "%s,%s,\"%s\",%s,%s\n", $1, $2, cmd, $(NF - 1), $NF
        }'
    } 2>/dev/null > "$outfile"; then
        echo "$outfile"
    else
        rm -f "$outfile" 2>/dev/null
        return 1
    fi
}

show_credits() {
    echo ""
    echo "============================"
    echo " Process Monitor & Manager "
    echo "============================"
    echo ""
    echo "Muhammad Sufiyan Aasim - Author & Maintainer"
    echo "  GitHub:  https://github.com/SufiyanAasim"
    echo "  Contact: sufiyanaasim@outlook.com"
    echo ""
    echo "Muhammad Taha Siddiqui - Contributor (process control)"
    echo "  GitHub:  https://github.com/13eeCoder"
    echo "  Contact: tahasiddiqui2100@gmail.com"
    echo ""
    echo "Repository: https://github.com/SufiyanAasim/process-monitor-manager"
}

launch_dashboard() {
    if ! command -v python3 &>/dev/null; then
        echo "python3 is required for the live dashboard. Install it with: sudo apt install python3"
        return
    fi
    python3 "$(dirname "${BASH_SOURCE[0]}")/dashboard.py"
}
