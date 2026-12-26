"""Zero-dependency pure-Python PDF 1.4 generator for Feynman post-session reports."""

import textwrap
from typing import Any


def _escape_pdf_text(raw: str) -> str:
    ascii_safe = raw.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_lines(
    *,
    title: str,
    target_level: str,
    overall_score: float,
    coverage_topics: list[dict[str, Any]],
    strengths: list[str],
    gaps: list[str],
) -> list[tuple[str, int]]:
    lines: list[tuple[str, int]] = [
        (f"Feynman AI Classroom Report: {title}", 15),
        (f"Audience Level: {target_level}   |   Overall Mastery Score: {overall_score:.1f}%", 11),
        ("", 10),
        ("Syllabus Coverage", 13),
    ]
    if not coverage_topics:
        lines.append(("  - No syllabus outline specified.", 10))
    else:
        for item in coverage_topics:
            topic = str(item.get("topic") or "")
            status = str(item.get("status") or "").upper()
            evidence = str(item.get("evidence") or "")
            for wrapped in textwrap.wrap(f"[{status}] {topic}: {evidence}", width=84):
                lines.append((f"  {wrapped}", 10))

    lines.extend([("", 10), ("What Went Well (Strengths)", 13)])
    for s in strengths:
        for wrapped in textwrap.wrap(f"* {s}", width=84):
            lines.append((f"  {wrapped}", 10))

    lines.extend([("", 10), ("Gaps & Important Points to Add", 13)])
    if not gaps:
        lines.append(("  * No major syllabus gaps detected.", 10))
    else:
        for g in gaps:
            for wrapped in textwrap.wrap(f"* {g}", width=84):
                lines.append((f"  {wrapped}", 10))
    return lines


def render_evaluation_pdf(
    *,
    title: str,
    target_level: str,
    overall_score: float,
    coverage_topics: list[dict[str, Any]],
    strengths: list[str],
    gaps: list[str],
) -> bytes:
    """Render a valid multi-page PDF 1.4 document bytes payload cleanly."""
    lines = _build_lines(
        title=title,
        target_level=target_level,
        overall_score=overall_score,
        coverage_topics=coverage_topics,
        strengths=strengths,
        gaps=gaps,
    )

    page_height = 792
    margin_top = 742
    line_step = 16
    lines_per_page = 42
    pages = [lines[i : i + lines_per_page] for i in range(0, max(1, len(lines)), lines_per_page)]

    objects: list[bytes] = []
    # Object 1: Catalog, Object 2: Pages, Object 3: Font
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    page_obj_ids = [4 + idx * 2 for idx in range(len(pages))]
    kids_refs = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids_refs}] /Count {len(pages)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for idx, page_lines in enumerate(pages):
        page_id = 4 + idx * 2
        content_id = page_id + 1
        stream_cmds = ["BT", "/F1 11 Tf"]
        y = margin_top
        for text, font_size in page_lines:
            if y < 50:
                break
            if text:
                escaped = _escape_pdf_text(text)
                stream_cmds.append(f"/F1 {font_size} Tf")
                stream_cmds.append(f"1 0 0 1 54 {y} Tm ({escaped}) Tj")
            y -= line_step
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1")

        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 {page_height}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(content_obj)

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj_num, obj_body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        out.extend(obj_body)
        out.extend(b"\nendobj\n")

    xref_offset = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)
