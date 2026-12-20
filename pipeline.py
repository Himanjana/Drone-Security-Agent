from agent import SecurityAgent
from dataset import load_frames
from index import FrameIndex


def run(frames=None, rules=None):
    """Ingest -> detect -> log -> alert -> index, frame by frame (streaming-style)."""
    agent, idx = SecurityAgent(rules), FrameIndex()
    for f in (frames if frames is not None else load_frames()):
        res = agent.process(f)
        idx.add_frame(f, res["detections"])
        idx.add_logs(res["logs"])
        idx.add_alerts(res["alerts"])
    return agent, idx
