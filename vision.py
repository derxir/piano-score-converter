"""Computer vision for keyboard videos (Synthesia / Pianella-Piano style).

Three jobs:
  1. calibrate the on-screen keyboard  -> pixel-x <-> MIDI pitch map
  2. track both hands across the video  -> per-frame left/right fingertip spans
  3. fuse audio notes with 1+2          -> assign every note to its real hand

Plus make_verify_overlay() to draw the assignment onto real frames to check it.
"""
from __future__ import annotations
import json, os
import numpy as np
import cv2

A0, C8 = 21, 108                 # MIDI range of an 88-key piano
BLACK_PCS = {1, 3, 6, 8, 10}
TIPS = [4, 8, 12, 16, 20]        # thumb..pinky fingertip landmarks
MODEL = os.path.join(os.path.dirname(__file__), "models", "hand_landmarker.task")


# ------------------------------------------------------------------ calibration
def median_frame(video_path, n_samples=60, lo=0.15, hi=0.9):
    """Temporal median frame: moving hands/notes average out -> clean keyboard."""
    cap = cv2.VideoCapture(video_path)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    idxs = np.linspace(int(n * lo), int(n * hi), n_samples).astype(int)
    frames = []
    for i in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, fr = cap.read()
        if ok:
            frames.append(fr)
    cap.release()
    return np.median(np.stack(frames), axis=0).astype(np.uint8)


def find_strike_line(med):
    # the glowing strike line is the brightest coloured horizontal row in the
    # lower-middle of the frame; search a band scaled to the frame height so this
    # works at any resolution (720p, 1080p, ...).
    H = med.shape[0]
    b, g, r = med[:, :, 0].astype(int), med[:, :, 1].astype(int), med[:, :, 2].astype(int)
    glow = np.abs(b - r) + np.abs(g - r)          # any strongly-coloured (non-grey) row
    lo, hi = int(H * 0.42), int(H * 0.70)
    band = glow[lo:hi, :].mean(axis=1)
    return lo + int(band.argmax())


def strike_line_extent(med, strike_y):
    b, g, r = med[:, :, 0].astype(int), med[:, :, 1].astype(int), med[:, :, 2].astype(int)
    glow = (np.abs(b - r) + np.abs(g - r))[strike_y - 3: strike_y + 4, :].mean(axis=0)
    glow = np.convolve(glow, np.ones(9) / 9, mode="same")
    bright = np.where(glow > glow.max() * 0.4)[0]
    return float(bright.min()), float(bright.max())


def detect_black_centers(med, strike_y):
    H, W = med.shape[:2]
    sy, sx = H / 1080.0, W / 1920.0                 # scale pixel constants to resolution
    gray = cv2.cvtColor(med, cv2.COLOR_BGR2GRAY).astype(float)
    band = gray[strike_y + int(25 * sy): strike_y + int(95 * sy), :].mean(axis=0)
    band = (band - band.min()) / (band.max() - band.min() + 1e-9)
    dark, centers, x, n = band < 0.45, [], 0, len(band)
    lo_w, hi_w = max(4, int(8 * sx)), int(45 * sx)
    while x < n:
        if dark[x]:
            x0 = x
            while x < n and dark[x]:
                x += 1
            if lo_w <= (x - x0) <= hi_w:
                centers.append((x0 + x) / 2.0)
        else:
            x += 1
    return centers


def key_center_x(m, x_left, step):
    count = sum(1 for k in range(A0, m) if (k % 12) not in BLACK_PCS)  # whites strictly left
    return x_left + (count * step if (m % 12) in BLACK_PCS else (count + 0.5) * step)


def build_calibration(video_path, out_json, overlay_path=None):
    med = median_frame(video_path)
    strike_y = find_strike_line(med)
    x_left, x_right = strike_line_extent(med, strike_y)
    step = (x_right - x_left) / 52.0
    key_x = {m: key_center_x(m, x_left, step) for m in range(A0, C8 + 1)}

    centers = detect_black_centers(med, strike_y)
    pred = np.array([key_x[m] for m in range(A0, C8 + 1) if (m % 12) in BLACK_PCS])
    errs = [float(np.min(np.abs(pred - c))) for c in centers] if centers else []
    calib = {"video": video_path, "strike_y": int(strike_y), "x_left": x_left,
             "x_right": x_right, "step": step, "n_black_detected": len(centers),
             "black_fit_median_err_px": float(np.median(errs)) if errs else -1.0,
             "key_x": {str(k): float(v) for k, v in key_x.items()},
             "frame_w": int(med.shape[1]), "frame_h": int(med.shape[0])}
    with open(out_json, "w") as f:
        json.dump(calib, f, indent=1)

    if overlay_path:
        ov = med.copy()
        cv2.line(ov, (0, strike_y), (ov.shape[1], strike_y), (0, 0, 255), 2)
        for m in range(A0, C8 + 1):
            x = int(key_x[m]); black = (m % 12) in BLACK_PCS
            cv2.line(ov, (x, strike_y), (x, strike_y + (60 if black else 110)),
                     (0, 0, 255) if black else (0, 200, 0), 1)
            if m % 12 == 0:
                cv2.putText(ov, f"C{m//12 - 1}", (x - 8, strike_y + 130),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        cv2.imwrite(overlay_path, ov)
    return calib


# --------------------------------------------------------------- hand tracking
def track_hands(video_path, out_npz, fps_sample=12.0, model_path=MODEL):
    import mediapipe as mp
    from mediapipe.tasks.python import vision, BaseOptions
    lm = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=model_path),
        running_mode=vision.RunningMode.VIDEO, num_hands=2,
        min_hand_detection_confidence=0.3, min_hand_presence_confidence=0.3,
        min_tracking_confidence=0.3))

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    stride = max(1, int(round(fps / fps_sample)))
    ts, Lx, Rx, Lspan, Rspan = [], [], [], [], []
    i = 0
    while cap.grab():
        if i % stride == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            t = i / fps
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = lm.detect_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)),
                int(t * 1000))
            hands = []
            for hlm in (res.hand_landmarks or []):
                tip = np.array([hlm[k].x for k in TIPS]) * W
                hands.append((float(np.median(tip)), float(tip.min()), float(tip.max())))
            hands.sort()
            ts.append(t)
            if len(hands) >= 2:
                Lx.append(hands[0][0]); Rx.append(hands[-1][0])
                Lspan.append(hands[0][1:]); Rspan.append(hands[-1][1:])
            elif len(hands) == 1:
                cx = hands[0][0]
                left = cx < W / 2
                Lx.append(cx if left else np.nan); Rx.append(np.nan if left else cx)
                Lspan.append(hands[0][1:] if left else (np.nan, np.nan))
                Rspan.append((np.nan, np.nan) if left else hands[0][1:])
            else:
                Lx.append(np.nan); Rx.append(np.nan)
                Lspan.append((np.nan, np.nan)); Rspan.append((np.nan, np.nan))
        i += 1
    cap.release()
    out = dict(t=np.array(ts), Lx=np.array(Lx), Rx=np.array(Rx),
               Lspan=np.array(Lspan), Rspan=np.array(Rspan), fps=fps, W=W)
    np.savez(out_npz, **out)
    return out


# ------------------------------------------------------------------ fusion
def _smooth_nan(a, k=5):
    a = a.astype(float); out = a.copy(); n = len(a)
    for i in range(n):
        w = a[max(0, i - k):min(n, i + k + 1)]
        w = w[~np.isnan(w)]
        if len(w):
            out[i] = np.median(w)
    idx = np.where(~np.isnan(out))[0]
    if len(idx):
        out[:idx[0]] = out[idx[0]]; out[idx[-1] + 1:] = out[idx[-1]]
        for i in range(1, n):
            if np.isnan(out[i]):
                out[i] = out[i - 1]
    return out


class _HandLookup:
    def __init__(self, npz_path):
        d = np.load(npz_path)
        self.t = d["t"]
        self.L_lo = _smooth_nan(d["Lspan"][:, 0]); self.L_hi = _smooth_nan(d["Lspan"][:, 1])
        self.R_lo = _smooth_nan(d["Rspan"][:, 0]); self.R_hi = _smooth_nan(d["Rspan"][:, 1])
        self.Lx = _smooth_nan(d["Lx"]); self.Rx = _smooth_nan(d["Rx"])

    def at(self, t):
        i = int(np.clip(np.searchsorted(self.t, t), 0, len(self.t) - 1))
        return (self.L_lo[i], self.L_hi[i], self.R_lo[i], self.R_hi[i], self.Lx[i], self.Rx[i])


def _dist(x, lo, hi):
    if np.isnan(lo) or np.isnan(hi):
        return np.inf
    return lo - x if x < lo else (x - hi if x > hi else 0.0)


def assign_hands(midi_path, calib_path, hands_path, out_midi):
    import pretty_midi
    calib = json.load(open(calib_path))
    key_x = {int(k): v for k, v in calib["key_x"].items()}
    hands = _HandLookup(hands_path)
    notes = sorted((n for inst in pretty_midi.PrettyMIDI(midi_path).instruments
                    for n in inst.notes), key=lambda n: (n.start, n.pitch))
    rh, lh, agree = [], [], 0
    for n in notes:
        kx = key_x.get(n.pitch, np.interp(n.pitch, [21, 108], [calib["x_left"], calib["x_right"]]))
        L_lo, L_hi, R_lo, R_hi, Lx, Rx = hands.at(n.start)
        dL, dR = _dist(kx, L_lo, L_hi), _dist(kx, R_lo, R_hi)
        if dL == np.inf and dR == np.inf:
            hand = "R" if n.pitch >= 60 else "L"
        elif dL == 0 and dR == 0:
            hand = "L" if abs(kx - Lx) <= abs(kx - Rx) else "R"
        else:
            hand = "L" if dL < dR else "R"
        if (hand == "L") == (n.pitch < 60):
            agree += 1
        (rh if hand == "R" else lh).append(n)

    out = pretty_midi.PrettyMIDI()
    ri = pretty_midi.Instrument(program=0, name="RH"); ri.notes = rh
    li = pretty_midi.Instrument(program=0, name="LH"); li.notes = lh
    out.instruments = [ri, li]
    out.write(out_midi)
    return {"total": len(notes), "RH": len(rh), "LH": len(lh),
            "vision_vs_pitchsplit_agree_pct": round(100 * agree / max(len(notes), 1), 1)}


# ------------------------------------------------------------- verification
def make_verify_overlay(video_path, calib_path, hands_path, split_midi, times, outdir):
    import pretty_midi
    calib = json.load(open(calib_path))
    key_x = {int(k): v for k, v in calib["key_x"].items()}
    sy = calib["strike_y"]
    d = np.load(hands_path); ht, Lsp, Rsp = d["t"], d["Lspan"], d["Rspan"]
    pm = pretty_midi.PrettyMIDI(split_midi)
    rh = [n for inst in pm.instruments if inst.name.upper().startswith("R") for n in inst.notes]
    lh = [n for inst in pm.instruments if inst.name.upper().startswith("L") for n in inst.notes]
    cap = cv2.VideoCapture(video_path); fps = cap.get(cv2.CAP_PROP_FPS)
    written = []
    for t in times:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps)); ok, fr = cap.read()
        if not ok:
            continue
        cv2.line(fr, (0, sy), (fr.shape[1], sy), (255, 255, 0), 1)
        i = int(np.clip(np.searchsorted(ht, t), 0, len(ht) - 1))
        for span, col, lab in ((Lsp[i], (0, 0, 255), "LEFT"), (Rsp[i], (0, 140, 255), "RIGHT")):
            if not np.isnan(span[0]):
                cv2.rectangle(fr, (int(span[0]), sy - 40), (int(span[1]), sy - 10), col, 2)
                cv2.putText(fr, lab, (int(span[0]), sy - 46), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
        for notes, col in ((rh, (0, 220, 0)), (lh, (0, 0, 255))):
            for n in notes:
                if n.start <= t <= n.end:
                    x = int(key_x.get(n.pitch, 0))
                    cv2.circle(fr, (x, sy + 8), 7, col, -1)
        out = os.path.join(outdir, f"verify_{int(t)}.jpg")
        cv2.imwrite(out, fr); written.append(out)
    cap.release()
    return written
