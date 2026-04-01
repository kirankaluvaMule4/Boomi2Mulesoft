from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def main():
    workspace = Path(r"c:\Users\Kiran.Kaluva\Documents\Boomi2Mule")
    md_path = workspace / "docs" / "APEXSUMMITAILOCATION_DFS_FLOW.md"
    pdf_path = workspace / "docs" / "APEXSUMMITAILOCATION_DFS_FLOW.pdf"
    image_path = Path(
        r"c:\Users\Kiran.Kaluva\.cursor\projects\c-Users-Kiran-Kaluva-Documents-Boomi2Mule\assets\c__Users_Kiran.Kaluva_AppData_Roaming_Cursor_User_workspaceStorage_1085e129ba1f8c223201c699ee1dd756_images_image-cd342946-db1c-4109-84c9-a494c69d9ca5.png"
    )

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=landscape(A4),
        rightMargin=28,
        leftMargin=28,
        topMargin=24,
        bottomMargin=24,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "title_custom", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=18, spaceAfter=10
    )
    h_style = ParagraphStyle(
        "heading_custom", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12, spaceBefore=8, spaceAfter=6
    )
    body_style = ParagraphStyle(
        "body_custom", parent=styles["BodyText"], fontName="Helvetica", fontSize=9, leading=12
    )
    mono_style = ParagraphStyle(
        "mono_custom", parent=styles["BodyText"], fontName="Courier", fontSize=8, leading=10
    )

    story = []
    story.append(Paragraph("ApexSummitAILocation - DFS Flow Diagram", title_style))
    story.append(Paragraph("Generated from XML graph traversal (Deterministic Branch-Aware DFS).", body_style))
    story.append(Spacer(1, 8))

    if image_path.exists():
        img_reader = ImageReader(str(image_path))
        iw, ih = img_reader.getSize()
        max_w = 760
        max_h = 300
        scale = min(max_w / iw, max_h / ih)
        flow_img = Image(str(image_path), width=iw * scale, height=ih * scale)
        story.append(Paragraph("Flow Screenshot", h_style))
        story.append(flow_img)
        story.append(Spacer(1, 10))

    story.append(Paragraph("Input References", h_style))
    refs = [
        ["XML", str(md_path).replace("APEXSUMMITAILOCATION_DFS_FLOW.md", "ApexSummitAILocation.txt")],
        ["Markdown", str(md_path)],
        ["Output PDF", str(pdf_path)],
    ]
    ref_table = Table(refs, colWidths=[100, 680])
    ref_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
                ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(ref_table)
    story.append(Spacer(1, 10))

    story.append(Paragraph("DFS Traversal Strategy Applied", h_style))
    bullets = [
        "Start at shape1 and build directed graph from all dragpoints.",
        "Prioritize branches in deterministic order: Try/default, numbered branches, True, False, Catch/error.",
        "Traverse each branch recursively and collect terminal stop paths.",
        "Detect pagination loop: shape45 -> shape20 -> shape47(True) -> shape44 -> shape84 -> shape48 -> shape45.",
        "Prevent infinite traversal using visitedEdgesInPath set.",
    ]
    for b in bullets:
        story.append(Paragraph(f"- {b}", body_style))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Mermaid Diagram Source (from markdown)", h_style))

    if md_path.exists():
        text = md_path.read_text(encoding="utf-8", errors="ignore")
        block = []
        in_mermaid = False
        for line in text.splitlines():
            if line.strip().startswith("```mermaid"):
                in_mermaid = True
                continue
            if in_mermaid and line.strip() == "```":
                break
            if in_mermaid:
                block.append(line)

        if block:
            # Keep PDF manageable by truncating very long diagram source.
            preview = "\n".join(block[:120])
            story.append(Paragraph("<br/>".join(preview.splitlines()), mono_style))
            if len(block) > 120:
                story.append(Paragraph("... diagram source truncated ...", body_style))
        else:
            story.append(Paragraph("Mermaid block not found in markdown.", body_style))
    else:
        story.append(Paragraph("Markdown source file not found.", body_style))

    doc.build(story)
    print(f"Created: {pdf_path}")


if __name__ == "__main__":
    main()

