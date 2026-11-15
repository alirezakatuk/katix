"""WCAG contrast check of the design tokens (AA: 4.5 text, 3 large/UI). python3 tools/contrast.py"""
import re
def lum(h):
    h = h.lstrip("#"); r, g, b = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    f = lambda c: c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)
def cr(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True); return (la + .05) / (lb + .05)
def mix(a, b, pa):                      # color-mix(in srgb, a pa%, b)
    A = [int(a.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)]; B = [int(b.lstrip('#')[i:i+2], 16) for i in (0, 2, 4)]
    return "#%02x%02x%02x" % tuple(round(x * pa + y * (1 - pa)) for x, y in zip(A, B))
T = {"dark": dict(bg="#0b0f17", surface="#121826", s2="#182033", s3="#202b44", text="#e9eef8", t2="#a9b5cb", t3="#8795ae", accent="#6ea8ff", ink="#06101f", ok="#3fd09a", warn="#f2b84b", bad="#ff6f7e", info="#62b6ff"),
     "light": dict(bg="#f4f6fb", surface="#ffffff", s2="#eef1f8", s3="#e3e8f2", text="#141a2a", t2="#46526b", t3="#5b6780", accent="#6ea8ff", ink="#06101f", ok="#0b7551", warn="#8b5b17", bad="#bc2c41", info="#1b69af")}
bad = 0
for th, c in T.items():
    atext = c["accent"] if th == "dark" else mix(c["accent"], "#000000", .62)
    pairs = [("text/bg", c["text"], c["bg"], 4.5), ("text/surface", c["text"], c["surface"], 4.5), ("text-2/surface", c["t2"], c["surface"], 4.5), ("text-2/bg", c["t2"], c["bg"], 4.5),
             ("text-3/surface", c["t3"], c["surface"], 4.5), ("text-3/bg", c["t3"], c["bg"], 4.5), ("text-3/surface-3", c["t3"], c["s3"], 4.5), ("accent-text/surface", atext, c["surface"], 4.5),
             ("accent-ink/accent (primary button)", c["ink"], c["accent"], 4.5)]
    for k in ("ok", "warn", "bad", "info"):
        soft = mix(c[k], c["surface"], .15)
        pairs.append((f"{k} text/{k}-soft badge", c[k], soft, 4.5))
        pairs.append((f"{k} text/surface", c[k], c["surface"], 4.5))
    for name, fg, bg, need in pairs:
        r = cr(fg, bg); ok = r >= need; bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {th:5} {name:38} {r:5.2f} (need {need})")
print("FAILS:", bad)
