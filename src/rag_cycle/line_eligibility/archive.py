"""回放结论的不可变留档。

每次回放以截点和证据指纹确定 run_id：同一证据重跑得到同一 run_id 并回读原结
论；晚到实绩改变证据指纹后产生新的 run_id，旧结论原样保留可查。
"""
from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3

from ..laundry_intake.service import canonical, signature
from .replay import Replay


@dataclass(frozen=True)
class ReplayRun:
    run_id: str
    created: str
    cutoff: str
    source_hash: str
    summary: dict
    events: list


class ReplayArchive:
    def __init__(self, location):
        self.path = Path(location)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction(write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS replay_runs (
                run_id TEXT PRIMARY KEY, created TEXT NOT NULL,
                cutoff TEXT, source_hash TEXT NOT NULL,
                summary TEXT NOT NULL, events TEXT NOT NULL)''')

    @contextmanager
    def transaction(self, write=False):
        connection = sqlite3.connect(self.path, timeout=12, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _summary(replay):
        return {'zones': [status.__dict__.copy() for status in replay.zone_statuses()],
                'events': len(replay.events)}

    @staticmethod
    def build_run_id(cutoff, source_hash, summary, events):
        body = {'cutoff': cutoff, 'source_hash': source_hash,
                'summary': summary, 'events': events}
        return signature(body)

    def save(self, replay, source_hash):
        """写入回放结论；同证据重跑时回读原记录。返回 (run_id, created)。"""
        cutoff = replay.cutoff.isoformat() if replay.cutoff is not None else None
        summary = self._summary(replay)
        events = replay.as_dicts()
        run_id = self.build_run_id(cutoff, source_hash, summary, events)
        with self.transaction(write=True) as db:
            existing = db.execute('SELECT run_id FROM replay_runs WHERE run_id=?', (run_id,)).fetchone()
            if existing:
                return run_id, False
            from datetime import datetime, timezone
            db.execute('INSERT INTO replay_runs(run_id,created,cutoff,source_hash,summary,events) '
                       'VALUES(?,?,?,?,?,?)',
                       (run_id, datetime.now(timezone.utc).isoformat(), cutoff, source_hash,
                        canonical(summary), canonical(events)))
            return run_id, True

    def _load(self, row):
        if row is None:
            return None
        return ReplayRun(row['run_id'], row['created'], row['cutoff'], row['source_hash'],
                         json.loads(row['summary']), json.loads(row['events']))

    def get(self, run_id):
        with self.transaction() as db:
            row = db.execute('SELECT * FROM replay_runs WHERE run_id=?', (run_id,)).fetchone()
        if row is None:
            raise LookupError('找不到这次回放结论')
        return self._load(row)

    def history(self):
        with self.transaction() as db:
            rows = db.execute('SELECT * FROM replay_runs ORDER BY created, rowid').fetchall()
        return [self._load(row) for row in rows]
