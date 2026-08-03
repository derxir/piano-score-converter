#!/usr/bin/env python3
"""Set VIDEO to your file path and run: python run.py

Transcribes the video into a PDF sheet (and a playback mp4) next to it.
"""

# Path to the piano video to transcribe:
VIDEO = "/Users/my_name/Downloads/new video of music i wrote.mp4"

MAKE_PLAYBACK_VIDEO = True   # also render an mp4 that plays the transcription
EXPORT_PAGE_JPGS = False     # also save one JPG per page
TITLE = None                 # None uses the file name

import sys
import transcribe

argv = ["transcribe", VIDEO]
if MAKE_PLAYBACK_VIDEO:
    argv.append("--video")
if EXPORT_PAGE_JPGS:
    argv.append("--jpg")
if TITLE:
    argv += ["--title", TITLE]
sys.argv = argv
sys.exit(transcribe.main())
