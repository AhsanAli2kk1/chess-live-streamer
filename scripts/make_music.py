"""Synthesize 3 original lo-fi / cinematic chess-mood tracks (no samples, no copyright) -> assets/music/*.m4a
   python scripts/make_music.py     (needs numpy + ffmpeg)
Drop your own royalty-free .mp3/.m4a files into assets/music/ too; the stream plays them all in a loop."""
import subprocess, wave, numpy as np

SR = 44100
hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)


def env_ad(n, a, d):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / d)


def keys(freq, dur, amp):   # electric-piano-ish: additive partials, higher ones die faster
    n = int(SR * dur); t = np.arange(n) / SR; out = np.zeros(n)
    for k, (m, dk) in enumerate(((1, 1.4), (2, 0.8), (3, 0.45), (4, 0.25), (6, 0.12))):
        out += np.sin(2 * np.pi * freq * m * t * (1 + 0.0004 * k)) * np.exp(-t / (dk * dur * 0.9)) / (k + 1)
    out *= np.minimum(1, t / 0.006) * np.exp(-t / (dur * 0.55))
    return out * amp


def pluck(freq, dur, amp):  # bright decaying pluck for melody
    n = int(SR * dur); t = np.arange(n) / SR; out = np.zeros(n)
    for k in range(1, 9):
        out += np.sin(2 * np.pi * freq * k * t) * np.exp(-t * (2.2 + 1.8 * k)) / k
    return out * np.minimum(1, t / 0.003) * amp


def bass(freq, dur, amp):
    n = int(SR * dur); t = np.arange(n) / SR
    return (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)) * np.minimum(1, t / 0.01) * np.exp(-t / (dur * 0.8)) * amp


def kick(amp):
    n = int(SR * 0.35); t = np.arange(n) / SR
    f = 45 + 90 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9) * amp


def noise_hit(dur, amp, hp, rng, decay):
    n = int(SR * dur); x = rng.standard_normal(n)
    x = x - np.convolve(x, np.ones(hp) / hp, mode="same")   # crude high-pass
    return x * np.exp(-np.arange(n) / SR * decay) * amp


def pad(freqs, dur, amp):
    n = int(SR * dur); t = np.arange(n) / SR; out = np.zeros(n)
    for f in freqs:
        for det in (-0.0018, 0.0018):
            out += np.sin(2 * np.pi * f * (1 + det) * t) + 0.2 * np.sin(4 * np.pi * f * t)
    e = np.minimum(1, t / (dur * 0.35)) * np.minimum(1, (dur - t) / (dur * 0.3))
    return out * e * amp / (len(freqs) * 2)


def add(buf, x, pos):
    s = int(pos * SR); e = min(len(buf), s + len(x))
    if s < len(buf): buf[s:e] += x[: e - s]


def track(name, bpm, chords, bass_roots, scale, seed, bars, drums_from=4, outdir="assets/music"):
    rng = np.random.default_rng(seed); beat = 60 / bpm; bar = 4 * beat
    total = bars * bar + 4; L = np.zeros(int(SR * total)); R = np.zeros_like(L)
    mono = np.zeros_like(L); drums = np.zeros_like(L)
    cbars = 2                                                   # bars per chord
    for b in range(bars):
        ch = chords[(b // cbars) % len(chords)]; root = bass_roots[(b // cbars) % len(bass_roots)]; t0 = b * bar
        if b % cbars == 0: add(mono, pad([hz(m) for m in ch], bar * cbars + 1.5, 0.55), t0)
        for pos, vel in ((0, 1.0), (1.5, 0.55), (2, 0.8), (3.25, 0.5)):          # e-piano chord stabs
            for m in ch[1:]: add(mono, keys(hz(m), 1.6, 0.11 * vel), t0 + pos * beat + rng.uniform(0, 0.012))
        for pos, vel in ((0, 1.0), (2.5, 0.7)):                                     # bass
            add(mono, bass(hz(root - 12), beat * 1.8, 0.5 * vel), t0 + pos * beat)
        if b >= drums_from:                                                         # lo-fi beat
            for pos in (0, 2.5): add(drums, kick(0.55), t0 + pos * beat)
            for pos in (1, 3): add(drums, noise_hit(0.16, 0.30, 40, rng, 22), t0 + pos * beat)
            for i in range(8):
                sw = 0.08 * beat if i % 2 else 0
                add(drums, noise_hit(0.05, 0.10 + 0.04 * (i % 2 == 0), 6, rng, 70), t0 + i * beat / 2 + sw)
        if b % 2 == 1 or rng.random() < 0.4:                                        # sparse melody
            for _ in range(rng.integers(2, 5)):
                m = int(rng.choice(scale)); pos = float(rng.choice([0, .5, 1, 1.5, 2, 2.5, 3, 3.5]))
                n = pluck(hz(m), 1.4, 0.16)
                add(mono, n, t0 + pos * beat)
                d = int(SR * beat * 0.75)                                           # echo
                dly = np.zeros_like(n); dly[d:] = n[:-d] * 0.4 if d < len(n) else 0
                add(mono, dly, t0 + pos * beat)
    mix = mono + drums
    # simple reverb: a few decaying delayed copies
    wet = np.zeros_like(mix)
    for dl, g in ((0.043, .28), (0.071, .22), (0.113, .17), (0.167, .12)):
        k = int(SR * dl); wet[k:] += mix[:-k] * g
    L = mix + wet; R = mix + np.roll(wet, int(SR * 0.013))
    n_ = int(SR * bars * bar); L, R = L[:n_], R[:n_]
    fade = np.minimum(1, np.minimum(np.arange(n_), n_ - np.arange(n_)) / (SR * 2.5))
    L, R = L * fade, R * fade
    pk = max(abs(L).max(), abs(R).max()); L, R = L / pk * 0.9, R / pk * 0.9
    pcm = (np.stack([L, R], 1) * 32767).astype("<i2")
    with wave.open(f"/tmp/{name}.wav", "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"/tmp/{name}.wav", "-c:a", "aac", "-b:a", "112k", f"{outdir}/{name}.m4a"], check=True)
    print(name, round(n_ / SR), "s")

# name, bpm, chords (midi), bass roots, melody scale (pentatonic), seed, bars
track("midnight_gambit", 76, [[57, 60, 64, 67, 71], [53, 57, 60, 64, 67], [48, 55, 59, 64, 67], [55, 59, 62, 64, 69]],
      [57, 53, 48, 55], [69, 72, 74, 76, 79, 81], 11, 48, drums_from=4)
track("endgame_calm", 68, [[50, 57, 60, 64, 69], [46, 53, 57, 60, 64], [53, 57, 60, 64, 67], [48, 55, 60, 64, 67]],
      [50, 46, 53, 48], [62, 65, 67, 69, 72, 74], 23, 44, drums_from=8)
track("zugzwang_drive", 84, [[52, 55, 59, 62, 66], [48, 55, 59, 64, 67], [55, 59, 62, 66, 69], [50, 57, 62, 66, 69]],
      [52, 48, 55, 50], [64, 67, 69, 71, 74, 76], 37, 52, drums_from=2)

# --- punchy ~1 minute tracks for the recap Shorts (beat from bar 0, higher energy) -> assets/music_shorts/
import os; os.makedirs("assets/music_shorts", exist_ok=True)
track("recap_drive", 100, [[48, 55, 60, 63, 67], [44, 51, 56, 60, 63], [51, 55, 58, 62, 67], [46, 53, 58, 62, 65]],
      [48, 44, 51, 46], [72, 75, 77, 79, 82, 84], 51, 24, drums_from=0, outdir="assets/music_shorts")
track("recap_tension", 92, [[50, 57, 60, 64, 69], [46, 53, 57, 60, 64], [48, 55, 60, 64, 67], [45, 52, 57, 60, 64]],
      [50, 46, 48, 45], [74, 77, 79, 81, 84, 86], 63, 22, drums_from=0, outdir="assets/music_shorts")
track("recap_glory", 108, [[52, 55, 59, 62, 66], [48, 55, 59, 64, 67], [55, 59, 62, 66, 69], [50, 57, 62, 66, 69]],
      [52, 48, 55, 50], [76, 79, 81, 83, 86, 88], 77, 26, drums_from=0, outdir="assets/music_shorts")
