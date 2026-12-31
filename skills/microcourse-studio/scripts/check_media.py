"""Read video headers and fully decode the export. Needs ffmpeg on PATH or FFMPEG."""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
from fractions import Fraction


def check_audio(decoder, video_ms, tolerance):
    # A populated stream table alone accepts both empty and all-zero audio.
    # framecrc gives decoded PTS and duration, including the last packet.
    audio = subprocess.run(decoder + [
        "-v", "info", "-map", "0:a:0", "-vn", "-nostats",
        "-af", "astats=measure_perchannel=none:measure_overall=Peak_level",
        "-f", "framecrc", "-"], capture_output=True, encoding="utf8", errors="replace")
    if audio.returncode:
        raise ValueError("required first audio stream missing or audio decoding failed")
    peaks = re.findall(r"Peak level dB:\s*(\S+)", audio.stderr)
    if not any(math.isfinite(float(peak)) for peak in peaks):
        raise ValueError("required first audio stream is empty, silent or has no measurable peak")
    timebase = re.search(r"^#tb 0:\s*(\d+/\d+)", audio.stdout, re.MULTILINE)
    packets = re.findall(r"^0,\s*-?\d+,\s*(-?\d+),\s*(\d+),", audio.stdout, re.MULTILINE)
    if not timebase or not packets:
        raise ValueError("cannot determine first audio stream end")
    pts, duration = map(int, packets[-1])
    end_ms = (pts + duration) * Fraction(timebase[1]) * 1000
    if tolerance is not None and abs(end_ms - video_ms) > tolerance:
        raise ValueError(f"audio end {float(end_ms):.3f} ms differs from expected "
                         f"{float(video_ms):.3f} ms by more than {tolerance} ms")
    return round(float(end_ms), 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    with open(args.manifest, encoding="utf8") as stream:
        spec = json.load(stream)
    print(json.dumps(validate_media(args.video, spec)))


def validate_media(video, spec):
    required = spec.get("audio_required", False)
    if type(required) is not bool:
        raise ValueError("audio_required must be boolean")
    tolerance = spec.get("audio_end_tolerance_ms")
    if "audio_end_tolerance_ms" in spec and (
            not required or type(tolerance) is not int or tolerance < 0):
        raise ValueError("audio_end_tolerance_ms requires audio_required=true and a nonnegative integer")
    if "video_sha256" in spec:
        digest = hashlib.sha256()
        with open(video, "rb") as stream:
            for chunk in iter(lambda: stream.read(1048576), b""):
                digest.update(chunk)
        if digest.hexdigest() != spec["video_sha256"]:
            raise ValueError("video does not match approved SHA-256")
    decoder = [os.environ.get("FFMPEG", "ffmpeg"), "-hide_banner", "-nostdin",
               "-xerror", "-i", str(video)]
    audio_end = None
    if required:
        video_ms = Fraction(spec["duration_frames"] * 1000) / Fraction(spec["fps"])
        audio_end = check_audio(decoder, video_ms, tolerance)
    decoder += ["-v", "error"]
    first = subprocess.check_output(decoder + ["-map", "0:v:0", "-an", "-frames:v", "1",
                                  "-pix_fmt", "yuv420p", "-f", "yuv4mpegpipe", "-"])
    fields = {t[0]: t[1:] for t in first.split(b"\n", 1)[0].decode().split()[1:]}
    fps = Fraction(fields["F"].replace(":", "/"))
    progress = subprocess.check_output(decoder + ["-map", "0:v:0", "-map", "0:a" if required else "0:a?",
                "-vsync", "0", "-progress", "pipe:1", "-nostats", "-f", "null", "-"], text=True)
    summary = dict(line.split("=", 1) for line in progress.splitlines() if "=" in line)
    actual = (int(fields["W"]), int(fields["H"]), fps, int(summary["frame"]))
    expected = tuple(spec[k] for k in ("width", "height", "fps", "duration_frames"))
    if actual != expected or summary["progress"] != "end":
        raise ValueError(f"expected {expected}; found {actual}")
    return {"check":"pass","width":actual[0],"height":actual[1],"fps":str(fps),
                      "frames":actual[3],"audio_required":required,
                      "audio_end_ms":audio_end,"audio_end_tolerance_ms":tolerance,
                      "video_hash_checked":"video_sha256" in spec,"scope":"declared frame rate, dimensions, decode and frame count"}

if __name__ == "__main__":
    try:
        main()
    except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"check":"blocked","reason":str(exc)}))
        raise SystemExit(2)
