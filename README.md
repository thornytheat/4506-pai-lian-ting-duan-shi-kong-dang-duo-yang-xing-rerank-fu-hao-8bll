> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 排练厅短时空档多样性重排

社区文化演出排练协调员处理排练厅短时预约意向，从本地业务登记册得到分散在运营方和档段之间的有效空档首屏。硬性人数、期限和重叠时段约束；在有效档内用运营方覆盖和时窗新颖性选择首屏。

## 本地操作

Python 3.11 标准库即可运行。命令输出 JSON。首次使用可以先跑包含一次状态变更的完整流程。

```sh
export PYTHONPATH=src
python3 -m rehearsaldesk demo --dirty
python3 -m unittest discover -s tests -v
```

`demo` 使用独立临时库。`--dirty` 接收无效条目、发布有效增量并重新读库，返回两次查询、变更单和旧回执结果。日常使用可保留状态并逐条提交。

```sh
python3 -m rehearsaldesk seed
python3 -m rehearsaldesk rank-studios --file sample_data/request.json --use-sample-reader
python3 -m rehearsaldesk editions
```

## HTTP 服务

```sh
docker compose up --build -d
curl -fsS http://127.0.0.1:18205/healthz
curl -fsS http://127.0.0.1:18205/routes
docker compose exec -T app python3 -m rehearsaldesk demo --dirty
docker compose exec -T app python3 -m unittest discover -s tests -v
docker compose down
```

`POST /api/rank-studios` 接收与 CLI 相同的查询 JSON。`/api/receipt/{id}` 回读证据。Compose 的 `register` 卷保留登记册与回执。变更动作、输入约束和访问凭据说明见 [接口与运行数据](docs/SPEC.md)。
