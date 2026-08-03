#!/usr/bin/env python3
"""Piano video -> sheet music PDF (+ optional playback mp4 / page JPGs).

Default (vision) mode, for videos that SHOW the keyboard + hands
(Synthesia / Pianella-Piano style):
  * ByteDance high-resolution piano transcription (piano-specific, ~0.97 note F1)
  * calibrate the on-screen keyboard, track both hands (MediaPipe), and assign
    every note to the hand that physically played it  (staff = real hand)
  * tempo by fitting onsets to a 16th-note grid (robust vs the audio beat-tracker)

Audio-only mode (--audio-only), for any audio/video:
  * Spotify basic-pitch transcription, hands split by a fixed pitch break point

Examples:
  python transcribe.py "video.mp4"                     # PDF (vision)
  python transcribe.py "video.mp4" --video --jpg       # + playback mp4 + JPGs
  python transcribe.py "song.mp3" --audio-only         # audio-only fallback
"""
from __future__ import annotations
import argparse, glob, os, subprocess, sys, warnings
warnings.filterwarnings("ignore")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import numpy as np
import scipy.signal, scipy.signal.windows
if not hasattr(scipy.signal, "gaussian"):                 # scipy>=1.13 moved it
    scipy.signal.gaussian = scipy.signal.windows.gaussian

import vision, sheet

CHECKPOINT = os.path.expanduser(
    "~/piano_transcription_inference_data/note_F1=0.9677_pedal_F1=0.9186.pth")
CKPT_URL = "https://zenodo.org/record/4034264/files/CRNN_note_F1%3D0.9677_pedal_F1%3D0.9186.pth?download=1"


def log(m): print(f"[transcribe] {m}", flush=True)


def extract_audio(video, wav, sr):
    log(f"extracting audio @ {sr} Hz")
    subprocess.run(["ffmpeg", "-y", "-i", video, "-vn", "-ac", "1", "-ar", str(sr),
                    "-c:a", "pcm_s16le", wav], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------------------------------------------------------------- transcription
def transcribe_bytedance(wav16k, out_mid):
    if not (os.path.exists(CHECKPOINT) and os.path.getsize(CHECKPOINT) > 1.6e8):
        os.makedirs(os.path.dirname(CHECKPOINT), exist_ok=True)
        log("downloading ByteDance checkpoint (~170MB, one-time)")
        subprocess.run(["curl", "-sSL", "-o", CHECKPOINT, CKPT_URL], check=True)
    import soundfile as sf
    from piano_transcription_inference import PianoTranscription
    audio = sf.read(wav16k)[0].astype(np.float32)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    log("running ByteDance piano transcription (CPU)...")
    PianoTranscription(device="cpu").transcribe(audio, out_mid)


def transcribe_basicpitch(wav, out_mid):
    from basic_pitch.inference import predict
    import basic_pitch
    onnx = glob.glob(os.path.join(os.path.dirname(basic_pitch.__file__),
                                  "saved_models", "**", "nmp.onnx"), recursive=True)[0]
    log("running basic-pitch transcription (ONNX)...")
    _, midi, _ = predict(wav, onnx, onset_threshold=0.5, frame_threshold=0.3,
                         minimum_note_length=90, minimum_frequency=27.5,
                         maximum_frequency=4186.0, melodia_trick=True)
    midi.write(out_mid)


def detect_tempo(onsets, lo=65.0, hi=180.0, step=0.5):
    """BPM whose 16th-note grid best fits the onset times."""
    o = np.asarray(sorted(onsets))
    best = (120.0, 1e9)
    for bpm in np.arange(lo, hi + step, step):
        ql = (o - o[0]) * bpm / 60.0
        res = float(np.mean(np.abs(ql - np.round(ql * 4) / 4)))
        if res < best[1]:
            best = (float(bpm), res)
    return best


# ---------------------------------------------------------------- orchestration
def main():
    ap = argparse.ArgumentParser(description="Piano video -> sheet music PDF")
    ap.add_argument("video")
    ap.add_argument("--out", help="output PDF (default <video>.sheet.pdf)")
    ap.add_argument("--audio-only", action="store_true", help="basic-pitch + pitch split (no vision)")
    ap.add_argument("--video", dest="playback", action="store_true", help="also render a playback mp4")
    ap.add_argument("--jpg", action="store_true", help="also export one JPG per page")
    ap.add_argument("--bpm", type=float, default=None, help="force tempo (default: auto)")
    ap.add_argument("--grid", type=float, default=0.25)
    ap.add_argument("--ts", default="4/4")
    ap.add_argument("--scale", type=int, default=38)
    ap.add_argument("--split", type=int, default=60, help="pitch split point (audio-only)")
    ap.add_argument("--title", default=None)
    ap.add_argument("--composer", default="")
    ap.add_argument("--hand-fps", type=float, default=12.0)
    ap.add_argument("--fresh", action="store_true", help="recompute cached intermediates")
    a = ap.parse_args()

    video = os.path.abspath(os.path.expanduser(a.video))
    if not os.path.isfile(video):
        log(f"ERROR no such file: {video}"); return 2
    base = os.path.splitext(os.path.basename(video))[0]
    out_pdf = os.path.abspath(os.path.expanduser(a.out)) if a.out \
        else os.path.join(os.path.dirname(video), base + ".sheet.pdf")
    wdir = os.path.splitext(out_pdf)[0] + ".work"; os.makedirs(wdir, exist_ok=True)
    title = a.title or base
    xml = os.path.splitext(out_pdf)[0] + ".musicxml"
    out_mid = os.path.splitext(out_pdf)[0] + ".mid"
    stale = lambda p: a.fresh or not os.path.exists(p)

    if a.audio_only:
        wav = os.path.join(wdir, "audio.wav")
        extract_audio(video, wav, 44100)
        transcribe_basicpitch(wav, out_mid)
        import pretty_midi
        onsets = [n.start for i in pretty_midi.PrettyMIDI(out_mid).instruments for n in i.notes]
        bpm = a.bpm or round(detect_tempo(onsets)[0]); log(f"tempo: {bpm} BPM")
        score = sheet.build_score(out_mid, bpm, a.grid, a.split, a.ts, title, a.composer)
        sub = f"Audio-only (basic-pitch)   Tempo ~{bpm} BPM"
    else:
        wav = os.path.join(wdir, "audio16k.wav")
        notes = os.path.join(wdir, "notes.mid")
        calib = os.path.join(wdir, "calibration.json")
        hands = os.path.join(wdir, "hands.npz")
        if stale(notes):
            extract_audio(video, wav, 16000); transcribe_bytedance(wav, notes)
        else:
            log("reuse notes.mid")
        import pretty_midi, shutil
        onsets = [n.start for i in pretty_midi.PrettyMIDI(notes).instruments for n in i.notes]
        bpm = a.bpm or round(detect_tempo(onsets)[0])
        log(f"tempo {'forced' if a.bpm else 'auto'}: {bpm} BPM")
        try:
            # vision: calibrate keyboard, track hands, assign notes to real hand
            if stale(calib):
                log("calibrating keyboard (vision)...")
                c = vision.build_calibration(video, calib, os.path.join(wdir, "calib_overlay.jpg"))
                log(f"  keyboard x=[{c['x_left']:.0f},{c['x_right']:.0f}] fit {c['black_fit_median_err_px']:.1f}px")
                if c["black_fit_median_err_px"] > 15 or c["n_black_detected"] < 12:
                    raise RuntimeError("keyboard not detected reliably")
            if stale(hands):
                log("tracking hands (MediaPipe, scans whole video)...")
                vision.track_hands(video, hands, fps_sample=a.hand_fps)
            st = vision.assign_hands(notes, calib, hands, out_mid)
            import numpy as _np
            hd = _np.load(hands)
            if float(_np.mean(~_np.isnan(hd["Lx"]) & ~_np.isnan(hd["Rx"]))) < 0.15:
                raise RuntimeError("hands rarely visible")
            log(f"  RH={st['RH']} LH={st['LH']} (vision differed on "
                f"{100 - st['vision_vs_pitchsplit_agree_pct']:.1f}% of notes)")
            rh, lh = sheet.read_2track(out_mid)
            score = sheet.build_score_by_hand(rh, lh, bpm, a.grid, a.ts, title, a.composer)
            sub = f"Tempo ~{bpm} BPM   piano transcription with vision-based hand tracking"
        except Exception as e:
            # not a keyboard/Synthesia video -> keep the (accurate) ByteDance notes,
            # split hands by pitch instead of by vision
            log(f"vision unavailable ({type(e).__name__}: {e}); ByteDance notes + pitch split")
            shutil.copy(notes, out_mid)
            score = sheet.build_score(notes, bpm, a.grid, a.split, a.ts, title, a.composer)
            sub = f"Tempo ~{bpm} BPM   piano transcription (pitch-split hands)"

    score.write("musicxml", xml)
    log("engraving PDF...")
    pages = sheet.engrave(xml, out_pdf, a.scale, title, sub)
    log(f"PDF -> {out_pdf} ({pages} pages)")

    if a.jpg:
        imgs = sheet.pdf_to_images(out_pdf, os.path.dirname(out_pdf))
        log(f"JPGs -> {len(imgs)} pages")
    if a.playback:
        mp4 = os.path.splitext(out_pdf)[0] + ".playback.mp4"
        log("rendering playback mp4...")
        sheet.make_video(out_mid, out_pdf, mp4)
        log(f"video -> {mp4}")
    log("DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
