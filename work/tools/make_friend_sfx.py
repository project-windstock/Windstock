"""
make_friend_sfx.py -- OBSOLETE since tweak v194 (2026-10-13): Friends uses the modern game's own
se_go_friend_* / se_go_trade_* clips from the 0.111 client. Kept for reference only.
Was: the Friends screens' sound effects, synthesized here (no game audio):

    (gift send/open: REPLACED 2026-10-13 by the real game sounds the user supplied,
     windstock_sfx_se_ws_gift_send.mp3 / _open.mp3 -- no longer written here)
    windstock_sfx_se_ws_trade.wav       a swoosh as the two Pokemon swap, then a little fanfare

Written into work/mods/ios-tweak-035/sounds, where embed_guest.sh (iOS) and
build_game_apk.sh (Android) pick up every windstock_sfx_* file.
Run:  python3 make_friend_sfx.py
"""
import math
import os
import random
import struct
import wave

RATE = 44100
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mods", "ios-tweak-035", "sounds")


def silence(sec):
    return [0.0] * int(RATE * sec)


def mix(base, add, at):
    i = int(at * RATE)
    if len(base) < i + len(add):
        base.extend([0.0] * (i + len(add) - len(base)))
    for k, v in enumerate(add):
        base[i + k] += v
    return base


def bell(freq, sec, vol=0.3):
    """A soft bell: a few inharmonic partials with a fast attack and an exponential tail."""
    n = int(RATE * sec)
    parts = [(1.0, 1.0), (2.0, 0.35), (3.01, 0.15), (4.2, 0.08)]
    out = []
    for i in range(n):
        t = i / RATE
        env = min(1.0, t / 0.004) * math.exp(-t * 6.0 / sec)
        out.append(vol * env * sum(a * math.sin(2 * math.pi * freq * m * t) for m, a in parts))
    return out


def noise_sweep(sec, f0, f1, vol=0.25):
    """Band-limited noise whose brightness sweeps f0 -> f1 (a swoosh)."""
    n = int(RATE * sec)
    out, lp, hp_prev, x_prev = [], 0.0, 0.0, 0.0
    for i in range(n):
        t = i / n
        fc = f0 + (f1 - f0) * t
        a = min(0.99, 2 * math.pi * fc / RATE)
        x = random.uniform(-1, 1)
        lp += a * (x - lp)                                  # one-pole low-pass
        hp = 0.97 * (hp_prev + lp - x_prev)                 # take the rumble out
        hp_prev, x_prev = hp, lp
        env = math.sin(math.pi * t) ** 1.5
        out.append(vol * env * hp)
    return out


def pop(vol=0.6):
    n = int(RATE * 0.09)
    out = []
    for i in range(n):
        t = i / RATE
        f = 420 * math.exp(-t * 30) + 90
        out.append(vol * math.exp(-t * 45) * math.sin(2 * math.pi * f * t) + 0.15 * random.uniform(-1, 1) * math.exp(-t * 120))
    return out


def write(name, samples):
    peak = max(1e-6, max(abs(s) for s in samples))
    g = 0.85 / peak
    fade = int(RATE * 0.02)
    for k in range(fade):                                   # no click at the end
        samples[-1 - k] *= k / fade
    path = os.path.join(OUT, f"windstock_sfx_{name}.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s * g)) * 32767)) for s in samples))
    print(path, f"{len(samples) / RATE:.2f}s")


def note(n):                                                # MIDI note -> Hz
    return 440.0 * 2 ** ((n - 69) / 12)


random.seed(7)
# gift send: a quick whoosh up and a rising C-major sparkle
s = silence(1.1)
mix(s, noise_sweep(0.45, 600, 5000, 0.18), 0.0)
for k, n in enumerate([72, 76, 79, 84, 88]):
    mix(s, bell(note(n), 0.7, 0.22), 0.08 + k * 0.07)
# write("se_ws_gift_send", s)   # real game mp3 now

# gift open: a pop, then a falling shower of bells
s = silence(1.4)
mix(s, pop(), 0.0)
for k in range(9):
    mix(s, bell(note(96 - k * 2 - random.choice([0, 3])), 0.6, 0.12), 0.06 + k * 0.055)
mix(s, bell(note(84), 1.0, 0.2), 0.08)
# write("se_ws_gift_open", s)   # real game mp3 now

# trade: swoosh across, then a bright two-step fanfare
s = silence(1.9)
mix(s, noise_sweep(0.7, 300, 3500, 0.25), 0.0)
mix(s, noise_sweep(0.5, 3500, 500, 0.15), 0.45)
for k, n in enumerate([67, 72, 76]):
    mix(s, bell(note(n), 0.5, 0.2), 0.75 + k * 0.09)
for n in (79, 84, 88):
    mix(s, bell(note(n), 1.0, 0.18), 1.08)
# write("se_ws_trade", s)   # obsolete (v194)
