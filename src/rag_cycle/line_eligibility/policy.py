"""资格判定阈值。所有阈值只依赖回放时点之前已确认的实绩。"""

# 本线自拟合所需的最少已成熟训练证据（与 mass_regression.fit 对齐）。
MIN_OWN_SAMPLES = 24
# 误差统计所需的最少已评估订单；不足时不给可排名误差。
MIN_ERROR_SAMPLES = 8
# 连续少备整包达到该次数后，本线转复核。
CONSECUTIVE_SHORT_LIMIT = 3
# 复核后连续无少备整包达到该次数，才恢复本线备料。
RECOVERY_CLEAN_ORDERS = 5
# 训练证据须比回放时点早出的成熟间隔（天），与 loss_backtest 的留出间隔一致。
MATURITY_DAYS = 8
# 备料按包向上取整的包重（公斤），与 stock_issues.business 对齐。
PACK_KG = 5.0

# 资格状态。
REVIEW = '复核'
OWN_LINE = '本线'
BORROWED = '借用'
