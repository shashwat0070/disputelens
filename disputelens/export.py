"""Build a standalone interactive replay from actual executions of the lab."""
import json
from pathlib import Path
from .engine import ROOT, case_events
from .workflow import Lab, WorkerCrash
from .second_opinion import evaluate


def replay(event, steps):
    lab = Lab()
    try:
        lab.intake(event)
        key = event["data"]["object"]["id"]
        for step in steps:
            if step == "approve":
                lab.approve(key, lab.view(key)["revision"])
            elif step in ("late", "refer"):
                lab.refer(key, late=step == "late")
            elif step in ("send", "retry", "crash"):
                try:
                    lab.dispatch(key, crash=step == "crash")
                except WorkerCrash:
                    pass
            else:
                raise ValueError(step)
        return lab.view(key)
    finally:
        lab.db.close()


def make_graph(event):
    base = replay(event, [])
    paths = {"review": [], "refer": ["refer"]}
    if base["decision"] != "escalate":
        paths.update(approved=["approve"], late=["approve","late"], complete=["approve","send"],
                     crash=["approve","crash"], recovered=["approve","crash","retry"],
                     declined=["approve","refer"])
    states = {}
    for name, path in paths.items():
        result = replay(event, path)
        states[name] = {k: result[k] for k in ("state","writes","log")}
        if name == "late":
            states[name]["amendment"] = {k: result[k] for k in ("decision","reason","title","facts","revision")}
    return dict(case=base, states=states)


def build():
    template = (ROOT/"static"/"index.html").read_text(encoding="utf-8")
    data = {key: make_graph(ev) for key, ev in case_events().items()}
    for version in ("v1", "v2", "v3"):
        for row in evaluate(recorded=version):
            entry = data[row["case"]]
            entry.setdefault("opinions", {})[version] = {
                k: row[k] for k in ("decision", "route", "gaps", "seconds", "citations")
            }
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return template.replace("/*DATA*/", encoded)


if __name__ == "__main__":
    output = Path("DisputeLens.html")
    output.write_text(build(), encoding="utf8")
    print("Open", output.resolve())
