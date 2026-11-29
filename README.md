# 工业擦拭布清洗损耗备料

洗涤工段长使用本工程处理送洗货主。模型输出返还损耗（公斤），再结合现场证据决定本班资源去向。

## 运行

```sh
docker compose up --build -d
docker compose exec -T app pytest -q
docker compose exec -T app python -m rag_cycle.cli audit
docker compose exec -T app python -m rag_cycle.cli preview
docker compose exec -T app python -m rag_cycle.cli export
```

提供 CLI 和 HTTP API。 接口说明见 `/docs`。Docker 以外可安装 `requirements.txt` 并设置 `PYTHONPATH=src`。不联网下载模型或样本。演练样本由确定性程序合成，与任何真实客户、资产和生产记录无关。

## 交班

- 备料必须按包向上取整。
- 货主可交付量严禁超过本批独立库存和实际重量。
- 洗涤线资格分本线/借用/复核：换线后本线实绩不足时借用健康他线模型照常备料；连续少备整包的偏移线只转本线复核，别线不受影响。回放每单只用当时已确认实绩，晚到实绩重算资格且旧回放结论留档可查。
- 在预览中检查复核卡、模型留出验证和已安排数量。签发须传该预览指纹以及当前签发指纹。重复签发回读原凭证，旧版本与并行写入发生冲突时保留最新记录。
- `GET /api/profile` 查看隔离记录，`GET /api/model/audit` 查看训练与留出验证，`GET /api/tickets/{ticket}` 回查观测源。`GET /api/plan` 预览，`POST /api/plan/issue` 签发。`GET /api/export` 下载清单，`GET /api/compare?capacity=0` 回读额度变更在各区域的调入调出。`GET /api/lines` 核对各洗涤线资格与恢复时间，`GET /api/replay` 回放每单资格依据，`POST /api/replay/archive` 留档。单据依据显示测量扰动对预测的影响。

[业务契约](docs/SPEC.md) · [模块与测试](docs/DEPTH.md) · [交班与回放](docs/OPERATIONS.md)
