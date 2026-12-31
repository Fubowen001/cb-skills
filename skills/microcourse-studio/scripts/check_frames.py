"""Compare actual classroom PNGs with decoded MP4 frames, without a browser or a model."""
from contextlib import nullcontext
import os
import subprocess
from zipfile import BadZipFile, ZipFile


def landmarks(shots, observed):
    frames = set()
    for shot in shots:
        start, end = shot["start"], shot["end"]
        frames.update((start, (start + end) // 2, end - 1))
    for event in observed["events"]:
        at = event["frame"]
        frames.update((max(0, at - 1), at))
    for cue in observed.get("cues", []):
        frames.update(cue.get("action_frames", []))
    for state in observed.get("states", []):
        for edge in (state["start"], state["end"]):
            frames.update(i for i in (edge-1, edge) if 0 <= i < shots[-1]["end"])
    return sorted(frames)


def verify_pixels(actual, reference, label):
    from PIL import Image, ImageChops, ImageStat
    if reference.size != actual.size:
        raise ValueError(f"{label} 尺寸错误")
    delta = ImageChops.difference(reference.convert("RGB"), actual)
    mask = ImageChops.difference(reference.convert("L"), actual.convert("L"))
    tiles = tuple((n+23)//24 for n in actual.size)
    if (max(ImageStat.Stat(delta).mean) > 6 or
            mask.resize(tiles, Image.Resampling.BOX).getextrema()[1] > 24 or
            max(hi for _, hi in delta.resize(tiles, Image.Resampling.BOX).getextrema()) > 42):
        raise ValueError(f"{label}与成片画面不符，查对象、字形和揭晓")


def verify_crop(actual, box, path, frame):
    from PIL import Image
    if not isinstance(box, list) or len(box) != 4 or any(type(i) is not int for i in box):
        raise ValueError("文字取样需要整数像素 [左, 上, 宽, 高]")
    x, y, w, h = box
    if not (0 <= x < x+w <= actual.width and 0 <= y < y+h <= actual.height):
        raise ValueError("成片文字取样越界")
    with Image.open(path, formats=["PNG", "JPEG"]) as crop:
        section = actual.crop((x, y, x+w, y+h))
        if section.getcolors(1) is not None:
            raise ValueError(f"第 {frame} 帧未见文字区域")
        verify_pixels(section, crop, f"第 {frame} 帧文字取样")


def compare_frames(m, video, archive, observed, crops=()):
    from PIL import Image
    web = set(landmarks(m["shots"], observed)) if archive else set()
    regions = {}
    for frame, box, path in crops:
        regions.setdefault(frame, []).append((box, path))
    marks = sorted(web.union(regions))
    size = (m["width"], m["height"])
    try:
        with ZipFile(archive) if archive else nullcontext() as pictures:
            for index in range(0, len(marks), 800):
                group = marks[index:index+800]
                expr = "+".join(f"eq(n\\,{frame})" for frame in group)
                cmd = [os.environ.get("FFMPEG", "ffmpeg"), "-nostdin", "-loglevel", "error",
                       "-i", str(video), "-map", "0:v:0", "-vf", "select=" + expr,
                       "-vsync", "0", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
                with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
                    try:
                        for frame in group:
                            raw = proc.stdout.read(size[0]*size[1]*3)
                            if len(raw) != size[0]*size[1]*3:
                                raise ValueError(f"成片未能取到第 {frame} 帧")
                            actual = Image.frombytes("RGB", size, raw)
                            if frame in web:
                                with pictures.open(f"{frame}.png") as source, Image.open(source, formats=["PNG"]) as shot:
                                    verify_pixels(actual, shot, f"第 {frame} 帧 Web")
                            for box, path in regions.get(frame, []):
                                verify_crop(actual, box, path, frame)
                    except BaseException:
                        proc.kill()
                        raise
                if proc.returncode:
                    raise ValueError("成片取帧失败")
    except (BadZipFile, KeyError, RuntimeError) as exc:
        raise ValueError(f"课堂实测截图包不完整 {exc}") from exc
    return len(marks)
