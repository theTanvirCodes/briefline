from __future__ import annotations

import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.models import (
    generate_public_token,
    infer_deliverable_category,
    utc_now_iso,
    validate_deliverable_status,
    validate_expiry_date,
    validate_http_url,
    validate_milestone_status,
    validate_project_status,
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_name TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'in_progress',
    est_delivery TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    public_token TEXT NOT NULL UNIQUE,
    link_active INTEGER NOT NULL DEFAULT 1,
    link_expires_at TEXT DEFAULT NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS milestones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS deliverables (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    label TEXT NOT NULL,
    url TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'External Link',
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ip TEXT NOT NULL,
    username TEXT NOT NULL,
    attempted_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_login_attempts_lookup
    ON login_attempts(ip, username, attempted_at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_time
    ON login_attempts(attempted_at);

CREATE INDEX IF NOT EXISTS idx_projects_token ON projects(public_token);
CREATE INDEX IF NOT EXISTS idx_milestones_project ON milestones(project_id, position, id);
CREATE INDEX IF NOT EXISTS idx_updates_project ON updates(project_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_deliverables_project ON deliverables(project_id, created_at DESC, id DESC);
"""


def _connect(db_path: str) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def get_db(db_path: str) -> Iterator[sqlite3.Connection]:
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    with get_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Lightweight migration for existing DBs to support soft-delete undo
        for table in ("milestones", "updates"):
            cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "deleted_at" not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN deleted_at TEXT DEFAULT NULL")


def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def _touch_project(conn: sqlite3.Connection, project_id: int) -> None:
    conn.execute(
        "UPDATE projects SET updated_at = ? WHERE id = ?",
        (utc_now_iso(), project_id),
    )


def list_projects(
    conn: sqlite3.Connection, archived: bool = False, query: str = ""
) -> list[dict]:
    cleaned_q = (query or "").strip()
    if cleaned_q:
        pattern = f"%{cleaned_q}%"
        rows = conn.execute(
            """
            SELECT * FROM projects
            WHERE archived = ?
              AND (title LIKE ? COLLATE NOCASE OR client_name LIKE ? COLLATE NOCASE)
            ORDER BY updated_at DESC, id DESC
            """,
            (1 if archived else 0, pattern, pattern),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM projects
            WHERE archived = ?
            ORDER BY updated_at DESC, id DESC
            """,
            (1 if archived else 0,),
        ).fetchall()
    return [dict(r) for r in rows]


def count_projects(conn: sqlite3.Connection) -> dict[str, int]:
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN archived = 0 THEN 1 ELSE 0 END) AS active,
            SUM(CASE WHEN archived = 1 THEN 1 ELSE 0 END) AS archived,
            SUM(CASE WHEN archived = 0 AND link_active = 1 THEN 1 ELSE 0 END) AS live_links
        FROM projects
        """
    ).fetchone()
    return {
        "total": row["total"] or 0,
        "active": row["active"] or 0,
        "archived": row["archived"] or 0,
        "live_links": row["live_links"] or 0,
    }


def get_project(conn: sqlite3.Connection, project_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _row_to_dict(row)


def get_project_by_token(conn: sqlite3.Connection, token: str) -> dict | None:
    row = conn.execute("SELECT * FROM projects WHERE public_token = ?", (token,)).fetchone()
    return _row_to_dict(row)


MAX_SHORT_TEXT = 200
MAX_LONG_TEXT = 4000


def _validate_text_length(value: str, label: str, max_len: int) -> str:
    cleaned = (value or "").strip()
    if len(cleaned) > max_len:
        raise ValueError(f"{label} must be at most {max_len} characters.")
    return cleaned


def create_project(
    conn: sqlite3.Connection,
    client_name: str,
    title: str,
    status: str = "in_progress",
    est_delivery: str = "",
    summary: str = "",
    link_expires_at: str | None = None,
) -> dict:
    client_name = _validate_text_length(client_name, "Client name", MAX_SHORT_TEXT)
    title = _validate_text_length(title, "Project title", MAX_SHORT_TEXT)
    est_delivery = _validate_text_length(est_delivery, "Target delivery", MAX_SHORT_TEXT)
    summary = _validate_text_length(summary, "Summary", MAX_LONG_TEXT)
    if not client_name or not title:
        raise ValueError("Client name and project title are required.")

    now = utc_now_iso()
    token = generate_public_token()
    expiry = validate_expiry_date(link_expires_at)
    cursor = conn.execute(
        """
        INSERT INTO projects (
            client_name, title, status, est_delivery, summary,
            public_token, link_active, link_expires_at, archived, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 1, ?, 0, ?, ?)
        """,
        (
            client_name,
            title,
            validate_project_status(status),
            est_delivery,
            summary,
            token,
            expiry,
            now,
            now,
        ),
    )
    return get_project(conn, cursor.lastrowid)  # type: ignore[return-value]


def update_project(
    conn: sqlite3.Connection,
    project_id: int,
    client_name: str,
    title: str,
    status: str,
    est_delivery: str = "",
    summary: str = "",
) -> dict | None:
    client_name = _validate_text_length(client_name, "Client name", MAX_SHORT_TEXT)
    title = _validate_text_length(title, "Project title", MAX_SHORT_TEXT)
    est_delivery = _validate_text_length(est_delivery, "Target delivery", MAX_SHORT_TEXT)
    summary = _validate_text_length(summary, "Summary", MAX_LONG_TEXT)
    if not client_name or not title:
        raise ValueError("Client name and project title are required.")

    conn.execute(
        """
        UPDATE projects
        SET client_name = ?, title = ?, status = ?, est_delivery = ?, summary = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            client_name,
            title,
            validate_project_status(status),
            est_delivery,
            summary,
            utc_now_iso(),
            project_id,
        ),
    )
    return get_project(conn, project_id)


def archive_project(conn: sqlite3.Connection, project_id: int, archived: bool = True) -> dict | None:
    # Archiving disables the public link; unarchiving leaves it paused until re-enabled.
    if archived:
        conn.execute(
            "UPDATE projects SET archived = 1, link_active = 0, updated_at = ? WHERE id = ?",
            (utc_now_iso(), project_id),
        )
    else:
        conn.execute(
            "UPDATE projects SET archived = 0, updated_at = ? WHERE id = ?",
            (utc_now_iso(), project_id),
        )
    return get_project(conn, project_id)


def delete_project(conn: sqlite3.Connection, project_id: int) -> bool:
    cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return cur.rowcount > 0


def rotate_project_token(conn: sqlite3.Connection, project_id: int) -> dict | None:
    new_token = generate_public_token()
    conn.execute(
        "UPDATE projects SET public_token = ?, updated_at = ? WHERE id = ?",
        (new_token, utc_now_iso(), project_id),
    )
    return get_project(conn, project_id)


def set_project_link_active(conn: sqlite3.Connection, project_id: int, active: bool) -> dict | None:
    conn.execute(
        "UPDATE projects SET link_active = ?, updated_at = ? WHERE id = ?",
        (1 if active else 0, utc_now_iso(), project_id),
    )
    return get_project(conn, project_id)


def update_project_expiry(
    conn: sqlite3.Connection, project_id: int, expires_at: str | None
) -> dict | None:
    expiry = validate_expiry_date(expires_at)
    conn.execute(
        "UPDATE projects SET link_expires_at = ?, updated_at = ? WHERE id = ?",
        (expiry, utc_now_iso(), project_id),
    )
    return get_project(conn, project_id)


def list_milestones(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM milestones
        WHERE project_id = ? AND deleted_at IS NULL
        ORDER BY position ASC, id ASC
        """,
        (project_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def add_milestone(
    conn: sqlite3.Connection,
    project_id: int,
    title: str,
    description: str = "",
    status: str = "pending",
) -> dict:
    title = _validate_text_length(title, "Milestone title", MAX_SHORT_TEXT)
    description = _validate_text_length(description, "Milestone note", MAX_LONG_TEXT)
    if not title:
        raise ValueError("Milestone title is required.")
    max_pos_row = conn.execute(
        "SELECT COALESCE(MAX(position), 0) AS max_pos FROM milestones WHERE project_id = ? AND deleted_at IS NULL",
        (project_id,),
    ).fetchone()
    next_pos = (max_pos_row["max_pos"] or 0) + 1
    cur = conn.execute(
        """
        INSERT INTO milestones (project_id, title, description, status, position, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            title,
            description,
            validate_milestone_status(status),
            next_pos,
            utc_now_iso(),
        ),
    )
    _touch_project(conn, project_id)
    row = conn.execute("SELECT * FROM milestones WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def set_milestone_status(
    conn: sqlite3.Connection, project_id: int, milestone_id: int, status: str
) -> bool:
    cur = conn.execute(
        "UPDATE milestones SET status = ? WHERE id = ? AND project_id = ? AND deleted_at IS NULL",
        (validate_milestone_status(status), milestone_id, project_id),
    )
    if cur.rowcount > 0:
        _touch_project(conn, project_id)
        return True
    return False


def move_milestone(
    conn: sqlite3.Connection, project_id: int, milestone_id: int, direction: str
) -> bool:
    items = list_milestones(conn, project_id)
    idx = next((i for i, m in enumerate(items) if m["id"] == milestone_id), None)
    if idx is None:
        return False
    swap_idx = idx - 1 if direction == "up" else idx + 1
    if swap_idx < 0 or swap_idx >= len(items):
        return False

    items[idx], items[swap_idx] = items[swap_idx], items[idx]
    for new_pos, item in enumerate(items, start=1):
        conn.execute(
            "UPDATE milestones SET position = ? WHERE id = ? AND project_id = ?",
            (new_pos, item["id"], project_id),
        )
    _touch_project(conn, project_id)
    return True


def delete_milestone(conn: sqlite3.Connection, project_id: int, milestone_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM milestones WHERE id = ? AND project_id = ? AND deleted_at IS NULL",
        (milestone_id, project_id),
    ).fetchone()
    if not row:
        return None
    conn.execute(
        "UPDATE milestones SET deleted_at = ? WHERE id = ? AND project_id = ?",
        (utc_now_iso(), milestone_id, project_id),
    )
    _touch_project(conn, project_id)
    return dict(row)


def restore_milestone(conn: sqlite3.Connection, project_id: int, milestone_id: int) -> bool:
    cur = conn.execute(
        "UPDATE milestones SET deleted_at = NULL WHERE id = ? AND project_id = ? AND deleted_at IS NOT NULL",
        (milestone_id, project_id),
    )
    if cur.rowcount > 0:
        _touch_project(conn, project_id)
        return True
    return False


def list_updates(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM updates
        WHERE project_id = ? AND deleted_at IS NULL
        ORDER BY created_at DESC, id DESC
        """,
        (project_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def add_update(
    conn: sqlite3.Connection,
    project_id: int,
    body: str,
    created_at: str | None = None,
) -> dict:
    body = _validate_text_length(body, "Update note", MAX_LONG_TEXT)
    if not body:
        raise ValueError("Update note cannot be empty.")
    ts = created_at or utc_now_iso()
    cur = conn.execute(
        "INSERT INTO updates (project_id, body, created_at) VALUES (?, ?, ?)",
        (project_id, body, ts),
    )
    _touch_project(conn, project_id)
    row = conn.execute("SELECT * FROM updates WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def delete_update(conn: sqlite3.Connection, project_id: int, update_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM updates WHERE id = ? AND project_id = ? AND deleted_at IS NULL",
        (update_id, project_id),
    ).fetchone()
    if not row:
        return None
    conn.execute(
        "UPDATE updates SET deleted_at = ? WHERE id = ? AND project_id = ?",
        (utc_now_iso(), update_id, project_id),
    )
    _touch_project(conn, project_id)
    return dict(row)


def restore_update(conn: sqlite3.Connection, project_id: int, update_id: int) -> bool:
    cur = conn.execute(
        "UPDATE updates SET deleted_at = NULL WHERE id = ? AND project_id = ? AND deleted_at IS NOT NULL",
        (update_id, project_id),
    )
    if cur.rowcount > 0:
        _touch_project(conn, project_id)
        return True
    return False


def list_deliverables(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT * FROM deliverables
        WHERE project_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (project_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def add_deliverable(
    conn: sqlite3.Connection,
    project_id: int,
    label: str,
    url: str,
    status: str = "draft",
) -> dict:
    label = _validate_text_length(label, "Deliverable label", MAX_SHORT_TEXT)
    if not label:
        raise ValueError("Deliverable label is required.")
    clean_url = validate_http_url(url)
    category = infer_deliverable_category(clean_url)
    cur = conn.execute(
        """
        INSERT INTO deliverables (project_id, label, url, category, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            label,
            clean_url,
            category,
            validate_deliverable_status(status),
            utc_now_iso(),
        ),
    )
    _touch_project(conn, project_id)
    row = conn.execute("SELECT * FROM deliverables WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def toggle_deliverable_status(
    conn: sqlite3.Connection, project_id: int, deliverable_id: int
) -> bool:
    row = conn.execute(
        "SELECT status FROM deliverables WHERE id = ? AND project_id = ?",
        (deliverable_id, project_id),
    ).fetchone()
    if not row:
        return False
    next_status = "final" if row["status"] == "draft" else "draft"
    conn.execute(
        "UPDATE deliverables SET status = ? WHERE id = ? AND project_id = ?",
        (next_status, deliverable_id, project_id),
    )
    _touch_project(conn, project_id)
    return True


def delete_deliverable(
    conn: sqlite3.Connection, project_id: int, deliverable_id: int
) -> bool:
    cur = conn.execute(
        "DELETE FROM deliverables WHERE id = ? AND project_id = ?",
        (deliverable_id, project_id),
    )
    if cur.rowcount > 0:
        _touch_project(conn, project_id)
        return True
    return False


def get_workspace_settings(
    conn: sqlite3.Connection,
    default_name: str,
    default_contact: str,
    default_whatsapp: str = "",
) -> dict[str, object]:
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    stored = {r["key"]: r["value"] for r in rows}
    agency_contact = stored.get("agency_contact")
    if agency_contact is None:
        agency_contact = default_contact
    whatsapp_number = stored.get("whatsapp_number")
    if whatsapp_number is None:
        whatsapp_number = default_whatsapp
    return {
        "agency_name": default_name,
        "agency_contact": agency_contact,
        "whatsapp_number": whatsapp_number,
        "setup_completed": stored.get("setup_completed") == "1",
        "tour_completed": stored.get("tour_completed") == "1",
        "project_tour_completed": stored.get("project_tour_completed") == "1",
    }


def save_workspace_settings(
    conn: sqlite3.Connection,
    agency_contact: str | None = None,
    whatsapp_number: str | None = None,
    setup_completed: bool | None = None,
    tour_completed: bool | None = None,
    project_tour_completed: bool | None = None,
) -> None:
    updates: dict[str, str] = {}
    if agency_contact is not None:
        updates["agency_contact"] = agency_contact.strip()
    if whatsapp_number is not None:
        updates["whatsapp_number"] = whatsapp_number.strip()
    if setup_completed is not None:
        updates["setup_completed"] = "1" if setup_completed else "0"
    if tour_completed is not None:
        updates["tour_completed"] = "1" if tour_completed else "0"
    if project_tour_completed is not None:
        updates["project_tour_completed"] = "1" if project_tour_completed else "0"

    for key, val in updates.items():
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, val),
        )


def get_or_create_session_secret(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'session_secret'"
    ).fetchone()
    if row and row["value"]:
        return row["value"]
    generated = secrets.token_hex(32)
    conn.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES ('session_secret', ?)",
        (generated,),
    )
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'session_secret'"
    ).fetchone()
    return row["value"]


def get_admin_account(conn: sqlite3.Connection) -> dict[str, str] | None:
    rows = conn.execute(
        "SELECT key, value FROM settings WHERE key IN ('admin_username', 'admin_password_hash')"
    ).fetchall()
    data = {r["key"]: r["value"] for r in rows}
    if data.get("admin_username") and data.get("admin_password_hash"):
        return {
            "username": data["admin_username"],
            "password_hash": data["admin_password_hash"],
        }
    return None


def create_initial_admin_account(
    conn: sqlite3.Connection,
    username: str,
    password_hash: str,
    agency_contact: str = "",
    whatsapp_number: str = "",
) -> bool:
    """Create the single owner account once; returns False if one already exists."""
    cur = conn.execute(
        "INSERT OR IGNORE INTO settings (key, value) VALUES ('admin_password_hash', ?)",
        (password_hash,),
    )
    if cur.rowcount == 0:
        return False
    conn.execute(
        """
        INSERT INTO settings (key, value) VALUES ('admin_username', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (username,),
    )
    save_workspace_settings(
        conn,
        agency_contact=agency_contact,
        whatsapp_number=whatsapp_number,
        setup_completed=True,
    )
    return True


def get_session_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'session_version'"
    ).fetchone()
    if row and row["value"]:
        try:
            return max(1, int(row["value"]))
        except ValueError:
            return 1
    return 1


def bump_session_version(conn: sqlite3.Connection) -> int:
    next_version = get_session_version(conn) + 1
    conn.execute(
        """
        INSERT INTO settings (key, value) VALUES ('session_version', ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (str(next_version),),
    )
    return next_version


def update_admin_account(
    conn: sqlite3.Connection,
    username: str,
    password_hash: str,
) -> int:
    for key, val in (
        ("admin_username", username),
        ("admin_password_hash", password_hash),
    ):
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, val),
        )
    return bump_session_version(conn)


def check_login_rate_limit(
    conn: sqlite3.Connection,
    ip: str,
    username: str,
    window_seconds: int = 300,
    max_per_ip_user: int = 5,
    max_per_ip: int = 15,
) -> int:
    """Return Retry-After seconds (>0) if blocked, or 0 if allowed."""
    now = int(time.time())
    cutoff = now - window_seconds
    conn.execute("DELETE FROM login_attempts WHERE attempted_at <= ?", (cutoff,))

    pair_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt, MIN(attempted_at) AS oldest
        FROM login_attempts
        WHERE ip = ? AND username = ? AND attempted_at > ?
        """,
        (ip, username.lower(), cutoff),
    ).fetchone()

    ip_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt, MIN(attempted_at) AS oldest
        FROM login_attempts
        WHERE ip = ? AND attempted_at > ?
        """,
        (ip, cutoff),
    ).fetchone()

    retry = 0
    if pair_row["cnt"] >= max_per_ip_user and pair_row["oldest"] is not None:
        retry = max(retry, int(window_seconds - (now - pair_row["oldest"])) + 1)
    if ip_row["cnt"] >= max_per_ip and ip_row["oldest"] is not None:
        retry = max(retry, int(window_seconds - (now - ip_row["oldest"])) + 1)
    return max(0, retry)


def record_failed_login(conn: sqlite3.Connection, ip: str, username: str) -> None:
    conn.execute(
        "INSERT INTO login_attempts (ip, username, attempted_at) VALUES (?, ?, ?)",
        (ip, username.lower(), int(time.time())),
    )


def clear_failed_logins(conn: sqlite3.Connection, ip: str, username: str) -> None:
    conn.execute(
        "DELETE FROM login_attempts WHERE ip = ? AND username = ?",
        (ip, username.lower()),
    )
