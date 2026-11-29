from dataclasses import asdict
from math import isfinite

from .settings import SPEC
from .laundry_intake.service import instant, read_fixture, signature, snapshot
from .textile_features.service import describe
from .mass_regression.service import fit, predict
from .mass_regression.explain import local_probe, training_identity
from .stock_issues.compare import compare
from .loss_backtest.service import assess, error_allowance, split_samples
from .line_eligibility.replay import Replay
from .line_eligibility.policy import BORROWED, OWN_LINE, REVIEW
from .stock_issues.service import assemble


class Workbench:
    def __init__(self, payload):
        self.payload = payload
        self.cutoff = instant(payload['cutoff'])
        self.rows, self.exceptions = snapshot(payload['tickets'], self.cutoff)
        self.split = split_samples(self.rows, self.cutoff)
        self.model = fit(self.split.train)
        self.audit = assess(self.model, self.split)
        self.audit['training_identity'] = training_identity(self.split.train)
        self.slack = error_allowance(self.model, self.split)
        self.source_hash = signature(payload)
        self.replay = Replay(self.rows, self.cutoff)
        self.eligibility = self._build_eligibility()

    def _build_eligibility(self):
        """把回放截点的各线资格翻译成待处理单的预测来源。

        借用线在本线证据不足时借用他线模型；复核线不派出备料。捐赠线模型按
        回放最后一步同样的成熟证据重新拟合，保证与回放时点一致。
        """
        result = {}
        donor_models = {}
        for row in self.split.pending:
            mode, donor = self.replay.current_mode(row.zone)
            donor_model = None
            if mode == BORROWED and donor is not None:
                if donor not in donor_models:
                    donor_models[donor] = self.replay.model_for(donor, self.cutoff)
                donor_model = donor_models[donor]
            result[row.ticket] = (mode, donor, donor_model)
        return result

    def line_panel(self):
        """交班预览中的各洗涤线资格面板，含恢复/停用时间。"""
        panel = []
        for status in self.replay.zone_statuses():
            panel.append({'zone': status.zone, 'mode': status.mode, 'since': status.since,
                          'matured_orders': status.matured, 'short_pack_events': status.short_events,
                          'consecutive_short': status.consecutive_short, 'clean_streak': status.clean_streak,
                          'donor': status.donor, 'transitions': list(status.transitions)})
        return panel

    @classmethod
    def fixture(cls):
        return cls(read_fixture())

    def preview(self, capacity=None, limit=None):
        capacity = SPEC['capacity'] if capacity is None else capacity
        limit = SPEC['limit'] if limit is None else limit
        if type(capacity) is not int or not 0 <= capacity <= 1000:
            raise ValueError('作业额度须为 0–1000 的整数')
        if isinstance(limit, bool) or not isinstance(limit, (float, int)) or not isfinite(limit) or limit < 0:
            raise ValueError('业务阈值须为有限非负数')
        if SPEC['kind'] == 'probability' and limit > 1:
            raise ValueError('概率阈值不得大于 1')
        result = assemble(self.split.pending, self.model, capacity, float(limit), self.slack,
                          eligibility=self.eligibility)
        units = sum(row['units'] for row in result)
        overhead = 2 * len({row['group'] for row in result if row['units']}) if SPEC['code'] == '2013' else 0
        plan = {'name': SPEC['name'], 'algorithm': SPEC['algorithm'], 'target': SPEC['target'], 'unit': SPEC['unit'],
                'cutoff': self.cutoff.isoformat(), 'source_hash': self.source_hash, 'audit': self.audit,
                'capacity': capacity, 'limit': float(limit), 'allocated': units, 'overhead': overhead, 'resource_use': units + overhead,
                'quarantined': len(self.exceptions), 'line_eligibility': self.line_panel(), 'rows': result}
        return plan, signature(plan)

    def incident(self, ticket):
        row = next((row for row in self.split.pending if row.ticket == ticket), None)
        if row is None:
            raise LookupError('没有该待处理单据')
        outcome = asdict(predict(self.model, row))
        return {'id': row.ticket, 'group': row.group, 'received': row.received.isoformat(),
                'revision': row.revision, 'measurements': dict(zip(SPEC['features'], row.readings)),
                'model': outcome, 'sensitivity': local_probe(self.model, row)}

    def compare(self, capacity=None, limit=None):
        usual, _ = self.preview()
        adjusted, fingerprint = self.preview(capacity, limit)
        return {'fingerprint': fingerprint, 'comparison': compare(usual, adjusted)}

    def data_profile(self):
        return {'accepted': len(self.rows), 'excluded': self.exceptions, 'cutoff': self.cutoff.isoformat(),
                'features': describe(self.model.frame)}
