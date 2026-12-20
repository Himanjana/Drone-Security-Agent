"""Follow-up Q&A + one-sentence summary.

Default mode is rule-based and fully offline (retrieves from the SQLite index).
If ANTHROPIC_API_KEY is set, questions are answered by Claude using the retrieved
alerts + frames as grounding context (retrieval first, so it scales past one day).
"""
import os
import re

OBJ_WORDS = {
    "truck": "truck", "trucks": "truck", "pickup": "truck", "f150": "truck", "van": "van", "vans": "van",
    "car": "car", "cars": "car", "sedan": "car", "vehicle": "vehicle", "vehicles": "vehicle",
    "person": "person", "people": "person", "man": "person", "guard": "person", "worker": "person",
    "workers": "person", "driver": "person", "animal": "animal", "animals": "animal", "fox": "fox",
    "dog": "dog", "smoke": "smoke", "fire": "fire", "flames": "fire",
}
MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")


class Analyst:
    def __init__(self, agent, idx):
        self.agent, self.idx = agent, idx

    # ---- summary -------------------------------------------------------
    def summary(self):
        al = sorted(self.idx.alerts(), key=lambda a: -{"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}[a["severity"]])
        counts = self.idx.object_counts()
        veh = [c for c in counts if c["category"] == "vehicle"]
        ppl = sum(c["n"] for c in counts if c["category"] == "person")
        top = "; ".join(a["message"].rstrip(".") for a in al[:3])
        return (f"Over a 24-hour patrol of {self.idx.frame_count()} frames, the drone tracked {len(veh)} distinct "
                f"vehicles and {ppl} person sightings and raised {len(al)} alerts, the most serious being: {top}.")

    # ---- Q&A -----------------------------------------------------------
    def _object_in(self, q):
        for tok in re.findall(r"[a-z0-9]+", q.lower()):
            if tok in OBJ_WORDS:
                return OBJ_WORDS[tok]
        return None

    def _fmt_events(self, rows):
        return "\n".join(f"- **{r['time']}**: {r['display']}" + (f" {r['action']}" if r["action"] else "")
                         + f" at {r['zone']}" for r in rows)

    def rule_answer(self, q):
        ql, obj = q.lower(), self._object_in(q)
        if re.search(r"summar|overview|what happened", ql):
            return self.summary()
        if re.search(r"what objects|which objects|objects (were|are)|what (was|did) (seen|detected)|everything", ql):
            lines = [f"- **{c['display']}**: {c['n']} sighting(s), first {c['first']}, last {c['last']}"
                     for c in self.idx.object_counts()]
            return "Objects seen during the patrol:\n" + "\n".join(lines)
        if re.search(r"how many", ql) and obj:
            ev = self.idx.objects(object=obj)
            ent = [e for e in ev if e["action"] == "entered"]
            ans = f"**{len(ev)}** {obj} sighting(s) across the day"
            if ent:
                ans += f", with **{len(ent)}** entry event(s) at " + ", ".join(e["time"] for e in ent)
            return ans + "."
        if re.search(r"battery", ql):
            fr = self.idx.db.execute("SELECT MIN(battery) b, time FROM frames").fetchone()
            return f"Lowest drone battery was **{int(fr['b'])}%** at {fr['time']}."
        if re.search(r"critical|high severity|serious|worst", ql):
            al = [a for a in self.idx.alerts() if a["severity"] in ("CRITICAL",)]
            return "Critical alerts:\n" + "\n".join(f"- **{a['time']}** {a['message']} → _{a['recommendation']}_" for a in al)
        if re.search(r"alert|suspicious|threat|wrong|danger|recommend", ql):
            al = self.idx.alerts()
            return f"{len(al)} alerts raised:\n" + "\n".join(
                f"- **{a['time']}** [{a['severity']}] {a['message']} → _{a['recommendation']}_" for a in al)
        if re.search(r"night|midnight|after hours|overnight", ql):
            ev = [e for e in self.idx.objects() if self.agent.is_after_hours(e["ts"])]
            return "After-hours activity:\n" + self._fmt_events(ev)
        if obj:
            ev = self.idx.objects(object=obj)
            return f"All **{obj}** events ({len(ev)}):\n" + self._fmt_events(ev) if ev else f"No {obj} events found."
        rows = self.idx.query(text=q)
        if rows:
            return "Closest matching frames:\n" + "\n".join(f"- **{r['time']}** ({r['location']}): {r['description']}" for r in rows[:8])
        return "I couldn't find anything for that. Try asking about an object (truck, person), alerts, or a summary."

    def llm_answer(self, q):
        import anthropic
        al = self.idx.alerts()
        obj = self._object_in(q)
        frames = self.idx.query(object=obj) if obj else self.idx.query(text=q)
        ctx = ("ALERTS:\n" + "\n".join(f"{a['time']} [{a['severity']}] {a['message']}" for a in al)
               + "\n\nRELEVANT FRAMES:\n" + "\n".join(f"{f['time']} @ {f['location']}: {f['description']}" for f in (frames or self.idx.query())[:60]))
        r = anthropic.Anthropic().messages.create(
            model=MODEL, max_tokens=500,
            system="You are a drone security analyst. Answer ONLY from the provided context. Be concise and cite times.",
            messages=[{"role": "user", "content": f"{ctx}\n\nQuestion: {q}"}])
        return r.content[0].text

    def ask(self, q, use_llm=True):
        if use_llm and os.getenv("ANTHROPIC_API_KEY"):
            try:
                return self.llm_answer(q)
            except Exception:
                pass
        return self.rule_answer(q)
