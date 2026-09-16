"""
EntityNexus — Persistent Case History Service
Maintains an institutional SQLite audit ledger of onboarding investigations
and SRA CMRA decisions in data/entitynexus.db.
"""

import sqlite3
import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

DB_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DB_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DB_DIR / "entitynexus.db"

def init_db(db_path: Optional[Path] = None) -> None:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cases (
                case_id TEXT PRIMARY KEY,
                company_number TEXT,
                company_name TEXT NOT NULL,
                risk_score REAL NOT NULL,
                verdict TEXT NOT NULL,
                cmra_status TEXT,
                created_at TEXT NOT NULL,
                analyst_name TEXT DEFAULT 'Senior Compliance Analyst'
            )
        """)
        conn.commit()

init_db()

def save_case(
    case_id: str,
    company_number: str,
    company_name: str,
    risk_score: float,
    verdict: str,
    cmra_status: Optional[str] = "STANDARD_DUE_DILIGENCE",
    analyst_name: Optional[str] = "Senior Compliance Analyst",
    db_path: Optional[Path] = None
) -> Dict[str, Any]:
    path = db_path or DB_PATH
    init_db(path)
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with sqlite3.connect(str(path)) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO cases (
                case_id, company_number, company_name, risk_score, verdict, cmra_status, created_at, analyst_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (case_id, company_number, company_name, float(risk_score), verdict, cmra_status, now_str, analyst_name))
        conn.commit()

    return {
        "case_id": case_id,
        "company_number": company_number,
        "company_name": company_name,
        "risk_score": risk_score,
        "verdict": verdict,
        "cmra_status": cmra_status,
        "created_at": now_str,
        "analyst_name": analyst_name,
        "status": "SAVED"
    }

def get_recent_cases(limit: int = 20, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = db_path or DB_PATH
    init_db(path)
    with sqlite3.connect(str(path)) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT case_id, company_number, company_name, risk_score, verdict, cmra_status, created_at, analyst_name
            FROM cases
            ORDER BY created_at DESC
            LIMIT ?
        """, (limit,))
        rows = cursor.fetchall()
        return [dict(row) for row in rows]
