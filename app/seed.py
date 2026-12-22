from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.database import (
    add_deliverable,
    add_milestone,
    add_update,
    create_project,
    get_db,
    save_workspace_settings,
)


def reset_demo_data(db_path: str, default_contact: str = "contact@example.com", default_whatsapp: str = "") -> None:
    """Clear projects and restore fresh demo sample data without invalidating active sessions."""
    with get_db(db_path) as conn:
        conn.execute("DELETE FROM projects")
        save_workspace_settings(
            conn,
            agency_contact=default_contact,
            whatsapp_number=default_whatsapp,
            setup_completed=True,
            tour_completed=False,
            project_tour_completed=False,
        )
    seed_demo_data(db_path)


def seed_demo_data(db_path: str) -> bool:
    """Insert sample projects once when the database is empty."""
    with get_db(db_path) as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM projects").fetchone()["cnt"]
        if existing > 0:
            return False

        now = datetime.now(timezone.utc)
        ts = lambda hours_ago: (now - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")

        p1 = create_project(
            conn,
            client_name="Harborline Roasters",
            title="Online Wholesale Catalog",
            status="in_review",
            est_delivery="Dec 24",
            summary="Product catalog and order form for wholesale cafe accounts.",
        )
        add_milestone(conn, p1["id"], "Scope & sitemap", "Confirmed product categories and wholesale order fields.", "completed")
        add_milestone(conn, p1["id"], "Layout wireframes", "Approved desktop and mobile page layouts.", "completed")
        add_milestone(conn, p1["id"], "Staging review", "Clickable staging site ready for catalog and pricing checks.", "in_progress")
        add_milestone(conn, p1["id"], "Revisions & QA", "Apply review notes and verify mobile order flow.", "pending")
        add_milestone(conn, p1["id"], "Launch", "Connect live domain and hand over admin guide.", "pending")

        add_deliverable(conn, p1["id"], "Homepage and catalog layouts", "https://www.figma.com/file/wholesale-catalog-layouts", "final")
        add_deliverable(conn, p1["id"], "Staging build", "https://wholesale-catalog-staging.example.com", "draft")
        add_deliverable(conn, p1["id"], "Product photos and price sheet", "https://drive.google.com/drive/folders/wholesale-assets", "final")

        add_update(conn, p1["id"], "Confirmed wholesale order fields and cafe account tiers.", ts(96))
        add_update(conn, p1["id"], "Wireframes approved. Started building the staging site.", ts(42))
        add_update(conn, p1["id"], "Staging link is ready for review. Send any pricing or copy edits by Tuesday.", ts(4))

        p2 = create_project(
            conn,
            client_name="Oakwood Family Dental",
            title="Appointment Request Site",
            status="on_track",
            est_delivery="Dec 28",
            summary="Clinic website update with online appointment requests and new-patient forms.",
        )
        add_milestone(conn, p2["id"], "Clinic info & hours", "Collected dentist bios, services, and clinic hours.", "completed")
        add_milestone(conn, p2["id"], "Booking form build", "Building mobile request form and intake fields.", "in_progress")
        add_milestone(conn, p2["id"], "Front-desk test", "Test form submissions with reception staff.", "pending")
        add_milestone(conn, p2["id"], "Go live", "Publish on clinic domain.", "pending")

        add_deliverable(conn, p2["id"], "Page outline and intake questions", "https://www.notion.so/clinic-site-outline", "final")
        add_deliverable(conn, p2["id"], "Staging booking form", "https://clinic-booking-staging.example.com", "draft")

        add_update(conn, p2["id"], "Received updated clinic hours and insurance list from reception.", ts(60))
        add_update(conn, p2["id"], "Appointment form is up on staging. Testing email notifications next.", ts(9))

        return True
