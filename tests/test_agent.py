import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from agent import SecurityAgent, load_rules
from dataset import load_frames
from detector import detect
from pipeline import run
from qa import Analyst


@pytest.fixture(scope="module")
def world():
    agent, idx = run()
    return agent, idx


def alerts_for(idx, rule=None, time=None):
    return [a for a in idx.alerts() if (rule is None or a["rule"] == rule) and (time is None or a["time"] == time)]


def mk(time, loc, desc, i=1, alt=40, batt=90):
    h, m = time.split(":")
    return {"id": f"T{i}", "time": time, "ts": int(h) * 60 + int(m), "location": loc,
            "altitude": alt, "battery": batt, "description": desc}


# ---- detection ---------------------------------------------------------
def test_detects_truck_with_attributes():
    d = detect("Blue Ford F150 truck enters main gate", "main gate")[0]
    assert (d["type"], d["color"], d["make"], d["action"]) == ("truck", "blue", "ford f150", "entered")


def test_detects_person_and_hazard():
    cats = {d["category"] for d in detect("Person near rooftop, smoke rising", "rooftop")}
    assert cats == {"person", "hazard"}


# ---- logging -----------------------------------------------------------
def test_truck_logged_correctly(world):
    msgs = [l["message"] for l in world[1].logs()]
    assert "Blue Ford F150 truck spotted at garage, 12:00." in msgs


def test_log_has_context_for_second_entry(world):
    l = [x for x in world[1].logs() if x["time"] == "14:00" and "Ford" in x["message"]][0]
    assert "entry #2 today" in l["context"]


# ---- alerts ------------------------------------------------------------
def test_midnight_person_alert_raised(world):
    a = alerts_for(world[1], "AFTER_HOURS_PERSON", "00:00")
    assert a and a[0]["severity"] == "HIGH" and "main gate" in a[0]["message"]


def test_midnight_loitering_is_critical(world):
    a = alerts_for(world[1], "LOITERING", "00:10")
    assert a and a[0]["severity"] == "CRITICAL"
    assert a[0]["recommendation"]


def test_no_person_alert_at_noon(world):
    noon = [a for a in world[1].alerts() if "11:00" <= a["time"] <= "13:00" and "Person" in a["message"]]
    assert noon == []


def test_repeat_truck_entry_alert(world):
    a = alerts_for(world[1], "REPEAT_ENTRY")
    assert len(a) == 1 and a[0]["time"] == "14:00" and "2 times" in a[0]["message"]


def test_restricted_zone_alert(world):
    assert alerts_for(world[1], "RESTRICTED_ZONE", "16:30")


def test_smoke_and_flames_are_critical(world):
    h = alerts_for(world[1], "HAZARD")
    assert [a["time"] for a in h] == ["20:15", "20:20"] and all(a["severity"] == "CRITICAL" for a in h)


def test_unknown_vehicle_at_night_but_known_truck_ok(world):
    a = alerts_for(world[1], "VEHICLE_AFTER_HOURS")
    assert len(a) == 1 and "Black sedan" in a[0]["message"]


def test_drone_safety_alerts(world):
    assert alerts_for(world[1], "LOW_BATTERY", "18:00")
    assert alerts_for(world[1], "ALTITUDE_LIMIT", "13:00")


def test_loitering_needs_threshold_and_ignores_walking():
    ag = SecurityAgent(load_rules())
    ag.process(mk("14:00", "main gate", "Person standing at main gate", 1))
    r = ag.process(mk("14:05", "main gate", "Person standing at main gate", 2))
    assert not r["alerts"]                                   # only 5 min
    r = ag.process(mk("14:10", "main gate", "Person walking away from main gate", 3))
    assert not r["alerts"]                                   # walking != loitering
    r = ag.process(mk("14:12", "main gate", "Person standing at main gate", 4))
    assert [a["rule"] for a in r["alerts"]] == ["LOITERING"]  # 12 min continuous


def test_alert_cooldown_prevents_spam(world):
    assert len(alerts_for(world[1], "AFTER_HOURS_PERSON", "00:05")) == 0


def test_rules_are_configurable():
    rules = load_rules(); rules["loiter_minutes"] = 3
    ag = SecurityAgent(rules)
    ag.process(mk("14:00", "main gate", "Person standing at main gate", 1))
    assert ag.process(mk("14:04", "main gate", "Person standing at main gate", 2))["alerts"]


# ---- indexing ----------------------------------------------------------
def test_query_by_object_truck(world):
    rows = world[1].query(object="truck")
    assert [r["time"] for r in rows] == ["09:00", "09:05", "12:00", "12:30", "14:00", "14:10", "17:30"]


def test_query_by_time_range(world):
    rows = world[1].query(start="00:00", end="00:30")
    assert [r["time"] for r in rows] == ["00:00", "00:05", "00:10", "00:15", "00:30"]


def test_query_combined_object_and_time(world):
    rows = world[1].query(object="person", start="00:00", end="06:00")
    assert len(rows) == 4


def test_fulltext_search(world):
    assert [r["time"] for r in world[1].query(text="smoke")] == ["20:15", "20:20"]


def test_every_frame_indexed(world):
    assert world[1].frame_count() == len(load_frames())


# ---- Q&A ---------------------------------------------------------------
def test_qa_truck_entries(world):
    ans = Analyst(*world).ask("How many times did the truck enter?", use_llm=False)
    assert "2" in ans and "09:00" in ans and "14:00" in ans


def test_qa_objects_and_summary(world):
    an = Analyst(*world)
    assert "Blue Ford F150 truck" in an.ask("What objects were in the video?", use_llm=False)
    s = an.summary()
    assert s.count(".") >= 1 and "alerts" in s
