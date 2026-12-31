"""Measure automatic narration on continuous, isolated PCM16 stems."""
import argparse
import base64
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote, urlsplit
import wave

import numpy as np


def read_stems(paths):
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("需要互不重复的全长纯人声分轨")
    dry = None
    for path in paths:
        with wave.open(str(path), "rb") as w:
            hz, frames = w.getframerate(), w.getnframes()
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or hz < 8000 or not frames:
                raise ValueError(f"{path.name} 需要单声道 PCM16 WAV，至少 8 kHz")
            pcm = np.frombuffer(w.readframes(frames), "<i2")
        if pcm.size != frames:
            raise ValueError(f"{path.name} 音频数据截断")
        if dry is None:
            rate, dry = hz, np.zeros(frames, dtype=np.float32)
        if hz != rate or frames != dry.size:
            raise ValueError("各角色分轨须同采样率、从零开始、补齐整课长度")
        dry += pcm
    return rate, dry / 32768


def spans(voiced, rate):
    block = rate // 200
    hot = np.logical_or.reduceat(voiced, np.arange(0, len(voiced), block))
    edges = np.flatnonzero(np.diff(np.r_[False, hot, False])) * block
    for left, right in edges.reshape(-1, 2):
        start = int(left + voiced[left:left + block].argmax())
        end = min(len(voiced), int(right)) - int(voiced[right - block:right][::-1].argmax())
        yield start, end


def activity(dry, rate):
    voiced = np.abs(dry) >= .01
    for a, b in spans(voiced, rate):
        if (b-a) * 200 < rate:
            voiced[a:b] = False
    if not voiced.any():
        raise ValueError("整课无可测人声，核对是否交错分轨或音量过低")
    return voiced


def measure(voiced, rate):
    gaps = []
    last = 0
    for start, end in spans(voiced, rate):
        gaps.append((last, start))
        last = end
    gaps.append((last, len(voiced)))
    failures = [dict(start_sample=a, end_sample=b, seconds=round((b-a)/rate, 6))
                for a, b in gaps if b-a > 2*rate]
    return dict(rate=rate, samples=len(voiced), over_limit=len(failures), gaps=failures,
                longest_seconds=round(max(b-a for a, b in gaps)/rate, 6))


class AudioSources(HTMLParser):
    def __init__(self, page, source):
        super().__init__()
        self.page, self.source = page, source
        self.matched = False

    def handle_starttag(self, tag, attrs):
        src = dict(attrs).get("src")
        if not src or tag not in ("audio", "video", "source") or self.matched:
            return
        if src.startswith(("data:audio/", "data:video/")):
            header, _, payload = src.partition(",")
            if header.endswith(";base64"):
                self.matched = base64.b64decode(payload) == self.source.read_bytes()
        else:
            url = urlsplit(src)
            if not url.scheme and not url.netloc:
                self.matched = (self.page.parent / unquote(url.path)).resolve() == self.source


def decode(path, rate, size):
    result = subprocess.run([
        os.environ.get("FFMPEG", "ffmpeg"), "-nostdin", "-v", "error", "-xerror",
        "-i", str(path), "-map", "0:a:0", "-ac", "1", "-af",
        f"aresample={rate}:first_pts=0", "-f", "f32le", "-"
    ], capture_output=True)
    if result.returncode:
        raise ValueError(f"{path.name} 无法解码第一条音轨")
    audio = np.frombuffer(result.stdout, "<f4")
    # AAC can add a fraction of one packet at the end.
    if not size <= audio.size <= size + rate // 10 or not np.isfinite(audio).all():
        raise ValueError(f"{path.name} 混音时长或采样异常")
    return audio[:size]


def check_mix(dry, mix, rate):
    if measure(mix != 0, rate)["over_limit"]:
        raise ValueError("成片混音含超过 2 秒的连续数字静音")
    # Correlation rather than sample equality tolerates gain, effects and AAC.
    blocks = np.arange(0, len(dry), rate // 4)
    def power(a, b):
        return np.add.reduceat(a*b, blocks, dtype=np.float64)
    energy = power(dry, dry)
    active = energy > np.diff(np.r_[blocks, len(dry)]) * 10**(-44/10)
    if not active.any():
        raise ValueError("人声过弱，无法与成片核对")
    score = power(dry, mix) / np.maximum(1e-12, np.sqrt(energy*power(mix, mix)))
    bad = blocks[active & (score < .5)]
    if bad.size:
        raise ValueError(f"{bad[0]/rate:.3f} 秒起成片混音与人声分轨不符，请核对错位、漏句和音量")
    # A short lost syllable can hide in a highly correlated quarter-second block.
    blocks = np.arange(0, len(dry), rate // 50)
    energy = power(dry, dry)
    active = energy > np.diff(np.r_[blocks, len(dry)]) * 10**(-44/10)
    lost = blocks[active & (power(dry, mix) < .05 * energy)]
    if lost.size:
        raise ValueError(f"{lost[0]/rate:.3f} 秒处成片混音缺少对应人声，检查截断与掩盖")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def check_web_mix(data, files, mix, rate):
    page = files["browser"]
    if ("web_audio" in data) == ("web_trace" in data):
        raise ValueError("Web 自动轴需要 web_audio 或 web_trace 其中一项")
    if "web_audio" in data:
        source = files[data["web_audio"]]
        parser = AudioSources(page, source)
        parser.feed(page.read_text("utf-8-sig"))
        parser.close()
        if not parser.matched:
            raise ValueError("Web 入口未引用指定的自动播放音源，动态加载请交实播记录")
        if source != files["video"] and not np.array_equal(mix, decode(source, rate, len(mix))):
            raise ValueError("Web 音源与成片第一条音轨不一致，请使用同一混音流")
        return

    trace = json.loads(files[data["web_trace"]].read_text("utf-8-sig"))
    if trace["browser_sha256"] != digest(page) or trace["rate"] != rate:
        raise ValueError("实播入口版本或时间轴采样率不符")
    cursor = 0
    for part in trace["segments"]:
        source = files[part["source"]]
        a, b, speed = part["start_sample"], part["end_sample"], part["playback_rate"]
        if not (type(a) is type(b) is int and a == cursor < b <= len(mix)
                and type(speed) in (int, float) and speed == 1):
            raise ValueError(f"Web 实播在采样 {cursor} 断开、重叠或变速")
        if part["response_sha256"] != digest(source):
            raise ValueError(f"采样 {a} 起 Web 响应与交付音源不同")
        if not np.array_equal(mix[a:b], decode(source, rate, b-a)):
            raise ValueError(f"采样 {a} 起 Web 实播分段与成片混音不一致")
        cursor = b
    if cursor != len(mix):
        raise ValueError("Web 实播未覆盖完整片长")


def validate_speech(data, files, fps, duration_frames, combined):
    """files maps final bundle keys to already resolved, fingerprinted project paths."""
    try:
        keys = data["stems"]
        if not isinstance(keys, list):
            raise ValueError("speech.stems 需列出纯人声分轨键")
        rate, dry = read_stems([files[key] for key in keys])
        if len(dry) != round(duration_frames * rate / fps):
            raise ValueError("纯人声分轨长度与整课不符，保留片头、片尾和句间空档")
        voiced = activity(dry, rate)
        report = measure(voiced, rate)
        if report["gaps"]:
            gap = max(report["gaps"], key=lambda item: item["seconds"])
            raise ValueError(f"自动讲解有 {report['over_limit']} 处超过 2 秒，最长 "
                             f"{gap['start_sample']/rate:.6f}–{gap['end_sample']/rate:.6f} 秒")
        cues = json.loads(files["video_cues"].read_text("utf-8-sig"))["cues"]
        covered = np.zeros(len(dry), dtype=bool)
        for cue in cues:
            start, end = cue["start"], cue["end"]
            if not 0 <= start < end <= duration_frames:
                raise ValueError("人声对时范围超出片长")
            a, b = int(start*rate/fps), round(end*rate/fps)
            if not voiced[a:b].any():
                raise ValueError(f"{cue['cue_id']} 语句区间未测到人声")
            for beat in cue.get("spoken_frames", []):
                left, right = int((beat-1)*rate/fps), round((beat+2)*rate/fps)
                if not voiced[max(a, left):min(b, right)].any():
                    raise ValueError(f"{cue['cue_id']} 第 {beat} 帧及相邻帧未测到发声，重查口播落点")
            # Original sample boundaries can round up by less than one frame.
            covered[max(0, int((start-1)*rate/fps)):b] = True
        if np.any(voiced & ~covered):
            raise ValueError("人声分轨有发声未落入任何语句，检查漏句和错位")
        mix = decode(files["video"], rate, len(dry))
        check_mix(dry, mix, rate)
        if combined:
            check_web_mix(data, files, mix, rate)
        return report
    except (KeyError, TypeError, OSError, EOFError, wave.Error) as exc:
        raise ValueError(f"人声证据不完整或格式错误 {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stems", nargs="+", type=Path)
    try:
        rate, dry = read_stems(parser.parse_args().stems)
        report = measure(activity(dry, rate), rate)
        report["check"] = "blocked" if report["gaps"] else "pass"
    except (ValueError, OSError, EOFError, wave.Error) as exc:
        report = dict(check="blocked", reason=str(exc))
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["check"] == "pass" else 2


if __name__ == "__main__":
    sys.exit(main())
