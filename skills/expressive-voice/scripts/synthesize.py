"""Online Qwen entrypoint; legacy audio utilities remain available for existing projects."""
import math
from pathlib import Path
from online import load_job, run, main


def read_reference(path, target_rate):
    import numpy as np
    from scipy.io import wavfile
    from scipy.signal import resample_poly
    rate, wave = wavfile.read(path)
    dtype = wave.dtype
    if dtype.kind in 'iu':
        info = np.iinfo(dtype)
        wave = wave.astype(np.float32)
        if dtype.kind == 'u':
            wave -= (info.max + 1) / 2
            wave /= (info.max + 1) / 2
        else:
            wave /= max(abs(info.min), info.max)
    else:
        wave = wave.astype(np.float32)
    if wave.ndim == 2:
        wave = wave.mean(axis=1)
    if wave.ndim != 1 or not len(wave) or not np.isfinite(wave).all() or np.max(np.abs(wave)) < 1e-5:
        raise ValueError('Reference must contain finite audible speech')
    if rate != target_rate:
        divisor = math.gcd(rate, target_rate)
        wave = resample_poly(wave, target_rate // divisor, rate // divisor).astype(np.float32)
    return wave


def finish_audio(wave, rate):
    import numpy as np
    if wave.ndim != 1 or not len(wave) or not np.isfinite(wave).all():
        raise ValueError('Generated audio is empty or nonfinite')
    peak = float(np.max(np.abs(wave)))
    if peak < 1e-5:
        raise ValueError('Generated audio is silent')
    active = np.flatnonzero(np.abs(wave) > min(.001, peak * .004))
    start = max(0, int(active[0]) - round(.08 * rate))
    end = min(len(wave), int(active[-1]) + 1 + round(.14 * rate))
    result = wave[start:end].copy()
    result *= min(10 ** (3 / 20), .94 / peak)
    fade = min(round(.005 * rate), len(result) // 2)
    if fade:
        result[:fade] *= np.linspace(0, 1, fade)
        result[-fade:] *= np.linspace(1, 0, fade)
    return result, start / rate, (len(wave) - end) / rate


def save_wav(path, wave, rate, raw=False):
    import numpy as np
    from scipy.io import wavfile
    temporary = path.with_suffix('.tmp.wav')
    data = wave.astype(np.float32) if raw else (np.clip(wave, -1, 1) * 32767).astype(np.int16)
    wavfile.write(temporary, rate, data)
    temporary.replace(path)


if __name__ == '__main__':
    raise SystemExit(main())
