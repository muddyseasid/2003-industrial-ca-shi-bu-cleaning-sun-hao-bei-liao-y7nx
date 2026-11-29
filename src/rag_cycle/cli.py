import argparse
import json
from pathlib import Path
import sys

from .return_register.records import Missing, WriteConflict, export_plan
from .return_register.service import Register
from .line_eligibility.archive import ReplayArchive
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
    commands.add_parser('lines')
    replay = commands.add_parser('replay')
    replay.add_argument('--zone')
    replay.add_argument('--save', action='store_true', help='把本次回放结论写入留档')
    history = commands.add_parser('history')
    history.add_argument('--after', type=int, default=0)
    single = commands.add_parser('receipt')
    single.add_argument('fingerprint')
    run = commands.add_parser('replay-run')
    run.add_argument('run_id')
    args = parser.parse_args(argv)
    try:
        if args.action == 'history':
            result = [row.brief() for row in Register(args.state).history(args.after)]
        elif args.action == 'receipt':
            row = Register(args.state).lookup(args.fingerprint)
            result = {'receipt': row.brief(), 'plan': row.plan}
        elif args.action == 'replay-run':
            result = ReplayArchive(args.state).get(args.run_id).__dict__
        else:
            bench = Workbench(json.loads(args.file.read_text())) if args.file else Workbench.fixture()
            if args.action == 'audit':
                result = bench.audit
            elif args.action == 'compare':
                result = bench.compare(args.capacity, args.limit)
            elif args.action == 'profile':
                result = bench.data_profile()
            elif args.action == 'lines':
                result = bench.line_panel()
            elif args.action == 'replay':
                events = bench.replay.zone_events(args.zone) if args.zone else bench.replay.events
                result = {'cutoff': bench.cutoff.isoformat(), 'source_hash': bench.source_hash,
                          'zones': bench.line_panel(),
                          'events': [event.__dict__.copy() for event in events]}
                if args.save:
                    run_id, created = ReplayArchive(args.state).save(bench.replay, bench.source_hash)
                    result['run_id'] = run_id
                    result['archived'] = created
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
