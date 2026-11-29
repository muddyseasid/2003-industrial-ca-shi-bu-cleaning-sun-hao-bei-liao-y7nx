from dataclasses import asdict, dataclass
from io import StringIO
import csv


class WriteConflict(RuntimeError):
    pass


class Stale(WriteConflict):
    pass


class Missing(LookupError):
    pass


@dataclass(frozen=True)
class Receipt:
    sequence: int
    fingerprint: str
    created: str
    operator: str
    previous: str | None
    evidence: dict
    plan: dict

    def brief(self):
        result = asdict(self)
        del result['plan']
        return result


def export_plan(plan):
    def value(cell):
        if isinstance(cell, str) and cell.lstrip().startswith(('=', '+', '-', '@')):
            return "'" + cell
        return cell

    buffer = StringIO()
    stream = csv.writer(buffer, lineterminator='\r\n')
    stream.writerow(('单号', '区域', '组合', '状态', '模型预估', '需求', '安排', '处理依据'))
    for row in plan['rows']:
        stream.writerow(tuple(value(row[key]) for key in
                              ('ticket', 'zone', 'group', 'status', 'prediction', 'requested', 'units', 'reason')))
    return buffer.getvalue()
