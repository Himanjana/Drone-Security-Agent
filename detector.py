"""Detection layer.

Stands in for a vision model: turns a frame description into structured
objects (vehicles, people, animals, hazards) with colour, make, and action.
In production this function is replaced by a VLM / detector call that returns
the same schema, so nothing downstream changes.
"""
import re

COLORS = "blue|white|black|red|silver|grey|gray|green|yellow"
MAKES = "ford f150|toyota hilux|tesla model 3|honda civic"

VEHICLE = re.compile(
    rf"\b(?:(?P<color>{COLORS})\s+)?(?:(?P<make>{MAKES})\s+)?"
    rf"(?:(?:delivery|pickup)\s+)?(?P<kind>truck|van|sedan|car)\b", re.I)
PERSON = re.compile(
    r"\b(person|people|man|woman|individual|guard|driver|worker|workers|pedestrian|intruder)\b", re.I)
ANIMAL = re.compile(r"\b(fox|dog|cat|deer)\b", re.I)
HAZARD = re.compile(r"\b(smoke|flames?|fire)\b", re.I)

ACTIONS = [
    ("entered", re.compile(r"\b(enter|enters|entered|arrives|arrived|pulls into)\b", re.I)),
    ("exited", re.compile(r"\b(exit|exits|exited|leaves|left|departs)\b", re.I)),
    ("parked", re.compile(r"\bparked\b", re.I)),
    ("stationary", re.compile(r"\b(loitering|lingering|pacing|standing|still)\b", re.I)),
    ("moving", re.compile(r"\b(walking|crossing|wandering|moving)\b", re.I)),
]
KIND_TYPE = {"truck": "truck", "van": "van", "sedan": "car", "car": "car"}


def _action(window: str):
    best = None
    for name, rx in ACTIONS:
        m = rx.search(window)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    return best[1] if best else None


def detect(description: str, zone: str = ""):
    text = description
    out = []

    for m in VEHICLE.finditer(text):
        raw = m.group(0)
        label = " ".join(raw.lower().split())
        out.append({
            "category": "vehicle", "type": KIND_TYPE[m.group("kind").lower()],
            "label": label, "display": raw[0].upper() + raw[1:],
            "color": (m.group("color") or "").lower() or None,
            "make": (m.group("make") or "").lower() or None,
            "action": _action(text[m.end(): m.end() + 40]), "zone": zone,
        })

    m = PERSON.search(text)
    if m:
        out.append({"category": "person", "type": "person", "label": "person",
                    "display": "Person", "color": None, "make": None,
                    "action": _action(text[m.end(): m.end() + 40]), "zone": zone})

    for m in ANIMAL.finditer(text):
        w = m.group(1).lower()
        out.append({"category": "animal", "type": w, "label": w, "display": w.capitalize(),
                    "color": None, "make": None,
                    "action": _action(text[m.end(): m.end() + 40]), "zone": zone})

    seen = set()
    for m in HAZARD.finditer(text):
        w = "smoke" if m.group(1).lower() == "smoke" else "fire"
        if w in seen:
            continue
        seen.add(w)
        out.append({"category": "hazard", "type": w, "label": w,
                    "display": "Smoke" if w == "smoke" else "Flames",
                    "color": None, "make": None, "action": None, "zone": zone})
    return out
