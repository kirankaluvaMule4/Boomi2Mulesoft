from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


def wrap_text(c, text, max_width, font_name="Helvetica", font_size=11):
    words = text.split()
    lines = []
    current = ""
    for word in words:
        trial = (current + " " + word).strip()
        if c.stringWidth(trial, font_name, font_size) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def main():
    workspace = Path(r"c:\Users\Kiran.Kaluva\Documents\Boomi2Mule")
    out_pdf = workspace / "docs" / "DFS_XML_TRAVERSAL_GUIDE.pdf"
    image_path = Path(
        r"c:\Users\Kiran.Kaluva\.cursor\projects\c-Users-Kiran-Kaluva-Documents-Boomi2Mule\assets\c__Users_Kiran.Kaluva_AppData_Roaming_Cursor_User_workspaceStorage_1085e129ba1f8c223201c699ee1dd756_images_image-fce92b49-aa5f-4e20-9ae3-9584a018d5df.png"
    )

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    page_w, page_h = A4
    margin = 50
    y = page_h - margin

    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin, y, "DFS-Based Boomi XML Traversal Guide")
    y -= 28

    c.setFont("Helvetica", 11)
    lines = [
        "This PDF was created to avoid relative image path issues in Markdown.",
        "Algorithm used: Deterministic Branch-Aware DFS for Boomi process XML.",
        "",
        "Flow identified from EmployeeHub_HR_Process_Scheduler:",
        "Start -> Set Properties -> Try/Catch",
        "Try branch: DB Stored Procedure -> Stop",
        "Catch branch: Set Error Property -> Common Process Route -> Stop",
    ]
    max_w = page_w - (2 * margin)
    for line in lines:
        wrapped = wrap_text(c, line, max_w)
        if not wrapped:
            y -= 8
            continue
        for wline in wrapped:
            c.drawString(margin, y, wline)
            y -= 16

    y -= 10
    c.setFont("Helvetica-Bold", 12)
    c.drawString(margin, y, "Flow Screenshot")
    y -= 18

    if image_path.exists():
        img = ImageReader(str(image_path))
        iw, ih = img.getSize()
        usable_w = page_w - (2 * margin)
        usable_h = y - margin
        scale = min(usable_w / iw, usable_h / ih)
        draw_w = iw * scale
        draw_h = ih * scale
        x = margin + (usable_w - draw_w) / 2
        c.drawImage(img, x, y - draw_h, width=draw_w, height=draw_h, preserveAspectRatio=True, anchor="sw")
    else:
        c.setFont("Helvetica", 11)
        c.drawString(margin, y, f"Image not found: {image_path}")

    c.showPage()
    c.save()
    print(f"Created: {out_pdf}")


if __name__ == "__main__":
    main()

