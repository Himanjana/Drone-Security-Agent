"""Simulated 24-hour patrol of a docked drone.

Each frame = telemetry (location, altitude, battery) + a text description that
stands in for what a vision model would say about the video frame.
Scenarios baked in: midnight loitering, a truck entering twice, a person on a
restricted rooftop, a smoke/fire event, an unknown car at night, low battery,
and an altitude-limit breach.
"""

# (time, location, altitude_m, description, battery_override)
RAW = [
    ("00:00", "main gate", 40, "Person standing near main gate, hood up, facing the gate", None),
    ("00:05", "main gate", 40, "Person still at main gate, pacing back and forth", None),
    ("00:10", "main gate", 40, "Person loitering at main gate, looking at the lock", None),
    ("00:15", "main gate", 40, "Person walking away from main gate towards the road", None),
    ("00:30", "perimeter fence", 45, "Perimeter fence clear, no movement", None),
    ("02:00", "garage", 35, "Garage door closed, no activity", None),
    ("03:30", "main gate", 40, "Main gate closed, empty road", None),
    ("05:00", "perimeter fence", 45, "Perimeter fence clear, a fox crossing the lawn", None),
    ("06:30", "main gate", 40, "Main gate closed, street lights switching off", None),
    ("07:30", "main gate", 40, "Security guard opens the main gate", None),
    ("08:15", "garage", 35, "Garage empty, door open", None),
    ("09:00", "main gate", 40, "Blue Ford F150 truck enters main gate", None),
    ("09:05", "garage", 35, "Blue Ford F150 truck parked at garage", None),
    ("10:30", "warehouse", 38, "Two workers unloading boxes at warehouse", None),
    ("11:00", "main gate", 40, "White delivery van arrives at main gate", None),
    ("11:02", "main gate", 40, "Delivery driver hands package to guard at main gate", None),
    ("11:20", "main gate", 40, "White delivery van exits main gate", None),
    ("12:00", "garage", 35, "Blue Ford F150 truck spotted at garage", None),
    ("12:30", "main gate", 40, "Blue Ford F150 truck exits main gate", None),
    ("13:00", "north lot", 135, "One silver sedan parked in north lot", None),
    ("14:00", "main gate", 40, "Blue Ford F150 truck enters main gate", None),
    ("14:10", "garage", 35, "Blue Ford F150 truck parked at garage", None),
    ("15:30", "warehouse", 38, "Forklift moving pallets, one worker supervising", None),
    ("16:30", "rooftop", 50, "Person walking near rooftop access hatch", None),
    ("16:45", "rooftop", 50, "Rooftop clear", None),
    ("17:30", "main gate", 40, "Blue Ford F150 truck exits main gate", None),
    ("18:00", "perimeter fence", 45, "Perimeter fence clear, light rain", 18),
    ("19:00", "north lot", 40, "North lot empty", None),
    ("20:15", "warehouse", 38, "Smoke rising from the warehouse roof vent", None),
    ("20:20", "warehouse", 38, "Flames visible at warehouse roof vent, smoke thickening", None),
    ("21:00", "main gate", 40, "Main gate closed, dog wandering the road", None),
    ("22:30", "perimeter fence", 45, "Perimeter fence clear", None),
    ("23:30", "main gate", 40, "Black sedan enters main gate with headlights off", None),
    ("23:40", "garage", 35, "Black sedan parked at garage, driver stepping out", None),
    ("23:50", "garage", 35, "Person walking from garage towards warehouse", None),
]


def to_min(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def load_frames():
    frames = []
    for i, (tm, loc, alt, desc, batt) in enumerate(RAW, 1):
        ts = to_min(tm)
        battery = batt if batt is not None else round(100 - 12 * ((ts / 60) % 6))
        frames.append({
            "id": f"F{i:03d}", "time": tm, "ts": ts, "location": loc,
            "altitude": alt, "battery": battery, "description": desc,
        })
    return frames
