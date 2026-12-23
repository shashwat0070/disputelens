"""Inspect an investigation or list the available synthetic cases."""
import argparse

from .engine import case_events, investigate


def main():
    events = case_events()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", choices=list(events))
    args = parser.parse_args()
    for ref, event in events.items():
        if args.case and ref != args.case:
            continue
        report = investigate(event)
        print(f"DL-{ref}   {report['decision'].upper():9}  {report['title']}")
        if args.case:
            print(report["reason"], "\n")
            for fact in report["facts"]:
                print(f"[{fact['key']}] {fact['title']} · {fact['text']}")
            for space in report["workspaces"]:
                if not space["included"]:
                    print(f"\nExcluded from evidence · {space['workspace']} · {space['calls']:,} calls")


if __name__ == "__main__":
    main()
