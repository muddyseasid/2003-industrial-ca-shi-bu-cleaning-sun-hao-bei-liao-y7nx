import argparse
import json
from pathlib import Path
import sys

from .return_register.records import Missing, WriteConflict, export_plan
from .return_register.service import Register
from .workbench import Workbench


def main(argv=None):
    parser = argparse.ArgumentParser(description='回放交班证据、复算及签发作业')
    parser.add_argument('--file', type=Path, help='自有交班证据 JSON，默认预置演练')
    parser.add_argument('--state', type=Path, default=Path('.state') / 'receipts.sqlite3')
    commands = parser.add_subparsers(dest='action', required=True)
    for action in ('preview', 'issue', 'export', 'compare'):
        sub = commands.add_parser(action)
        sub.add_argument('--capacity', type=int)
        sub.add_argument('--limit', type=float)
        if action == 'issue':
            sub.add_argument('--fingerprint', required=True)
            sub.add_argument('--expected')
            sub.add_argument('--operator', required=True)
    commands.add_parser('audit')
    commands.add_parser('profile')
    history = commands.add_parser('history')
    history.add_argument('--after', type=int, default=0)
    single = commands.add_parser('receipt')
    single.add_argument('fingerprint')
    args = parser.parse_args(argv)
    try:
        if args.action == 'history':
            result = [row.brief() for row in Register(args.state).history(args.after)]
        elif args.action == 'receipt':
            row = Register(args.state).lookup(args.fingerprint)
            result = {'receipt': row.brief(), 'plan': row.plan}
        else:
            bench = Workbench(json.loads(args.file.read_text())) if args.file else Workbench.fixture()
            if args.action == 'audit':
                result = bench.audit
            elif args.action == 'compare':
                result = bench.compare(args.capacity, args.limit)
            elif args.action == 'profile':
                result = bench.data_profile()
            else:
                plan, fingerprint = bench.preview(args.capacity, args.limit)
                if args.action == 'export':
                    sys.stdout.write(export_plan(plan))
                    return 0
                if args.action == 'issue':
                    row, created = Register(args.state).commit(plan, args.fingerprint, args.expected, args.operator)
                    result = {'created': created, 'receipt': row.brief()}
                else:
                    result = {'plan': plan, 'fingerprint': fingerprint}
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, LookupError, WriteConflict) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
