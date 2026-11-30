from docx import Document
from pathlib import Path

path = Path(r"C:\Users\Lenovo\Desktop\关于“具身智控·慧眼分拣”AI机械臂视觉语音协同项目的实施方案.docx")
doc = Document(str(path))
lines = []
for paragraph in doc.paragraphs:
    text = paragraph.text.strip()
    if text:
        style = paragraph.style.name if paragraph.style else ""
        lines.append(f"[{style}] {text}")
for ti, table in enumerate(doc.tables, 1):
    lines.append(f"\n=== TABLE {ti} ===")
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " / ") for cell in row.cells]
        lines.append(" | ".join(cells))
out = Path(r"D:\机械臂操控系统\artifacts\plan_docx_text.txt")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(lines), encoding="utf-8")
print("WROTE", out, "chars", len("\n".join(lines)), "tables", len(doc.tables))
