"""Turn transcribed notes into human outputs:
  - build_score_by_hand / build_score : MIDI notes -> 2-staff music21 Score
  - engrave                            : MusicXML -> multi-page A4 PDF (verovio)
  - pdf_to_images                      : PDF -> one JPG/PNG per page
  - make_video                         : MIDI + PDF -> mp4 that PLAYS the score

No MuseScore / LilyPond / cairo / soundfont needed -- everything is pip-only.
"""
from __future__ import annotations
import io, os, subprocess, tempfile
from collections import defaultdict

import numpy as np
import music21 as m21

BLACK_PCS = {1, 3, 6, 8, 10}


# =============================================================== notation
def _quantize(x, grid):
    return round(x / grid) * grid


def _events(notes, bpm, grid, min_dur, t0):
    sec_to_ql = bpm / 60.0
    ev = defaultdict(list)
    for n in notes:
        on = _quantize((n.start - t0) * sec_to_ql, grid)
        dur = max(_quantize((n.end - n.start) * sec_to_ql, grid), min_dur)
        ev[on].append((n.pitch, dur, n.velocity))
    return ev


def _part(events, clef_name, part_name, ts, min_dur):
    part = m21.stream.Part()
    part.partName = part_name
    part.append(m21.clef.TrebleClef() if clef_name == "treble" else m21.clef.BassClef())
    part.append(m21.meter.TimeSignature(ts))
    onsets = sorted(events)
    for i, on in enumerate(onsets):
        group = events[on]
        nxt = onsets[i + 1] if i + 1 < len(onsets) else on + max(d for _, d, _ in group)
        gdur = max(min(min(d for _, d, _ in group), max(nxt - on, min_dur)), min_dur)
        ps = sorted(set(p for p, _, _ in group))
        el = m21.note.Note(ps[0]) if len(ps) == 1 else m21.chord.Chord(ps)
        el.quarterLength = gdur
        part.insert(on, el)
    return part


def _finalize(score, parts, bpm):
    try:
        k = score.analyze("key")
    except Exception:
        k = m21.key.Key("C")
    for part in parts:
        part.insert(0, m21.key.KeySignature(k.sharps))
        if k.sharps < 0:
            for el in part.recurse().notes:
                for p in (el.pitches if el.isChord else [el.pitch]):
                    if p.accidental is not None and p.accidental.alter == 1:
                        p.getEnharmonic(inPlace=True)   # sharp -> flat
    score.makeNotation(inPlace=True)
    parts[0].insert(0, m21.tempo.MetronomeMark(number=round(bpm)))


def build_score_by_hand(rh_notes, lh_notes, bpm, grid=0.25, ts="4/4",
                        title="Transcription", composer="", min_dur=0.25):
    alln = list(rh_notes) + list(lh_notes)
    if not alln:
        raise ValueError("No notes.")
    t0 = min(n.start for n in alln)
    score = m21.stream.Score()
    md = m21.metadata.Metadata(); md.title = title
    if composer:
        md.composer = composer
    score.metadata = md
    rh = _part(_events(rh_notes, bpm, grid, min_dur, t0), "treble", "Piano R.H.", ts, min_dur)
    lh = _part(_events(lh_notes, bpm, grid, min_dur, t0), "bass", "Piano L.H.", ts, min_dur)
    score.insert(0, rh); score.insert(0, lh)
    _finalize(score, [rh, lh], bpm)
    return score


def build_score(midi_path, bpm, grid=0.25, split_pitch=60, ts="4/4",
                title="Transcription", composer="", min_dur=0.25):
    import pretty_midi
    notes = [n for inst in pretty_midi.PrettyMIDI(midi_path).instruments for n in inst.notes]
    if not notes:
        raise ValueError("No notes in MIDI.")
    return build_score_by_hand([n for n in notes if n.pitch >= split_pitch],
                               [n for n in notes if n.pitch < split_pitch],
                               bpm, grid, ts, title, composer, min_dur)


def read_2track(midi_path):
    import pretty_midi
    rh, lh = [], []
    for inst in pretty_midi.PrettyMIDI(midi_path).instruments:
        (rh if inst.name.upper().startswith("R") else lh).extend(inst.notes)
    return rh, lh


# =============================================================== engraving
_VRV = dict(pageWidth=2100, pageHeight=2970)


def engrave(xml_path, pdf_path, scale=38, title=None, subtitle=None):
    import verovio
    from svglib.svglib import svg2rlg
    from reportlab.pdfgen import canvas
    from reportlab.graphics import renderPDF
    from reportlab.lib.pagesizes import A4
    tk = verovio.toolkit()
    # title/subtitle sit ~34/52 pt from the top; reserve enough top margin below
    # them (verovio unit ~0.285 pt, so 340 units ~= 97 pt) so the first system
    # never collides with the title block.
    tk.setOptions({**_VRV, "scale": scale, "adjustPageHeight": False, "breaks": "auto",
                   "header": "none", "footer": "none", "pageMarginLeft": 80,
                   "pageMarginRight": 80, "pageMarginTop": 340 if title else 100,
                   "pageMarginBottom": 80, "spacingStaff": 14, "spacingLinear": 0.4, "spacingNonLinear": 0.65, "spacingSystem": 10})
    from xml.etree import ElementTree as ET
    doc = ET.parse(xml_path)
    # The subtitle already supplies tempo. Avoid unsupported music text glyphs in svglib.
    for measure in doc.findall(".//measure"):
        for direction in measure.findall("direction"):
            if direction.find(".//metronome") is not None:
                measure.remove(direction)
    if not tk.loadData(ET.tostring(doc.getroot(), encoding="unicode")):
        raise RuntimeError(f"Verovio failed to load {xml_path}")
    n_pages = tk.getPageCount()
    PAD = 10
    c = canvas.Canvas(pdf_path, pagesize=A4)
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))
    c.setTitle(title or "Piano")
    for pg in range(1, n_pages + 1):
        d = svg2rlg(io.StringIO(tk.renderToSVG(pg)))
        pw, ph = d.width + PAD, d.height
        c.setPageSize((pw, ph))
        renderPDF.draw(d, c, PAD, 0)
        if pg == 1 and title:
            c.setFont("HeiseiMin-W3", 17); c.drawCentredString(pw / 2, ph - 40, title)
            if subtitle:
                c.setFont("Helvetica-Oblique", 9.5); c.drawCentredString(pw / 2, ph - 58, subtitle)
        c.setFont("Helvetica", 9)
        c.drawCentredString(pw/2, 12, str(pg))
        c.showPage()
    c.save()
    return n_pages


def pdf_to_images(pdf_path, outdir=None, fmt="jpg", dpi=216, quality=92):
    import pypdfium2 as pdfium
    fmt = fmt.lower().lstrip("."); pil_fmt = "JPEG" if fmt in ("jpg", "jpeg") else fmt.upper()
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    outdir = outdir or os.path.dirname(os.path.abspath(pdf_path))
    os.makedirs(outdir, exist_ok=True)
    pdf = pdfium.PdfDocument(pdf_path)
    written = []
    for i in range(len(pdf)):
        img = pdf[i].render(scale=dpi / 72.0, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB")
        out = os.path.join(outdir, f"{base}_p{i + 1}.{fmt}")
        img.save(out, pil_fmt, quality=quality, optimize=True) if pil_fmt == "JPEG" else img.save(out, pil_fmt)
        written.append(out)
    return written


# ========================================================= playback video
FS = 44100
HARMONICS = [(1, 1.0), (2, 0.5), (3, 0.30), (4, 0.18), (5, 0.10), (6, 0.06)]


def synth_midi(midi_path, wav_path, lead=0.3, tail=1.2):
    """Dependency-free additive piano-ish synth: harmonics + per-note decay."""
    import pretty_midi, soundfile as sf
    notes = [n for inst in pretty_midi.PrettyMIDI(midi_path).instruments for n in inst.notes]
    t0 = min(n.start for n in notes)
    total = max(n.end for n in notes) - t0 + lead + tail
    buf = np.zeros(int(total * FS) + FS, dtype=np.float32)
    for n in notes:
        f = 440.0 * 2 ** ((n.pitch - 69) / 12.0)
        L = int((n.end - n.start) * FS)
        if L <= 1:
            continue
        t = np.arange(L) / FS
        env = np.exp(-t / (0.35 + (108 - n.pitch) * 0.012))
        a = max(1, min(int(0.006 * FS), L)); env[:a] *= np.linspace(0, 1, a)
        r = max(1, min(int(0.04 * FS), L)); env[-r:] *= np.linspace(1, 0, r)
        wave = np.zeros(L, dtype=np.float32)
        for k, amp in HARMONICS:
            if f * k < FS / 2:
                wave += amp * np.sin(2 * np.pi * f * k * t).astype(np.float32)
        s = int((n.start - t0 + lead) * FS)
        buf[s:s + L] += wave * env * (0.25 + 0.75 * n.velocity / 127.0)
    buf /= (np.max(np.abs(buf)) + 1e-9)
    buf = np.tanh(buf * 1.3) / np.tanh(1.3) * 0.92
    sf.write(wav_path, buf, FS)
    return len(buf) / FS


def _pdf_to_tall(pdf_path, png_path, scale=2.0, gap=40):
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops
    def trim(img, margin=20):
        bbox = ImageChops.difference(img, Image.new("RGB", img.size, (255, 255, 255))).getbbox()
        if not bbox:
            return img
        return img.crop((0, max(0, bbox[1] - margin), img.width, min(img.height, bbox[3] + margin)))
    pdf = pdfium.PdfDocument(pdf_path)
    pages = [trim(pdf[i].render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert("RGB"))
             for i in range(len(pdf))]
    w = max(p.width for p in pages); w -= w % 2
    tall_h = sum(p.height for p in pages) + gap * (len(pages) - 1)
    tall = Image.new("RGB", (w, tall_h), (255, 255, 255))
    y = 0
    for p in pages:
        tall.paste(p, ((w - p.width) // 2, y)); y += p.height + gap
    tall.save(png_path)
    winH = min(int(pages[0].height * 1.15), tall_h)
    return w, winH - (winH % 2), tall_h


def make_video(midi_path, pdf_path, out_mp4):
    tmp = tempfile.mkdtemp()
    wav, tall = os.path.join(tmp, "a.wav"), os.path.join(tmp, "t.png")
    dur = synth_midi(midi_path, wav)
    W, winH, tallH = _pdf_to_tall(pdf_path, tall)
    maxy = max(1, tallH - winH)
    vf = f"crop={W}:{winH}:0:'min({maxy}\\,{maxy}*t/{max(dur - 0.5, 1):.3f})'"
    subprocess.run(["ffmpeg", "-y", "-loop", "1", "-framerate", "30", "-i", tall, "-i", wav,
                    "-filter_complex", f"[0:v]{vf},format=yuv420p[v]", "-map", "[v]", "-map", "1:a",
                    "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", out_mp4],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return dur
