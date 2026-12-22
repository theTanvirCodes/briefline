from __future__ import annotations

import secrets
from datetime import datetime, timezone
from urllib.parse import urlparse

PROJECT_STATUSES: dict[str, dict[str, str]] = {
    "on_track": {
        "label": "On track",
        "badge_class": "bg-moss-soft text-moss",
        "dot_class": "bg-moss",
    },
    "in_progress": {
        "label": "In progress",
        "badge_class": "bg-raised text-ink",
        "dot_class": "bg-ink",
    },
    "in_review": {
        "label": "In review",
        "badge_class": "bg-accent-soft text-accent-ink",
        "dot_class": "bg-accent",
    },
    "waiting_on_client": {
        "label": "Waiting on client",
        "badge_class": "bg-ochre-soft text-ochre",
        "dot_class": "bg-ochre",
    },
    "paused": {
        "label": "Paused",
        "badge_class": "bg-raised text-ink-secondary",
        "dot_class": "bg-ink-muted",
    },
    "completed": {
        "label": "Completed",
        "badge_class": "bg-moss-soft text-moss",
        "dot_class": "bg-moss",
    },
}

MILESTONE_STATUSES = ("pending", "in_progress", "completed")
DELIVERABLE_STATUSES = ("draft", "final")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def generate_public_token() -> str:
    return secrets.token_urlsafe(32)


def validate_project_status(status: str) -> str:
    cleaned = (status or "").strip().lower()
    return cleaned if cleaned in PROJECT_STATUSES else "in_progress"


def validate_milestone_status(status: str) -> str:
    cleaned = (status or "").strip().lower()
    return cleaned if cleaned in MILESTONE_STATUSES else "pending"


def validate_deliverable_status(status: str) -> str:
    cleaned = (status or "").strip().lower()
    return cleaned if cleaned in DELIVERABLE_STATUSES else "draft"


MAX_URL_LENGTH = 2048


def validate_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        raise ValueError("URL is required.")
    if len(url) > MAX_URL_LENGTH:
        raise ValueError(f"URL must be at most {MAX_URL_LENGTH} characters.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise ValueError("URL must not contain whitespace or control characters.")
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("URL must start with http:// or https:// and include a valid domain.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL must not contain embedded credentials.")
    return url


def _matches_domain(host: str, domain: str) -> bool:
    return host == domain or host.endswith(f".{domain}")


def infer_deliverable_category(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if _matches_domain(host, "figma.com"):
        return "Figma"
    if _matches_domain(host, "drive.google.com") or _matches_domain(host, "docs.google.com"):
        return "Google Drive"
    if _matches_domain(host, "github.com") or _matches_domain(host, "gitlab.com"):
        return "GitHub"
    if _matches_domain(host, "loom.com"):
        return "Loom"
    if _matches_domain(host, "notion.so") or _matches_domain(host, "notion.site"):
        return "Notion"
    if (
        _matches_domain(host, "vercel.app")
        or _matches_domain(host, "netlify.app")
        or "staging" in host
        or "preview" in host
    ):
        return "Live Preview"
    if _matches_domain(host, "dropbox.com"):
        return "Dropbox"
    return "External Link"


def is_link_expired(expires_at: str | None, now: datetime | None = None) -> bool:
    if not expires_at or not expires_at.strip():
        return False
    raw = expires_at.strip()
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    try:
        # Date-only values remain valid through the end of that UTC day.
        if len(raw) == 10:
            dt = datetime.strptime(raw, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, tzinfo=timezone.utc
            )
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        return current > dt
    except ValueError:
        return True


def validate_expiry_date(raw_date: str | None) -> str | None:
    cleaned = (raw_date or "").strip()
    if not cleaned:
        return None
    if len(cleaned) == 10:
        datetime.strptime(cleaned, "%Y-%m-%d")
        return cleaned
    datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    return cleaned


def compute_progress(milestones: list[dict]) -> dict:
    total = len(milestones)
    if total == 0:
        return {
            "total": 0,
            "completed": 0,
            "percent": 0,
            "current_index": None,
            "current_title": None,
            "step_label": None,
        }

    completed = sum(1 for m in milestones if m["status"] == "completed")
    in_progress_idx = next(
        (idx + 1 for idx, m in enumerate(milestones) if m["status"] == "in_progress"),
        None,
    )
    if in_progress_idx is not None:
        current_title = milestones[in_progress_idx - 1]["title"]
        step_label = f"Step {in_progress_idx} of {total}: {current_title}"
        percent = min(99, int(round(((completed + 0.5) / total) * 100)))
    elif completed == total:
        current_title = milestones[-1]["title"]
        step_label = f"All {total} of {total} steps completed"
        percent = 100
    else:
        next_idx = next(
            (idx + 1 for idx, m in enumerate(milestones) if m["status"] == "pending"),
            1,
        )
        current_title = milestones[next_idx - 1]["title"]
        step_label = f"Step {next_idx} of {total}: {current_title}"
        percent = int(round((completed / total) * 100))

    return {
        "total": total,
        "completed": completed,
        "percent": percent,
        "current_index": in_progress_idx,
        "current_title": current_title,
        "step_label": step_label,
    }


def build_whatsapp_snippet(project: dict, milestones: list[dict], portal_url: str) -> str:
    progress = compute_progress(milestones)
    status_meta = PROJECT_STATUSES.get(project["status"], PROJECT_STATUSES["in_progress"])
    current_step = progress["step_label"] or status_meta["label"]
    return (
        f"Hi {project['client_name']}, update on {project['title']}: "
        f"currently on {current_step}. Live link: {portal_url}"
    )


def format_timestamp(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y, %H:%M UTC")
    except ValueError:
        return iso_str


def format_whatsapp_url(raw_number: str | None) -> str:
    """Return a clean wa.me URL from digits only, or empty string if unset."""
    digits = "".join(ch for ch in (raw_number or "") if ch.isdigit())
    return f"https://wa.me/{digits}" if len(digits) >= 7 else ""


def format_date_short(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        if len(iso_str) == 10:
            dt = datetime.strptime(iso_str, "%Y-%m-%d")
        else:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return iso_str
