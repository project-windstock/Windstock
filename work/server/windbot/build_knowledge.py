"""
Builds windbot_knowledge.md: what WindBot's AI can look things up in.

    python3 work/server/windbot/build_knowledge.py

It copies the player-facing parts of the repo's docs (READMEs, AI-GUIDE,
what's new, changelogs) and drops what players shouldn't see or don't need:
code blocks, build steps, server addresses, keys and anything about getting
around anti-cheat. Run it again after the docs change, then deploy.
"""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(HERE, "windbot_knowledge.md")

# (file, sections to keep: heading words, or None for all of it)
SOURCES = [
    ("AI-GUIDE.md", ["What the project is", "Versions and what is live", "Windstock Online",
                     "iPhone launcher", "Android launcher", "Shared behavior", "Events, referrals",
                     "Website and accounts", "Mods (client-side", "Debugging", "Glossary"]),
    ("CHANGELOG-1.5.md", None),
    ("ANNOUNCEMENTS-1.4.md", None),
    ("WHATS-NEW.md", None),
    # ios-launcher/README.md is left out: it predates the built-in certificate and Online.
    ("android-launcher/README.md", ["Requirements on the phone"]),
]

# A line with any of these is left out.
DROP = re.compile(
    r"2\.29\.24\.78|\bssh\b|journalctl|systemctl|\.jks|keystore|signkey|signing\.local|secret\.key|"
    r"GAME_KEY|api[_ ]?key|token|password=|tools/|make_(apk|ipa|game_ipa)\.sh|fetch_python|stage_|"
    r"gen_xcodeproj|xcodebuild|frida|bypass|evade|get around|world manager|admin\.html|\bVPS\b|"
    r"port \d|:8888|:8080|127\.0\.0\.1|settings\.json|data/saves|"
    r"p12|sign again|import(ed)? (a |the )?games?|re-?signed on the device|SigningIdentity|CertificateInfo", re.I)
# Whole sections about these are left out.
DROP_SECTION = re.compile(r"anti-?cheat|speed lock|spoof|build|deploy|repo layout|security pass|shelved|-- TEST", re.I)


def sections(text):
    """[(heading, body)] split on markdown headings (#, ##, ###)."""
    out, head, body = [], "", []
    for line in text.splitlines():
        m = re.match(r"(#{1,3})\s+(.*)", line)
        if m:
            out.append((head, body))
            head, body = m.group(2).strip(), []
        else:
            body.append(line)
    out.append((head, body))
    return [(h, b) for h, b in out if h or any(l.strip() for l in b)]


def scrub(lines):
    keep, fenced = [], False
    for line in lines:
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or DROP.search(line):
            continue
        keep.append(line.rstrip())
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    return text


def main():
    parts = ["# Windstock knowledge for WindBot",
             "(Built by build_knowledge.py from the repo's docs. Don't edit by hand.)", ""]
    for name, wanted in SOURCES:
        path = os.path.join(ROOT, name)
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            print(f"missing: {name}")
            continue
        taken = 0
        for head, body in sections(text):
            if wanted is not None and not any(w.lower() in head.lower() for w in wanted):
                continue
            if DROP_SECTION.search(head):
                continue
            clean = scrub(body)
            if len(clean) < 40:
                continue
            parts += [f"## {head} ({os.path.basename(name)})", clean, ""]
            taken += 1
        print(f"{name}: {taken} sections")
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts) + "\n")
    print(f"wrote {OUT} ({os.path.getsize(OUT):,} bytes)")


if __name__ == "__main__":
    main()
