"""Small operational entry point. Workflow acceptance is implemented separately."""
import argparse
import json
from .store import Store, restore

def main():
    parser = argparse.ArgumentParser(description="Public-data SQLite audit/restore (no accounts)")
    sub = parser.add_subparsers(dest="command", required=True)
    audit = sub.add_parser("audit")
    audit.add_argument("database")
    restore_parser = sub.add_parser("restore")
    restore_parser.add_argument("backup")
    restore_parser.add_argument("manifest")
    restore_parser.add_argument("destination")
    args = parser.parse_args()
    if args.command == "restore":
        result = restore(args.backup, args.manifest, args.destination)
    else:
        store = Store(args.database)
        try:
            result = store.audit()
        finally:
            store.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result.get("ok", True):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
