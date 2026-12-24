"""PDF report. Unapproved versions carry a watermark and the disclaimer on every page."""
import io
from xml.sax.saxutils import escape

import numpy as np
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, Image, KeepTogether, PageTemplate, Paragraph, Spacer, Table, TableStyle
from scipy import ndimage as ndi

NAVY, TEAL, GREY, LINE = colors.HexColor("#0f2438"), colors.HexColor("#0b7a75"), colors.HexColor("#51606e"), colors.HexColor("#d5dce2")
B = ParagraphStyle("b", fontName="Helvetica", fontSize=9.2, leading=13, textColor=colors.HexColor("#1b2733"))
S = ParagraphStyle("s", parent=B, fontSize=7.8, leading=10.5, textColor=GREY)
H = ParagraphStyle("h", parent=B, fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=NAVY, spaceBefore=11, spaceAfter=4, keepWithNext=1)
SK = ParagraphStyle("sk", parent=S, keepWithNext=1)
T = ParagraphStyle("t", parent=B, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY)


def p(t, st=B):
    return Paragraph(escape(str(t)), st)


def grid(rows, widths, head=True):
    t = Table([[c if not isinstance(c, str) else p(c, S if head and i == 0 else B) for c in r] for i, r in enumerate(rows)], colWidths=widths, repeatRows=1 if head else 0)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def slice_rgb(v, mask, c, axis, sp, overlay=True, heat=None, size=300) -> np.ndarray:
    i = int(np.clip(round(c[axis]), 0, v.shape[axis] - 1))
    hi = np.percentile(v[v > 0], 99.7) if (v > 0).any() else 1
    a = np.clip(np.take(v, i, axis) / hi, 0, 1)
    rgb = np.repeat(a[..., None], 3, -1)
    if heat is not None:
        h = np.take(heat, i, axis)[..., None] / 255
        rgb = rgb * (1 - .65 * h) + .65 * h * np.array([1.0, .75, .1])
    if overlay:
        m = np.take(mask, i, axis)
        for sel, col in ((m == 200, (.94, .59, .24)), ((m > 0) & (m < 200), (.9, .2, .2))):
            edge = sel & ~ndi.binary_erosion(sel)
            rgb[sel] = rgb[sel] * .72 + np.array(col) * .28
            rgb[edge] = col
    rgb = np.transpose(rgb, (1, 0, 2))[::-1, ::-1]  # radiological display
    ax = [k for k in range(3) if k != axis]
    w, h = v.shape[ax[0]] * sp[ax[0]], v.shape[ax[1]] * sp[ax[1]]
    k = size / max(w, h)
    return np.asarray(PILImage.fromarray((rgb * 255).astype(np.uint8)).resize((max(1, int(w * k)), max(1, int(h * k))), PILImage.BICUBIC))


def picture_rgb(v, mask, overlay=True):
    hi = float(np.percentile(v, 99.8)) or 1.0
    rgb = np.repeat(np.clip(v / hi, 0, 1)[..., None], 3, 2)
    if overlay:
        for n in np.unique(mask[mask > 0]):
            sel = mask == n
            edge = sel & ~ndi.binary_erosion(sel, iterations=max(1, min(v.shape) // 250))
            rgb[sel] = rgb[sel] * .75 + np.array((.9, .2, .2)) * .25
            rgb[edge] = (.9, .2, .2)
    im = PILImage.fromarray((rgb * 255).astype(np.uint8))
    im.thumbnail((700, 700))
    return np.asarray(im)


def doctor_said(x: dict, approved: bool) -> str:
    """The doctor's own answer, or that the AI's answer was signed as it stands."""
    if x["clinician"] is not None:
        return "Changed to " + ("present" if x["clinician"] else "absent")
    return ("Accepted" if approved else "Not reviewed yet") if x["ai"] in ("seen", "not_seen") else "Not assessed"


def _img(rgb, w):
    f = io.BytesIO()
    PILImage.fromarray(rgb).save(f, "PNG")
    f.seek(0)
    return Image(f, w, w * rgb.shape[0] / rgb.shape[1])


def render(content: dict, meta: dict, images: list[tuple[str, list[np.ndarray]]], treatment: list[dict]) -> bytes:
    approved = meta["status"] == "approved"
    buf = io.BytesIO()

    def deco(cv, doc):
        cv.saveState()
        if not approved:
            cv.setFillColor(colors.Color(.75, .1, .1, alpha=.06))
            cv.setFont("Helvetica-Bold", 62)
            cv.translate(A4[0] / 2, A4[1] / 2)
            cv.rotate(52)
            cv.drawCentredString(0, 0, "REJECTED" if meta["status"] == "rejected" else "NOT APPROVED")
            cv.restoreState()
            cv.saveState()
        cv.setFont("Helvetica-Bold" if not approved else "Helvetica", 7.6)
        cv.setFillColor(colors.HexColor("#a32020") if not approved else GREY)
        cv.drawString(18 * mm, 11 * mm, content["disclaimer"] if not approved else "Approved by a doctor. AI-assisted research prototype, not a validated diagnostic device.")
        cv.setFillColor(GREY)
        cv.setFont("Helvetica", 7.6)
        cv.drawRightString(A4[0] - 18 * mm, 11 * mm, f"{meta['number']}  v{meta['version']}  page {doc.page}")
        cv.restoreState()

    doc = BaseDocTemplate(buf, pagesize=A4, title=f"NEO report {meta['number']}", author="NEO", leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=19 * mm)
    doc.addPageTemplates(PageTemplate(frames=[Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, 0, 0, 0, 0)], onPage=deco))
    W = doc.width
    pt, im, fi = content["patient"], content["imaging"], content["findings"]
    e = [p("Brain imaging report", T), p(f"NEO  |  {meta['number']}  |  Version {meta['version']}  |  Status: {meta['status']}", S), Spacer(1, 6)]
    if not approved:
        e.append(Table([[p(content["disclaimer"], ParagraphStyle("w", parent=B, fontName="Helvetica-Bold", textColor=colors.HexColor("#8f1d1d")))]], colWidths=[W],
                       style=[("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fbeaea")), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    if "DEMONSTRATION DATA" in content["provenance"]:
        e += [Spacer(1, 4), p(content["provenance"] + ".", ParagraphStyle("syn", parent=S, fontName="Helvetica-Bold", textColor=colors.HexColor("#8a5a00")))]
    w = content.get("wording") or {}
    e.append(p(content["origin"] + (f" The impression was worded by a language model ({w['model']}) from the measured facts and checked against them." if w.get("used") else ""), S))
    e += [p("Clinical impression", H), p(content["impression"])]
    if content.get("clinician_comments"):
        e += [Spacer(1, 3), p("Clinician comments: " + content["clinician_comments"])]
    e += [p("Patient and study", H), grid([["Patient ID", pt["id"], "Study date", pt["study_date"]], ["Age", str(pt["age"] if pt["age"] is not None else "Not recorded"), "Modality", pt["modality"]],
                                            ["Sex", pt["sex"] or "Not recorded", "Clinician", pt["clinician"]],
                                            ["Sequence", im["sequence"], "Image quality", im["quality"] or "Not assessed"],
                                            ["Voxel size", "Not known: single picture" if fi.get("picture") else " x ".join(f"{x:g}" for x in im["spacing_mm"]) + " mm", "Missing sequences", ", ".join(m["sequence"] for m in im["missing"]) or "None"]],
                                           [W * .15, W * .35, W * .18, W * .32], head=False)]
    e.append(p("History: " + ("; ".join(pt["history"]) if pt["history"] else "not recorded") + ".", B))
    e.append(p("Findings", H))
    if fi["lesions"] and fi.get("picture"):
        score = lambda u: f"{u['mean_score']:.2f} (spread {u['pass_std']:.3f})" if u.get("mean_score") is not None else "Drawn by clinician"  # noqa: E731
        e += [grid([["#", "Where", "Share of the head shown", "Model score"]] + [[str(x["label"]), x["location"], f"{x['features'].get('share_pct', 0):.1f}%", score(x["uncertainty"])] for x in fi["lesions"]], [W * .06, W * .38, W * .28, W * .28]),
              p(f"A picture has no scale, so no size is given. Taken out by the doctor: {fi['rejected']}. Model scores are uncalibrated and are not the probability of a tumour.", S)]
    elif fi["lesions"]:
        rows = [["#", "Location (geometric)", "Volume", "Max diameter", "Rim / core", "Model score"]]
        for x in fi["lesions"]:
            u = x["uncertainty"]
            rows.append([str(x["label"]), x["location"], f"{x['volume_ml']:.2f} mL", f"{x['max_diameter_mm']:.1f} mm", str(x["features"].get("rim_to_core") or "-"),
                         f"{u['mean_score']:.2f} (spread {u['pass_std']:.3f})" if u.get("mean_score") is not None else "Drawn by clinician"])
        e += [grid(rows, [W * .05, W * .33, W * .13, W * .15, W * .13, W * .21]),
              p(f"Edema: {fi['edema_ml']:.2f} mL. Taken out by the doctor: {fi['rejected']}. Model scores are uncalibrated and are not the probability of a tumour.", S)]
    else:
        e.append(p("No tumour area is outlined."))
    if fi.get("imaging_signs"):
        said = {"seen": "Seen", "not_seen": "Not seen", "unclear": "Unclear", "not_assessable": "Cannot assess", None: "Not checked"}
        e += [Spacer(1, 5), grid([["Finding", "AI answer", "Measurement", "Doctor"]] + [[x["label"], said[x["ai"]], x["measure"] or "-",
              doctor_said(x, approved)] for x in fi["imaging_signs"]], [W * .32, W * .15, W * .33, W * .20]),
              p("The doctor's answer counts. The AI measures these findings on the outline, using fixed rules.", S)]
    ch = content.get("comparison")
    if ch:
        pct = f"{ch['change_pct']:+.0f}%" if ch["change_pct"] is not None else "not calculated"
        e += [p("Change since the earlier scan", H), grid([["", ch["earlier_date"], pt["study_date"], "Change"], ["Tumour volume", f"{ch['baseline_total_ml']:.2f} mL", f"{ch['current_total_ml']:.2f} mL", pct]], [W * .25, W * .25, W * .25, W * .25]),
              p(f"{ch['summary']} {ch['note']}", S)]
    for title, ims in images:
        w = min(W / len(ims) - 6, 56 * mm)
        e.append(KeepTogether([Spacer(1, 6), p(title, S), Spacer(1, 2), Table([[_img(a, w) for a in ims]], colWidths=[w + 6] * len(ims), hAlign="LEFT", style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])]))
    refs = {r["id"]: i + 1 for i, r in enumerate(content["references"])}
    cite = lambda cs: " " + "".join(f"[{refs[k]}]" for k in dict.fromkeys(c.split('#')[0] for c in cs) if k in refs) if cs else ""  # noqa: E731
    if content["differential"]:
        e += [p("Other possible causes", H), p("Listed for review. The order does not imply likelihood.", SK)]
        join = lambda xs: "; ".join(x["text"].rstrip(".") + cite(x["citations"]) for x in xs) or "None recorded"  # noqa: E731
        e.append(grid([["Possibility", "Supporting", "Conflicting", "Would help"]] + [[d["name"], join(d["supporting"]), join(d["conflicting"]), join(d["needed"])] for d in content["differential"]],
                      [W * .20, W * .28, W * .23, W * .29]))
    ds = content.get("diagnosis_steps")
    if ds:
        e += [p("Steps to a diagnosis", H), grid([["Step", "Status", "Recorded"]] + [[i["label"] + cite(i["citations"]), "Done" if i["state"] == "done" else "Open", i["detail"]] for i in ds["items"]], [W * .46, W * .12, W * .42]), p(ds["note"], S)]
    e.append(p("Guideline passages for the doctor to consider", H))
    if treatment:
        e.append(grid([["Type", "Passage", "Why shown", "Doctor"]] + [[t["kind"].capitalize(), t["text"] + cite(t["citations"]), t["why"] or "", {"pending": "Not reviewed yet", "approved": "Accepted", "rejected": "Taken out"}[t["status"]]] for t in treatment],
                      [W * .12, W * .50, W * .20, W * .18]))
    e.append(p("Not a prescription. No dose or regimen has been calculated.", S))
    e.append(p("Missing information and limitations", H))
    for x in ([f"Missing clinical information: {', '.join(content['missing_information'])}."] if content["missing_information"] else []) + im["limitations"] + [
            f"{m['sequence']} not available: {m['effect']}." for m in im["missing"]] + [f"Safety check: {i['text']}" for i in content["safety"] if i["severity"] != "info"]:
        e.append(p("-  " + x, B))
    e.append(p("Model versions: " + ("; ".join(f"{m['name']} {m['version']} (trained on {m['training_data']})" for m in fi["models"]) or "none used") +
               f". Segmentation version {fi['segmentation_version']} ({fi['segmentation_source']}).", S))
    e.append(p("Approval and version history", H))
    ap = meta.get("approval")
    e.append(p(f"{ap['decision'].capitalize()} by {ap['by']} on {ap['at']}. {ap['comment']}" if ap else "Not yet reviewed."))
    e.append(grid([["Version", "Date", "By", "Note"]] + [[str(x["version"]), x["at"], x["by"], x["note"]] for x in meta["history"]], [W * .1, W * .22, W * .26, W * .42]))
    if content["references"]:
        e.append(p("References", H))
        for r in content["references"]:
            e.append(p(f"[{refs[r['id']]}] {r['title']}. {r['organisation']}, {r['year']}. {r['url']}" + (" (superseded edition)" if r["status"] == "superseded" else "") + f" Basis: {r['read_level']}.", S))
    doc.build(e)
    return buf.getvalue()
