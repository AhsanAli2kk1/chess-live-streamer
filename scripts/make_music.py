"""Synthesize a calm, original ambient pad loop (no samples, no copyright). Output: assets/music.m4a
   python scripts/make_music.py   (needs numpy + ffmpeg). Replace assets/music.m4a with your own music any time."""
import subprocess, wave, numpy as np

SR, CH = 44100, 12.0                      # sample rate, seconds per chord
CHORDS = [[57, 60, 64, 67, 71], [53, 57, 60, 64, 67], [48, 55, 59, 64, 67], [55, 59, 62, 64, 69],
          [50, 57, 60, 64, 69], [53, 57, 60, 64, 67], [48, 55, 60, 64, 67], [52, 55, 59, 62, 66]]
N = int(SR * CH * len(CHORDS)); tail = int(SR * 4)
L, R = np.zeros(N + tail), np.zeros(N + tail)
f = lambda m: 440.0 * 2 ** ((m - 69) / 12)
rng = np.random.default_rng(7)
for ci, chord in enumerate(CHORDS):
    n = int(SR * (CH + 4)); t = np.arange(n) / SR
    env = np.minimum(1, t / 3.5) * np.minimum(1, (CH + 4 - t) / 4) ** 1.5
    for vi, m in enumerate(chord):
        for det, pan in ((-0.0015, 0.3), (0.0015, 0.7)):
            fr = f(m) * (1 + det); ph = rng.uniform(0, 6.28)
            w = np.sin(2 * np.pi * fr * t + ph) + 0.22 * np.sin(4 * np.pi * fr * t + ph) + 0.06 * np.sin(6 * np.pi * fr * t)
            w *= env * (0.85 + 0.15 * np.sin(2 * np.pi * (0.15 + 0.03 * vi) * t + ph)) / (len(chord) * 2.2)
            s = ci * int(SR * CH)
            L[s:s + n] += w * (1 - pan); R[s:s + n] += w * pan
L[:tail] += L[N:]; R[:tail] += R[N:]       # wrap the tail so the loop is seamless
L, R = L[:N], R[:N]
pk = max(abs(L).max(), abs(R).max()); L, R = L / pk * 0.7, R / pk * 0.7
pcm = (np.stack([L, R], 1) * 32767).astype("<i2")
with wave.open("/tmp/pad.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/pad.wav", "-c:a", "aac", "-b:a", "96k", "assets/music.m4a"], check=True)
print("wrote assets/music.m4a")
