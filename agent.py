"""Security analyst agent: keeps context across the whole patrol and applies
configurable rules (rules.json) to raise alerts with severity + a recommended action."""
import json
import os
from collections import defaultdict

from detector import detect

SEV_ORDER = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rules.json")


def to_min(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def hm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def load_rules(path=None):
    with open(path or RULES_PATH) as f:
        return json.load(f)


class SecurityAgent:
    def __init__(self, rules=None):
        self.rules = rules or load_rules()
        self.entries = defaultdict(int)   # vehicle label -> entries today
        self.last_seen = {}               # vehicle label -> (ts, zone)
        self.streaks = {}                 # zone -> continuous person presence
        self.cooldowns = {}
        self.alerts, self.logs = [], []

    # ---- helpers -------------------------------------------------------
    def is_after_hours(self, t):
        s = to_min(self.rules["after_hours"]["start"])
        e = to_min(self.rules["after_hours"]["end"])
        return (t >= s or t < e) if s > e else (s <= t < e)

    def _raise(self, rule, sev, msg, rec, frame, key, cooldown=None):
        cd = self.rules["cooldown_minutes"] if cooldown is None else cooldown
        k = (rule, key)
        last = self.cooldowns.get(k)
        if last is not None and frame["ts"] - last < cd:
            return None
        self.cooldowns[k] = frame["ts"]
        a = {"id": f"A{len(self.alerts) + 1:03d}", "frame_id": frame["id"], "ts": frame["ts"],
             "time": frame["time"], "zone": frame["location"], "rule": rule,
             "severity": sev, "message": msg, "recommendation": rec}
        self.alerts.append(a)
        return a

    # ---- main entry ----------------------------------------------------
    def process(self, frame):
        R, t, tm, zone = self.rules, frame["ts"], frame["time"], frame["location"]
        after = self.is_after_hours(t)
        dets = detect(frame["description"], zone)
        logs, alerts = [], []

        def raise_(*a, **k):
            x = self._raise(*a, **k)
            if x:
                alerts.append(x)

        # telemetry / drone safety rules
        if frame["battery"] < R["min_battery_pct"]:
            raise_("LOW_BATTERY", "MEDIUM",
                   f"Drone battery at {frame['battery']}%, below {R['min_battery_pct']}% threshold, {tm}.",
                   "Return drone to dock and recharge before next patrol.", frame, "battery", 60)
        if frame["altitude"] > R["max_altitude_m"]:
            raise_("ALTITUDE_LIMIT", "MEDIUM",
                   f"Drone altitude {frame['altitude']} m exceeds {R['max_altitude_m']} m limit, {tm}.",
                   "Descend immediately and review flight plan limits.", frame, "alt", 60)

        for d in dets:
            ctx, cat = [], d["category"]

            if cat == "vehicle":
                lab = d["label"]
                if d["action"] == "entered":
                    self.entries[lab] += 1
                    n = self.entries[lab]
                    ctx.append(f"entry #{n} today")
                    if n >= R["repeat_entry_threshold"]:
                        raise_("REPEAT_ENTRY", "MEDIUM",
                               f"{d['display']} has entered the property {n} times today, {tm}.",
                               "Verify the visit with site manager; check gate logs for the earlier entry.",
                               frame, (lab, n), 0)
                prev = self.last_seen.get(lab)
                ctx.append("first sighting today" if prev is None
                           else f"last seen at {prev[1]} {hm(prev[0])}")
                self.last_seen[lab] = (t, zone)
                if after and lab not in R["known_vehicles"]:
                    raise_("VEHICLE_AFTER_HOURS", "HIGH",
                           f"Unrecognised vehicle ({d['display']}) at {zone} after hours, {tm}.",
                           "Dispatch guard to check the vehicle and driver; capture plate if possible.",
                           frame, lab)

            elif cat == "person":
                s = self.streaks.get(zone)
                if s and t - s["last"] <= R["presence_gap_minutes"]:
                    s["last"] = t
                else:
                    s = {"start": t, "last": t, "alerted": False}
                    self.streaks[zone] = s
                dur = t - s["start"]
                ctx.append(f"present at {zone} for {dur} min" if dur else f"first seen at {zone}")
                if after:
                    raise_("AFTER_HOURS_PERSON", "HIGH",
                           f"Person detected at {zone} after hours, {tm}.",
                           "Verify identity via control room; dispatch guard if unrecognised.", frame, zone)
                if dur >= R["loiter_minutes"] and not s["alerted"] and d["action"] != "moving":
                    s["alerted"] = True
                    raise_("LOITERING", "CRITICAL" if after else "HIGH",
                           f"Person loitering at {zone} for {dur} min, {tm}.",
                           "Dispatch guard to the location and keep drone hovering for live monitoring.",
                           frame, (zone, s["start"]), 0)

            elif cat == "hazard":
                raise_("HAZARD", "CRITICAL", f"{d['display']} detected at {zone}, {tm}.",
                       "Call emergency services and alert on-site staff; keep drone on scene for assessment.",
                       frame, (zone, d["type"]), R["hazard_cooldown_minutes"])

            if zone in R["restricted_zones"] and cat in ("person", "vehicle"):
                raise_("RESTRICTED_ZONE", "HIGH",
                       f"{d['display']} in restricted zone '{zone}', {tm}.",
                       "Confirm authorisation (maintenance?) otherwise dispatch guard.", frame, (zone, cat))

            verb = "detected" if cat == "hazard" else "spotted"
            logs.append({"frame_id": frame["id"], "ts": t, "time": tm, "zone": zone, "category": cat,
                         "level": "warn" if cat == "hazard" else "info",
                         "message": f"{d['display']} {verb} at {zone}, {tm}.",
                         "context": "; ".join(ctx)})
        if not dets:
            logs.append({"frame_id": frame["id"], "ts": t, "time": tm, "zone": zone, "category": "clear",
                         "level": "info", "message": f"Area clear at {zone}, {tm}.", "context": ""})

        self.logs.extend(logs)
        return {"detections": dets, "logs": logs, "alerts": alerts}
