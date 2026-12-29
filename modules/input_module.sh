#!/bin/bash
# ==============================================================================
# CLI Menu Input Dispatch Module (modules/input_module.sh)
# @author: Muhammad Sufiyan Aasim (@SufiyanAasim) <sufiyanaasim@outlook.com>
# Responsibilities: Interactive menu loop and CLI command dispatching.
# ==============================================================================

handle_user_input() {
    case "$1" in
        1) show_system_summary ;;
        2) show_process_info ;;
        3) show_process_tree ;;
        4) search_process ;;
        5) show_alerts ;;
        6) launch_dashboard ;;
        7) kill_process ;;
        8) suspend_process ;;
        9) resume_process ;;
        10)
            local csv_file
            if csv_file=$(export_csv); then
                echo "Exported current process snapshot to $csv_file"
            else
                echo "Failed to export CSV — is the current directory writable?"
            fi
            ;;
        11) show_credits ;;
        0|q|Q) echo "Exiting..."; exit 0 ;;
        *) echo "Invalid option!" ;;
    esac
}
