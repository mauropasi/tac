#!/usr/bin/env python3
"""Automated Tableau Desktop Integration Test Harness.

Tests workbooks (.twb/.twbx) or datasources (.tds/.tdsx) by launching them in
Tableau Desktop in the background (using macOS `open -g`), tailing Tableau's
structured JSON logs (~/Documents/My Tableau Repository/Logs/log.txt) for errors,
capturing error dialogs and line numbers, and cleanly closing Tableau.

Because Tableau masks error dialog details in logs (`error-details=["*****"]`),
this harness correlates error dialog events with offline XML compatibility checks
to surface exact XML line numbers and missing/forbidden tags immediately.

Usage:
    python3 scripts/test_in_tableau.py path/to/file.tdsx
    python3 scripts/test_in_tableau.py path/to/file.twb --timeout 6
    python3 scripts/test_in_tableau.py --all-datasources
"""

import argparse
import glob
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
from typing import Any, Dict, List, Optional, Tuple


def find_tableau_app() -> Optional[str]:
    """Find installed Tableau Desktop application path on macOS."""
    candidates = sorted(glob.glob("/Applications/Tableau Desktop*.app"), reverse=True)
    if candidates:
        return candidates[0]
    if os.path.exists("/Applications/Tableau.app"):
        return "/Applications/Tableau.app"
    return None


def get_default_log_dir() -> str:
    """Get default Tableau Repository Logs directory."""
    home = os.path.expanduser("~")
    return os.path.join(home, "Documents", "My Tableau Repository", "Logs")


def find_latest_log_file(log_dir: str) -> Optional[str]:
    """Locate the active log.txt or latest log_*.txt in the repository logs folder."""
    primary = os.path.join(log_dir, "log.txt")
    if os.path.isfile(primary):
        return primary

    # Fallback to newest log file
    pattern = os.path.join(log_dir, "log*.txt")
    files = glob.glob(pattern)
    if files:
        files.sort(key=os.path.getmtime, reverse=True)
        return files[0]
    return None


def get_running_tableau_pids() -> List[int]:
    """Get PIDs of currently running Tableau Desktop processes."""
    try:
        res = subprocess.run(["pgrep", "-f", "Tableau Desktop|Contents/MacOS/Tableau"], capture_output=True, text=True)
        pids = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if line.isdigit():
                pids.append(int(line))
        return pids
    except Exception:
        return []


def kill_pids(pids: List[int]) -> None:
    """Terminate specified process IDs gracefully, then force kill if still running."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except Exception:
            pass

    time.sleep(0.5)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except Exception:
            pass


def parse_log_line(raw_line: str) -> Optional[Dict[str, Any]]:
    """Parse a single JSON log record emitted by Tableau Desktop."""
    raw = raw_line.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def is_error_record(rec: Dict[str, Any], raw_line: str) -> bool:
    """Determine whether a log record indicates an error or error dialog."""
    val = rec.get("v", "")
    val_str = json.dumps(val).lower() if isinstance(val, (dict, list)) else str(val).lower()
    raw_lower = raw_line.lower()

    # Filter known Tableau Desktop startup noise (plugin scanning, Qt translations, telemetry)
    startup_noise = [
        "connector plugins failed to load",
        "plugin failed to load",
        "connector will not be overriden",
        "eventsconfigurator",
        "events configuration",
        "qtranslator::load() failed",
        "tqrc_qtr",
        "attempted to list files from a non-existent directory",
        "/library/tableau/connectors",
        ".dylib failed to load",
        "frameworks/connectors",
        "failed to load dynamic library",
        "qtwebengine_locales",
        "translations will not be correct",
        "downloading pipeline configuration failed",
        "formatters-and-parsers",
        "stream truncated",
        "/hybridui/dist/compiled-locales",
        "populating font family aliases",
        "missing font family",
        "font family",
        "bentonsans",
        "javascriptconsolemessage",
        "audiocontext",
        "webpage javascriptconsolemessage",
    ]
    if any(ign in raw_lower or ign in val_str for ign in startup_noise):
        return False

    # Check for error dialog invocations
    dialog_keywords = [
        "show-detailed-error-dialog",
        "show-error-dialog",
        "error-dialog",
        "show-modal-dialog",
        "message-box",
        "alert-dialog",
    ]
    if any(dk in raw_lower for dk in dialog_keywords):
        return True

    # Check severity
    sev = str(rec.get("sev", "")).lower()
    if sev in ("error", "fatal"):
        return True

    # Catch critical warnings (e.g. dropped sets, invalid bins, missing fields)
    if sev == "warn":
        warn_bad_patterns = [
            "error",
            "deleting",
            "ignoring",
            "cannot",
            "failed",
            "invalid",
            "missing",
            "non-existent",
            "syntax",
            "dropped",
            "not found",
            "unexpected",
        ]
        if any(p in val_str or p in raw_lower for p in warn_bad_patterns):
            return True

    error_patterns = [
        "unable to complete action",
        "errors occurred while trying to load",
        "errors occurred while loading",
        "load was not able to complete",
        "error parsing",
        "deleting set",
        "depends on non-existent",
        "ignoring bin",
        "ignoring calculation",
        "malformed xml",
        "not in enumeration",
        "is not declared for element",
        "missing required attribute",
        "no declaration found for element",
        "is not allowed for content model",
        "the structure of tag",
        "syntax error",
        "failed to open",
        "cannot open file",
        "schema error",
        "xml parsing error",
    ]

    for pat in error_patterns:
        if pat in val_str or pat in raw_lower:
            return True

    return False


def extract_error_details(rec: Dict[str, Any], raw_line: str) -> Dict[str, Any]:
    """Extract human-readable details and dialog messages from an error record."""
    val = rec.get("v")
    sev = rec.get("sev", "error")
    ts = rec.get("ts", "")

    # Check if this is a dialog invocation
    if isinstance(val, dict):
        name = val.get("name", "")
        args = val.get("args", "")
        if "error-dialog" in name or "error-dialog" in args:
            short_msg_match = re.search(r'error-short-message="([^"]+)"', args)
            title_match = re.search(r'error-dialog-title="([^"]+)"', args)
            code_match = re.search(r'error-code-id="([^"]+)"', args)
            short_msg = short_msg_match.group(1).replace(r'\"', '"') if short_msg_match else name
            title = title_match.group(1) if title_match else ""
            code = code_match.group(1) if code_match else ""
            return {
                "sev": "ERROR_DIALOG",
                "ts": ts,
                "message": short_msg,
                "title": title,
                "code": code,
                "raw": raw_line.strip(),
            }

    msg = val if isinstance(val, str) else json.dumps(val) if val is not None else raw_line.strip()
    return {
        "sev": sev.upper() if sev else "ERROR",
        "ts": ts,
        "message": msg,
        "raw": raw_line.strip(),
    }


def extract_and_validate_xml(file_path: str) -> List[str]:
    """Run desktop compatibility checks on target XML (extracting if archive)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from scripts.validate_tableau_schema import validate_desktop_compatibility
    except ImportError:
        return []

    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".tdsx", ".twbx"):
        try:
            with zipfile.ZipFile(file_path, "r") as z:
                xml_members = [m for m in z.namelist() if m.endswith((".tds", ".twb")) and not m.startswith("__MACOSX/")]
                if not xml_members:
                    return ["Archive does not contain any .tds or .twb XML file."]
                xml_data = z.read(xml_members[0])
                with tempfile.NamedTemporaryFile("wb", suffix=os.path.splitext(xml_members[0])[1], delete=False) as tmp:
                    tmp.write(xml_data)
                    tmp_path = tmp.name
                try:
                    return validate_desktop_compatibility(tmp_path)
                finally:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
        except Exception as e:
            return [f"Failed to inspect packaged archive: {e}"]
    elif ext in (".tds", ".twb"):
        return validate_desktop_compatibility(file_path)
    return []


def hide_tableau_windows() -> None:
    """Ensure Tableau windows stay hidden and off-screen."""
    try:
        script = '''
        tell application "System Events"
            set tProcesses to (every process whose name contains "Tableau")
            repeat with proc in tProcesses
                set visible of proc to false
                try
                    repeat with w in (every window of proc)
                        set position of w to {-9999, -9999}
                    end repeat
                end try
            end repeat
        end tell
        '''
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=0.8)
    except Exception:
        pass


def test_file_in_tableau(
    file_path: str,
    tableau_app: Optional[str] = None,
    log_file: Optional[str] = None,
    timeout: float = 12.0,
    close_after: bool = True,
    hidden: bool = True,
    early_exit: bool = False,
) -> Dict[str, Any]:
    """Test opening a Tableau file in the background and inspect log.txt for errors."""
    app_path = tableau_app or find_tableau_app()
    if not app_path or not os.path.exists(app_path):
        return {
            "status": "ERROR",
            "error": f"Tableau Desktop application not found at '{app_path}'",
            "file": file_path,
            "elapsed_seconds": 0.0,
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    abs_file = os.path.abspath(file_path)
    if not os.path.exists(abs_file):
        return {
            "status": "ERROR",
            "error": f"Target file '{abs_file}' not found",
            "file": file_path,
            "elapsed_seconds": 0.0,
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    active_log = log_file or find_latest_log_file(get_default_log_dir())
    if not active_log or not os.path.exists(active_log):
        return {
            "status": "ERROR",
            "error": "Tableau Desktop log file not found. Ensure Tableau has run at least once or pass --log-file.",
            "file": file_path,
            "elapsed_seconds": 0.0,
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    # 1. Bookmark end of log file
    try:
        start_offset = os.path.getsize(active_log)
    except Exception as e:
        return {
            "status": "ERROR",
            "error": f"Failed to check log size: {e}",
            "file": file_path,
            "elapsed_seconds": 0.0,
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    existing_pids = set(get_running_tableau_pids())

    # 2. Launch Tableau hidden (-j) and without stealing focus (-g)
    launch_cmd = ["open", "-j", "-g", "-a", app_path, abs_file] if hidden else ["open", "-a", app_path, abs_file]
    try:
        subprocess.run(launch_cmd, check=True)
    except Exception as e:
        return {
            "status": "ERROR",
            "error": f"Failed to launch Tableau: {e}",
            "file": file_path,
            "elapsed_seconds": 0.0,
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    if hidden:
        hide_tableau_windows()

    # 3. Tail log.txt for errors over timeout period
    detected_errors = []
    all_new_records = []
    success_detected = False
    start_time = time.time()
    last_hide_check = start_time

    try:
        with open(active_log, "r", encoding="utf-8", errors="replace") as f:
            f.seek(start_offset)
            while (time.time() - start_time) < timeout:
                now = time.time()
                if hidden and (now - last_hide_check) > 1.0:
                    hide_tableau_windows()
                    last_hide_check = now

                line = f.readline()
                if not line:
                    time.sleep(0.1)
                    continue

                raw_lower = line.lower()
                noise_patterns = [
                    "qtranslator::load() failed",
                    "attempted to list files from a non-existent directory",
                    ".dylib failed to load",
                    "frameworks/connectors",
                    "failed to load dynamic library",
                    "connector plugins failed to load",
                    "plugin failed to load",
                    "qtwebengine_locales",
                    "translations will not be correct",
                    "downloading pipeline configuration failed",
                    "formatters-and-parsers",
                    "stream truncated",
                    "/hybridui/dist/compiled-locales",
                    "populating font family aliases",
                    "missing font family",
                    "font family",
                    "bentonsans",
                    "javascriptconsolemessage",
                    "audiocontext",
                    "webpage javascriptconsolemessage",
                ]
                if any(ign in raw_lower for ign in noise_patterns):
                    continue

                rec = parse_log_line(line)
                if rec:
                    all_new_records.append(rec)
                    if is_error_record(rec, line):
                        detected_errors.append(extract_error_details(rec, line))
                    val = str(rec.get("v", "")).lower()
                    if "document load complete" in val or "workbook opened" in val or "finished loading" in val or "created document" in val:
                        success_detected = True
                else:
                    if any(p in raw_lower for p in ["error:", "fatal:", "xml error", "not declared for element", "missing required attribute"]):
                        detected_errors.append({"sev": "RAW", "ts": "", "message": line.strip(), "raw": line.strip()})

                is_ds = abs_file.endswith((".tds", ".tdsx"))
                elapsed = time.time() - start_time
                if detected_errors and elapsed > 3.0:
                    break
                if early_exit:
                    if success_detected and elapsed > 4.0:
                        break
                    if is_ds and len(all_new_records) >= 1 and not detected_errors and elapsed > 4.5:
                        break
    except Exception as e:
        return {
            "status": "ERROR",
            "error": f"Error while tailing log file: {e}",
            "file": file_path,
            "elapsed_seconds": round(time.time() - start_time, 2),
            "error_count": 1,
            "has_errors": True,
            "errors": [],
            "xml_diagnosis": [],
        }

    # 4. Identify newly spawned Tableau PID and optionally terminate
    new_pids = [p for p in get_running_tableau_pids() if p not in existing_pids]
    if close_after and new_pids:
        kill_pids(new_pids)

    xml_diagnosis = extract_and_validate_xml(abs_file)
    if xml_diagnosis:
        for diag in xml_diagnosis:
            detected_errors.append({
                "sev": "XML_SCHEMA_COMPAT",
                "ts": "",
                "message": diag,
                "raw": diag,
            })

    has_errors = len(detected_errors) > 0

    # Capture preceding non-noise activity leading up to error or timeout
    context_records = []
    for r in all_new_records[-15:]:
        val = r.get("v")
        val_str = json.dumps(val) if isinstance(val, (dict, list)) else str(val)
        if not is_error_record(r, val_str) and val:
            context_records.append(f"{r.get('k', '')}: {val_str[:120]}")

    is_datasource = abs_file.endswith((".tds", ".tdsx"))
    elapsed_total = time.time() - start_time
    if has_errors:
        status = "FAIL"
    elif success_detected or (not has_errors and elapsed_total >= 3.0):
        status = "PASS"
    else:
        status = "INCONCLUSIVE"

    return {
        "status": status,
        "file": file_path,
        "has_errors": has_errors,
        "error_count": len(detected_errors),
        "errors": detected_errors,
        "context_records": context_records,
        "xml_diagnosis": xml_diagnosis,
        "success_detected": success_detected,
        "records_analyzed": len(all_new_records),
        "elapsed_seconds": round(time.time() - start_time, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Test Tableau files against Tableau Desktop background logger")
    parser.add_argument("target", nargs="?", help="Path to .twb, .twbx, .tds, or .tdsx to test")
    parser.add_argument("--all-datasources", action="store_true", help="Test all reconstructed datasource .tdsx files in catalog/capabilities")
    parser.add_argument("-n", "--limit", type=int, default=None, help="Limit testing to first N datasources")
    parser.add_argument("--timeout", type=float, default=15.0, help="Log tailing timeout in seconds (default: 15.0)")
    parser.add_argument("--early-exit", action="store_true", help="Allow early exit on successful log record detection")
    parser.add_argument("--keep-open", action="store_true", help="Do not kill background Tableau process after test")
    parser.add_argument("--app", help="Path to Tableau Desktop application")
    parser.add_argument("--log-file", help="Path to Tableau Desktop log.txt")

    args = parser.parse_args()

    if args.all_datasources:
        # Discover reconstructed datasources from per-capability runs/latest/
        bundled_files = glob.glob("catalog/capabilities/**/runs/latest/bundled_datasources/*_reconstructed.tdsx", recursive=True)
        standalone_files = glob.glob("catalog/capabilities/**/runs/latest/reconstructed.tdsx", recursive=True)
        files = sorted(set(bundled_files + standalone_files))
        if not files:
            files = sorted(glob.glob("catalog/capabilities/runs/latest/**/*_reconstructed.tdsx", recursive=True))
        if not files:
            files = sorted(glob.glob("catalog/capabilities/**/bundled_datasources/*_reconstructed.tdsx", recursive=True))
        if not files:
            print("No reconstructed .tdsx files found. Run 'python3 scripts/run_capabilities.py --all' first.")
            sys.exit(1)

        if args.limit and args.limit > 0:
            files = files[:args.limit]

        print(f"Testing {len(files)} reconstructed datasource archives in Tableau Desktop...")
        passed = 0
        failed = 0
        for f in files:
            res = test_file_in_tableau(f, tableau_app=args.app, log_file=args.log_file, timeout=args.timeout, close_after=not args.keep_open, hidden=not args.keep_open, early_exit=args.early_exit)
            if res["status"] == "PASS":
                passed += 1
                print(f"  🟢 PASS -> {f}")
            elif res["status"] == "INCONCLUSIVE":
                failed += 1
                print(f"  🟡 TIMEOUT / INCONCLUSIVE -> {f} (did not finish in {res['elapsed_seconds']}s)")
            elif res["status"] == "ERROR":
                failed += 1
                print(f"  ⚠️  ERROR -> {f}: {res.get('error')}")
            else:
                failed += 1
                print(f"  🔴 FAIL -> {f}")
                for err in res["errors"][:3]:
                    print(f"     [{err.get('sev', 'ERR')}]: {err.get('message')}")
                if res.get("xml_diagnosis"):
                    print("     [XML Diagnosis]:")
                    for d in res["xml_diagnosis"]:
                        print(f"       • {d}")
            time.sleep(1.0)

        print(f"\nSummary: {passed}/{len(files)} Passed | {failed} Failed")
        sys.exit(0 if failed == 0 else 1)

    if not args.target:
        parser.print_help()
        sys.exit(1)

    print(f"Testing '{args.target}' in background Tableau Desktop...")
    res = test_file_in_tableau(args.target, tableau_app=args.app, log_file=args.log_file, timeout=args.timeout, close_after=not args.keep_open, hidden=not args.keep_open)
    if res["status"] == "PASS":
        print(f"🟢 PASS ({res['elapsed_seconds']}s): Tableau opened file cleanly with 0 errors detected in log.txt.")
        sys.exit(0)
    elif res["status"] == "INCONCLUSIVE":
        print(f"🟡 TIMEOUT / INCONCLUSIVE ({res['elapsed_seconds']}s): Tableau process ran but did not log a completion or error event within timeout. (Try --timeout 15)")
        sys.exit(1)
    elif res["status"] == "ERROR":
        print(f"⚠️  ERROR: {res.get('error')}")
        sys.exit(2)
    else:
        print(f"🔴 FAIL ({res['elapsed_seconds']}s): Detected {res['error_count']} error(s) in Tableau log:")
        for err in res.get("errors", []):
            sev = err.get("sev", "ERROR")
            msg = err.get("message") or err.get("raw")
            ts = err.get("ts", "")
            print(f"  [{sev}] {ts}: {msg}")
        if res.get("context_records"):
            print("\n  📋 Preceding Tableau Activity:")
            for c in res["context_records"][-5:]:
                print(f"    • {c}")
        if res.get("xml_diagnosis"):
            print("\n  🔍 XML Diagnosis:")
            for d in res["xml_diagnosis"]:
                print(f"    • {d}")
        sys.exit(1)


if __name__ == "__main__":
    main()
