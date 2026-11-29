# AI/ML · 传统 ML 深度登记

## 功能模块

| 模块 | 责任 | 依赖 | 核心文件 | 测试文件 |
| --- | --- | --- | --- | --- |
| M1 | 可追溯收单与修订 | 无 | `src/rag_cycle/laundry_intake/service.py` | `tests/test_intake.py` |
| M2 | 训练和在线特征投影 | M1 | `src/rag_cycle/textile_features/service.py` | `tests/test_features.py` |
| M3 | 拟合及偏离识别 | M2 | `src/rag_cycle/mass_regression/service.py` | `tests/test_model.py` |
| M4 | 时间留出与误差估计 | M3 | `src/rag_cycle/loss_backtest/service.py` | `tests/test_review.py` |
| M5 | 业务约束及资源安排 | M3 | `src/rag_cycle/stock_issues/service.py` | `tests/test_planning.py` |
| M6 | 发布台账及版本回读 | M1 | `src/rag_cycle/return_register/service.py` | `tests/test_ledger.py` |
| M7 | 洗涤线备料资格滚动回放 | M3 | `src/rag_cycle/line_eligibility/replay.py` | `tests/test_line_eligibility.py` |

## 深度登记

| 编号 | 现场风险 | 预期 | 核心文件 | 复现测试 |
| --- | --- | --- | --- | --- |
| TRAP-20 | 同号修订冲突 | 最高版本冲突后整单隔离 | `src/rag_cycle/laundry_intake/service.py` | `tests/test_intake.py::test_conflicting_latest_is_quarantined` |
| TRAP-42 | 未来资料污染训练 | 留出期开始之后确认的实绩无法进入训练 | `src/rag_cycle/loss_backtest/service.py` | `tests/test_review.py::test_future_label_cannot_train` |
| TRAP-43 | 空评估分组 | 空留出保留空指标 | `src/rag_cycle/loss_backtest/service.py` | `tests/test_review.py::test_empty_holdout_has_no_loss` |
| TRAP-44 | 新作业区高分误放 | 未知区域有显式复核原因 | `src/rag_cycle/mass_regression/service.py` | `tests/test_model.py::test_new_zone_is_distinct` |
| TRAP-53 | 批量推理受相邻行影响 | 输入顺序影响不了同一单项预测 | `src/rag_cycle/mass_regression/service.py` | `tests/test_model.py::test_prediction_is_independent` |
| TRAP-54 | 重算读取旧特征快照 | 更改观测数值后特征向量重新投影 | `src/rag_cycle/textile_features/service.py` | `tests/test_features.py::test_changed_readings_are_reflected` |
| TRAP-24 | 资源超账 | 零额度不产生安排量 | `src/rag_cycle/stock_issues/service.py` | `tests/test_planning.py::test_zero_capacity_cannot_allocate` |
| TRAP-26 | 重试重复签发 | 重复签发返回原凭证 | `src/rag_cycle/return_register/service.py` | `tests/test_ledger.py::test_duplicate_issue_keeps_first_receipt` |
| TRAP-60 | 回放偷看未来实绩 | 每步训练证据与误差统计按确认时点截断 | `src/rag_cycle/line_eligibility/replay.py` | `tests/test_line_eligibility.py::test_replay_uses_only_confirmed_evidence_at_each_step` |
| TRAP-61 | 分布偏移仍照常备料 | 连续 3 单少备整包本线转复核，别线不受影响 | `src/rag_cycle/line_eligibility/replay.py` | `tests/test_line_eligibility.py::test_consecutive_short_packs_moves_line_to_review` |
| TRAP-62 | 晚到实绩覆盖旧回放 | 证据变化生成新 run，旧 run 不可变留档可查 | `src/rag_cycle/line_eligibility/archive.py` | `tests/test_line_eligibility.py::test_archive_keeps_old_conclusion_when_late_actual_arrives` |
| TRAP-63 | 复核线无法恢复 | 连续 5 单监控无少备整包才恢复本线备料 | `src/rag_cycle/line_eligibility/replay.py` | `tests/test_line_eligibility.py::test_recovery_requires_clean_streak_after_review` |
| TRAP-64 | 停用预测耽误整线备料 | 冷启动先借健康他线模型，复核线才停派 | `src/rag_cycle/stock_issues/service.py` | `tests/test_line_eligibility.py::test_zone_borrows_before_own_model_matures` |
| TRAP-65 | 恢复时间无据可查 | 预览面板暴露停用/恢复时间线 | `src/rag_cycle/workbench.py` | `tests/test_line_eligibility.py::test_preview_panel_exposes_resume_and_suspend_timing` |
