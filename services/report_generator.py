"""PDF incident report generation."""
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from services.permissions import require, require_assigned


def _esc(value) -> str:
    return (
        str(value if value not in (None, "") else "—")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def generate_incident_pdf(database, incident_id, destination, generated_by="", user=None):
    if user is None:
        raise PermissionError("An authenticated user is required to generate reports.")
    require(user["role"], "generate_reports")
    author = generated_by or user.get("full_name", "")
    with database.session() as c:
        require_assigned(c, user, incident_id)
        incident = c.execute(
            "SELECT * FROM incidents WHERE id=? AND deleted_at IS NULL",
            (incident_id,),
        ).fetchone()
        if not incident:
            raise ValueError("Incident not found.")
        incident = dict(incident)
        people = [
            dict(x)
            for x in c.execute(
                "SELECT full_name,role,notes FROM people WHERE incident_id=? ORDER BY full_name",
                (incident_id,),
            )
        ]
        evidence = [
            dict(x)
            for x in c.execute(
                "SELECT evidence_code,title,category,description,sha256,status FROM evidence WHERE incident_id=? ORDER BY created_at",
                (incident_id,),
            )
        ]
        events = [
            dict(x)
            for x in c.execute(
                "SELECT event_at,title,description,category,recorded_by FROM timeline_events WHERE incident_id=? ORDER BY event_at",
                (incident_id,),
            )
        ]
        related = [incident_id] + [
            x[0]
            for table in ("evidence", "people", "timeline_events")
            for x in c.execute(f"SELECT id FROM {table} WHERE incident_id=?", (incident_id,))
        ]
        marks = ",".join("?" for _ in related)
        logs = [
            dict(x)
            for x in c.execute(
                f"SELECT action_type,description,timestamp FROM activity_logs WHERE record_id IN ({marks}) ORDER BY timestamp",
                related,
            )
        ]

    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle("Cell", parent=styles["BodyText"], fontSize=7, leading=9, wordWrap="CJK")
    header_style = ParagraphStyle("CellHeader", parent=styles["BodyText"], fontSize=7, leading=9, fontName="Helvetica-Bold")
    meta_style = ParagraphStyle("MetaCell", parent=styles["BodyText"], fontSize=8, leading=10, wordWrap="CJK")

    story = [
        Paragraph("CaseLattice", styles["Title"]),
        Paragraph("Incident Investigation Report", styles["Heading1"]),
        Paragraph(f"Generated {datetime.now():%Y-%m-%d %H:%M} · {_esc(author)}", styles["Normal"]),
        Spacer(1, 16),
        Paragraph("Incident overview", styles["Heading2"]),
        Paragraph(_esc(incident["description"]), styles["BodyText"]),
        Spacer(1, 8),
    ]
    fields = [
        ["Incident ID", incident["incident_code"], "Status", incident["status"]],
        ["Title", incident["title"], "Category", incident["category"]],
        ["Location", incident["location"], "Occurred", f"{incident['occurrence_date']} {incident['occurrence_time']}".strip()],
        ["Priority", incident["priority"], "Reported", incident["reported_at"]],
        ["Reporting person", incident["reporting_person"], "Investigator", incident["assigned_investigator"]],
    ]
    table = Table(
        [[Paragraph(_esc(v), meta_style) for v in row] for row in fields],
        colWidths=[1.05 * inch, 2.55 * inch, 1.05 * inch, 2.55 * inch],
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#e8eef7")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#e8eef7")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#ccd5e2")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)

    usable_width = 7.2 * inch

    def section(title, rows, cols, weights):
        story.append(Paragraph(title, styles["Heading2"]))
        if rows:
            total = sum(weights)
            widths = [usable_width * (w / total) for w in weights]
            header_row = [Paragraph(_esc(x.replace("_", " ").title()), header_style) for x in cols]
            data_rows = [[Paragraph(_esc(row.get(k)), cell_style) for k in cols] for row in rows]
            t = Table([header_row, *data_rows], colWidths=widths, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8f8")),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#ccd5e2")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(t)
        else:
            story.append(Paragraph("No records", styles["BodyText"]))

    section("Associated individuals", people, ["full_name", "role", "notes"], [2, 2, 4])
    section("Evidence register", evidence, ["evidence_code", "title", "category", "description", "sha256", "status"], [1.2, 1.4, 1.1, 2.0, 2.2, 0.9])
    section("Investigation timeline", events, ["event_at", "title", "description", "category", "recorded_by"], [1.4, 1.4, 2.6, 1.3, 1.2])
    section("Relevant activity history", logs, ["timestamp", "action_type", "description"], [1.5, 1.8, 3.9])
    story += [
        Spacer(1, 12),
        Paragraph(
            "Disclaimer: This report summarizes records stored in CaseLattice at generation time. "
            "It is a record-management aid and does not independently establish evidence authenticity, "
            "completeness, or chain of custody.",
            styles["Italic"],
        ),
    ]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(0.6 * inch, 0.4 * inch, "CaseLattice · Confidential investigation record")
        canvas.drawRightString(7.9 * inch, 0.4 * inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(destination),
        pagesize=letter,
        rightMargin=0.6 * inch,
        leftMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.7 * inch,
        title=f"CaseLattice {incident['incident_code']}",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
