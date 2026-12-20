"""Frame-by-frame index: SQLite + FTS5. Query by time, object, location or free text."""
import re
import sqlite3

from agent import to_min

SCHEMA = """
CREATE TABLE IF NOT EXISTS frames(id TEXT PRIMARY KEY, ts INTEGER, time TEXT, location TEXT,
    altitude REAL, battery REAL, description TEXT);
CREATE TABLE IF NOT EXISTS objects(frame_id TEXT, category TEXT, type TEXT, label TEXT, display TEXT,
    action TEXT, zone TEXT);
CREATE TABLE IF NOT EXISTS alerts(id TEXT, frame_id TEXT, ts INTEGER, time TEXT, zone TEXT, rule TEXT,
    severity TEXT, message TEXT, recommendation TEXT);
CREATE TABLE IF NOT EXISTS logs(frame_id TEXT, ts INTEGER, time TEXT, zone TEXT, category TEXT,
    level TEXT, message TEXT, context TEXT);
CREATE INDEX IF NOT EXISTS ix_frames_ts ON frames(ts);
CREATE INDEX IF NOT EXISTS ix_obj_type ON objects(type);
CREATE INDEX IF NOT EXISTS ix_obj_frame ON objects(frame_id);
CREATE VIRTUAL TABLE IF NOT EXISTS frames_fts USING fts5(description, location, frame_id UNINDEXED);
"""


def _m(x):
    return None if x is None else (to_min(x) if isinstance(x, str) else int(x))


class FrameIndex:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def add_frame(self, f, dets):
        self.db.execute("INSERT OR REPLACE INTO frames VALUES(?,?,?,?,?,?,?)",
                        (f["id"], f["ts"], f["time"], f["location"], f["altitude"], f["battery"], f["description"]))
        self.db.execute("INSERT INTO frames_fts VALUES(?,?,?)", (f["description"], f["location"], f["id"]))
        for d in dets:
            self.db.execute("INSERT INTO objects VALUES(?,?,?,?,?,?,?)",
                            (f["id"], d["category"], d["type"], d["label"], d["display"], d["action"], d["zone"]))
        self.db.commit()

    def add_logs(self, logs):
        for l in logs:
            self.db.execute("INSERT INTO logs VALUES(?,?,?,?,?,?,?,?)",
                            (l["frame_id"], l["ts"], l["time"], l["zone"], l["category"], l["level"],
                             l["message"], l["context"]))
        self.db.commit()

    def add_alerts(self, alerts):
        for a in alerts:
            self.db.execute("INSERT INTO alerts VALUES(?,?,?,?,?,?,?,?,?)",
                            (a["id"], a["frame_id"], a["ts"], a["time"], a["zone"], a["rule"],
                             a["severity"], a["message"], a["recommendation"]))
        self.db.commit()

    # ---- queries -------------------------------------------------------
    @staticmethod
    def _obj_clause(obj):
        return "(o.type=? OR o.category=? OR o.label LIKE ?)", [obj.lower(), obj.lower(), f"%{obj.lower()}%"]

    def query(self, object=None, start=None, end=None, location=None, text=None):
        """Frames matching all given filters, ordered by time."""
        sql, p = "SELECT f.* FROM frames f WHERE 1=1", []
        if object:
            c, ps = self._obj_clause(object)
            sql += f" AND f.id IN (SELECT o.frame_id FROM objects o WHERE {c})"
            p += ps
        if start is not None:
            sql += " AND f.ts>=?"; p.append(_m(start))
        if end is not None:
            sql += " AND f.ts<=?"; p.append(_m(end))
        if location:
            sql += " AND f.location=?"; p.append(location)
        if text:
            toks = re.findall(r"[A-Za-z0-9]+", text)
            if toks:
                sql += " AND f.id IN (SELECT frame_id FROM frames_fts WHERE frames_fts MATCH ?)"
                p.append(" ".join(f'"{t}"*' for t in toks))
        rows = [dict(r) for r in self.db.execute(sql + " ORDER BY f.ts", p)]
        for r in rows:
            r["objects"] = ", ".join(
                f"{o['display']}" + (f" ({o['action']})" if o["action"] else "")
                for o in self.db.execute("SELECT * FROM objects WHERE frame_id=?", (r["id"],)))
        return rows

    def objects(self, object=None, action=None, start=None, end=None):
        sql = ("SELECT o.*, f.time, f.ts FROM objects o JOIN frames f ON f.id=o.frame_id WHERE 1=1")
        p = []
        if object:
            c, ps = self._obj_clause(object); sql += f" AND {c}"; p += ps
        if action:
            sql += " AND o.action=?"; p.append(action)
        if start is not None:
            sql += " AND f.ts>=?"; p.append(_m(start))
        if end is not None:
            sql += " AND f.ts<=?"; p.append(_m(end))
        return [dict(r) for r in self.db.execute(sql + " ORDER BY f.ts", p)]

    def object_counts(self):
        return [dict(r) for r in self.db.execute(
            "SELECT category, label, display, COUNT(*) n, MIN(f.time) first, MAX(f.time) last "
            "FROM objects o JOIN frames f ON f.id=o.frame_id GROUP BY label ORDER BY n DESC")]

    def alerts(self, severity=None):
        sql, p = "SELECT * FROM alerts", []
        if severity:
            sql += " WHERE severity=?"; p.append(severity)
        return [dict(r) for r in self.db.execute(sql + " ORDER BY ts, id", p)]

    def logs(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM logs ORDER BY ts")]

    def frame_count(self):
        return self.db.execute("SELECT COUNT(*) FROM frames").fetchone()[0]

    def locations(self):
        return [r[0] for r in self.db.execute("SELECT DISTINCT location FROM frames ORDER BY 1")]
