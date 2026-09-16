"""
EntityNexus — Continuous Delta Watchdog Service
Monitors corporate registries for baseline deviations:
1. New PSC appointments or changes in control.
2. Ownership equity shifts across the statutory 25% threshold.
3. Officer/Director resignations or new appointments.
"""

import json
import datetime
import threading
import os
from pathlib import Path
from typing import Dict, List, Any, Optional

DATA_PATHS = [
    Path(__file__).resolve().parent.parent.parent / "data" / "monitored_clients.json",
    Path(__file__).resolve().parent.parent.parent.parent / "data" / "monitored_clients.json"
]

_monitor_lock = threading.Lock()

def load_monitored_clients() -> List[Dict[str, Any]]:
    with _monitor_lock:
        for path in DATA_PATHS:
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        text = f.read().strip()
                        if text:
                            return json.loads(text)
                except Exception:
                    pass
    return []

def save_monitored_clients(clients: List[Dict[str, Any]]) -> None:
    content_str = json.dumps(clients, indent=2)
    with _monitor_lock:
        for path in DATA_PATHS:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = path.parent / f".monitored.tmp.{os.getpid()}"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    f.write(content_str)
                os.replace(tmp_path, path)
            except Exception:
                pass

def compute_state_deltas(baseline: Dict[str, Any], current: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Compares baseline state against current live state and returns identified deltas.
    """
    deltas = []
    
    baseline_pscs = {p.get("name", "").strip().lower(): p for p in baseline.get("pscs", [])}
    current_pscs = {p.get("name", "").strip().lower(): p for p in current.get("pscs", [])}

    for name_key, curr_p in current_pscs.items():
        curr_name = curr_p.get("name", "Unknown PSC")
        curr_pct = float(curr_p.get("ownership_pct", 0) or curr_p.get("percentage", 0) or 0)

        if name_key not in baseline_pscs:
            deltas.append({
                "type": "NEW_PSC_APPOINTED",
                "severity": "HIGH",
                "target": curr_name,
                "detail": f"New Significant Shareholder / PSC identified: '{curr_name}' holding {curr_pct:.1f}% equity."
            })
        else:
            base_p = baseline_pscs[name_key]
            base_pct = float(base_p.get("ownership_pct", 0) or base_p.get("percentage", 0) or 0)
            if (base_pct < 25.0 <= curr_pct) or (curr_pct < 25.0 <= base_pct):
                direction = "crossed above" if curr_pct >= 25.0 else "dropped below"
                deltas.append({
                    "type": "PSC_EQUITY_THRESHOLD_CROSSED",
                    "severity": "CRITICAL" if curr_pct >= 25.0 else "MEDIUM",
                    "target": curr_name,
                    "detail": f"Statutory 25% threshold shift: {curr_name} {direction} 25% threshold ({base_pct:.1f}% -> {curr_pct:.1f}%)."
                })
            elif abs(curr_pct - base_pct) >= 5.0:
                deltas.append({
                    "type": "PSC_EQUITY_CHANGED",
                    "severity": "MEDIUM",
                    "target": curr_name,
                    "detail": f"Material equity shift for {curr_name}: {base_pct:.1f}% -> {curr_pct:.1f}%."
                })

    for name_key, base_p in baseline_pscs.items():
        if name_key not in current_pscs:
            deltas.append({
                "type": "PSC_REMOVED",
                "severity": "HIGH",
                "target": base_p.get("name", "Unknown PSC"),
                "detail": f"Former Significant Shareholder / PSC removed: '{base_p.get('name')}'."
            })

    baseline_officers = {o.get("name", "").strip().lower(): o for o in baseline.get("officers", [])}
    current_officers = {o.get("name", "").strip().lower(): o for o in current.get("officers", [])}

    for name_key, curr_o in current_officers.items():
        if name_key not in baseline_officers:
            deltas.append({
                "type": "OFFICER_APPOINTED",
                "severity": "MEDIUM",
                "target": curr_o.get("name", "Unknown Officer"),
                "detail": f"New officer appointed: '{curr_o.get('name')}' ({curr_o.get('role', 'Director')})."
            })

    for name_key, base_o in baseline_officers.items():
        if name_key not in current_officers:
            deltas.append({
                "type": "OFFICER_RESIGNED",
                "severity": "MEDIUM",
                "target": base_o.get("name", "Unknown Officer"),
                "detail": f"Officer resigned / ceased: '{base_o.get('name')}' ({base_o.get('role', 'Director')})."
            })

    return deltas

def toggle_monitoring(company_id: str, company_name: str, baseline_state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Toggles watchdog monitoring for a company. Adds if absent; removes or deactivates if active.
    """
    clients = load_monitored_clients()
    found = None
    
    for c in clients:
        if c.get("company_id", "").lower() == company_id.lower() or c.get("company_name", "").lower() == company_name.lower():
            found = c
            break

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    if found:
        if found.get("status") == "ACTIVE":
            found["status"] = "INACTIVE"
            action = "DEACTIVATED"
        else:
            found["status"] = "ACTIVE"
            action = "ACTIVATED"
        found["last_updated"] = now_iso
    else:
        found = {
            "company_id": company_id,
            "company_name": company_name,
            "monitored_since": now_iso,
            "status": "ACTIVE",
            "last_check": now_iso,
            "baseline_state": baseline_state or {"pscs": [], "officers": []}
        }
        clients.append(found)
        action = "REGISTERED"

    save_monitored_clients(clients)

    return {
        "action": action,
        "company_id": company_id,
        "company_name": company_name,
        "status": found["status"],
        "total_monitored": len([c for c in clients if c.get("status") == "ACTIVE"])
    }

def get_monitoring_status(company_id: str) -> Dict[str, Any]:
    """
    Returns the current monitoring record and status for a given company.
    """
    clients = load_monitored_clients()
    for c in clients:
        if c.get("company_id", "").lower() == company_id.lower() or company_id.lower() in c.get("company_name", "").lower():
            return {
                "is_monitored": (c.get("status") == "ACTIVE"),
                "client": c
            }
    return {
        "is_monitored": False,
        "client": None
    }
