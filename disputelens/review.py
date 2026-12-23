"""Interact with one offline case. A --db path preserves state across restarts."""
import argparse

from .engine import case_events
from .workflow import Lab, WorkerCrash


def main():
    events = case_events()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=list(events))
    parser.add_argument("--db", default=":memory:")
    args = parser.parse_args()
    lab = Lab(args.db)
    event = events[args.case]
    lab.intake(event)
    key = event["data"]["object"]["id"]
    try:
        while True:
            view = lab.view(key)
            print(f"\n{key}  {view['state']}  |  {view['writes']} simulated writes")
            print(view["decision"].upper(), view["reason"])
            for f in view["facts"]:
                print(f"[{f['key']}] {f['title']} — {f['text']}")
            print(*view["log"], sep="\n")
            if view["state"] in ("complete", "referred"):
                return
            if view["state"] == "review":
                actions = ["refer"] if view["decision"] == "escalate" else ["approve", "refer"]
            else:
                actions = ["retry"] if view["writes"] else ["dispatch", "crash", "late", "refer"]
            cmd = input(" / ".join(actions + ["quit"]) + " > ").strip()
            if cmd == "quit":
                return
            if cmd not in actions:
                continue
            if cmd == "approve":
                lab.approve(key, view["revision"])
            elif cmd in ("refer", "late"):
                lab.refer(key, late=cmd == "late")
            else:
                try:
                    lab.dispatch(key, crash=cmd == "crash")
                except WorkerCrash as error:
                    print(error)
    finally:
        lab.db.close()


if __name__ == "__main__":
    main()
