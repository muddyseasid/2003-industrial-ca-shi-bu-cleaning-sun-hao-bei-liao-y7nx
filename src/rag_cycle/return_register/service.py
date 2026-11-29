from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from ..laundry_intake.service import canonical, signature
from .records import Missing, Receipt, Stale, WriteConflict


class Register:
    def __init__(self, location):
        self.path = Path(location)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction(write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS receipts (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                fingerprint TEXT NOT NULL UNIQUE, created TEXT NOT NULL,
                operator TEXT NOT NULL, previous TEXT,
                evidence TEXT NOT NULL, plan TEXT NOT NULL,
                FOREIGN KEY(previous) REFERENCES receipts(fingerprint))''')

    @contextmanager
    def transaction(self, write=False):
        connection = sqlite3.connect(self.path, timeout=12, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def load(row):
        if row is None:
            return None
        plan = json.loads(row['plan'])
        if row['fingerprint'] != signature(plan):
            raise WriteConflict('存档内容完整性校验失败')
        return Receipt(row['seq'], row['fingerprint'], row['created'], row['operator'],
                       row['previous'], json.loads(row['evidence']), plan)

    def commit(self, plan, requested, expected, operator):
        actual = signature(plan)
        if actual != requested:
            raise WriteConflict('预览依据已改动，请重新预览')
        if not isinstance(operator, str) or not operator.strip() or len(operator.strip()) > 40:
            raise ValueError('签发人须为 1–40 个字符')
        if not any(row['units'] for row in plan['rows']):
            raise WriteConflict('没有可签发的作业')
        evidence = {'model': plan['algorithm'], 'cutoff': plan['cutoff'], 'audit': plan['audit'],
                    'source_hash': plan['source_hash'], 'resources': plan['allocated']}
        with self.transaction(write=True) as db:
            prior = self.load(db.execute('SELECT * FROM receipts WHERE fingerprint=?', (actual,)).fetchone())
            if prior:
                return prior, False
            latest = db.execute('SELECT fingerprint FROM receipts ORDER BY seq DESC LIMIT 1').fetchone()
            active = latest['fingerprint'] if latest else None
            if expected != active:
                raise Stale('签发清单已被其他交接更新，请重新回读')
            db.execute('INSERT INTO receipts(fingerprint,created,operator,previous,evidence,plan) VALUES(?,?,?,?,?,?)',
                       (actual, datetime.now(timezone.utc).isoformat(), operator.strip(), active,
                        canonical(evidence), canonical(plan)))
            return self.load(db.execute('SELECT * FROM receipts WHERE fingerprint=?', (actual,)).fetchone()), True

    def head(self):
        with self.transaction() as db:
            return self.load(db.execute('SELECT * FROM receipts ORDER BY seq DESC LIMIT 1').fetchone())

    def lookup(self, fingerprint):
        with self.transaction() as db:
            row = self.load(db.execute('SELECT * FROM receipts WHERE fingerprint=?', (fingerprint,)).fetchone())
            if row is None:
                raise Missing('找不到这次历史签发')
            return row

    def history(self, after=0, count=20):
        if type(after) is not int or after < 0 or type(count) is not int or not 1 <= count <= 100:
            raise ValueError('历史页游标或范围无效')
        with self.transaction() as db:
            result = db.execute('SELECT * FROM receipts WHERE seq>? ORDER BY seq LIMIT ?', (after, count)).fetchall()
            return [self.load(row) for row in result]
