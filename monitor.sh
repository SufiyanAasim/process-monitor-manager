#!/bin/bash
# ==============================================================================
# Process Monitor & Manager — CLI Entry Point (monitor.sh)
# @author: Muhammad Sufiyan Aasim (@SufiyanAasim) <sufiyanaasim@outlook.com>
# Responsibilities: Command-line options, CLI menu, and module sourcing.
# ==============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

source "$SCRIPT_DIR/modules/monitor_module.sh"
source "$SCRIPT_DIR/modules/manage_module.sh"
source "$SCRIPT_DIR/modules/input_module.sh"

show_usage() {
    cat <<USAGE
Process Monitor & Manager v$PMM_VERSION

Usage: $(basename "$0") [option]

  (no option)       Open the CLI menu
  -g, --gui         Open the Zenity GUI
  -d, --dashboard   Open the Live Dashboard
  -s, --summary     Print the system summary and exit
  -v, --version     Print the version and exit
  -h, --help        Print this help and exit
USAGE
}

case "${1:-}" in
    "") ;;
    -g|--gui)
        echo "Launching GUI mode..."
        bash "$SCRIPT_DIR/monitor_gui.sh"
        exit 0
        ;;
    -d|--dashboard) launch_dashboard; exit ;;
    -s|--summary) system_summary; exit ;;
    -v|--version) echo "Process Monitor & Manager v$PMM_VERSION ($PMM_CODENAME)"; exit 0 ;;
    -h|--help) show_usage; exit 0 ;;
    *)
        echo "Unknown option: $1" >&2
        show_usage >&2
        exit 2
        ;;
esac

# CLI Menu Function
# Exit is 0 so that adding an option never moves it again.
show_menu() {
    echo ""
    echo "=============================="
    echo "  Process Monitor & Manager"
    echo "=============================="
    echo "  Inspect"
    echo "    1. System Summary"
    echo "    2. Show Process Info"
    echo "    3. Show Process Tree"
    echo "    4. Search Process"
    echo "    5. Show Alerts (High CPU/MEM)"
    echo "    6. Live Dashboard"
    echo "  Control"
    echo "    7. Kill Process"
    echo "    8. Suspend Process"
    echo "    9. Resume Process"
    echo "  More"
    echo "   10. Export to CSV"
    echo "   11. Credits"
    echo "    0. Exit"
    echo "=============================="
}

# Main Loop
while true; do
    show_menu
    if ! read -rp "Enter your choice: " choice; then
        echo ""
        echo "Exiting..."
        exit 0
    fi
    handle_user_input "$choice"
done
