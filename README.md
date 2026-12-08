# 出处 · 考古拓片图记出处页联签

北岸档案站和页岩博物馆共同整理带印记的合成拓片。现场保全员原先见到图样才反查出土方格，拓片柜号和原印记封条分在两个表里，收录方也难核对来源签章。本项目针对已登记的出土资料做图记判别和出处页联签。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18621/health
```

网关 18621、API 19621、数据库 18121。查看 `GET /openapi.json`，用 `POST /auth/login` 换取 Bearer token。管理员 `admin/admin-wangxu-demo` 登馆际来源、出土地格和标签库，接收端会签。值班员 `operator/operator-wangxu-demo` 登交接、拓片、挂保全凭据并作来源签。只读 `viewer/viewer-wangxu-demo` 查两地封页与判别。

1. 08:50 北岸发掘 `SITE-N12/GRID-C7` 登记原件 `STAMP-N7` 与封签 `SEAL-N7`。
2. 09:10 北岸档案提交同格同原件的柜交接 `GO-N7`。若把南岭印记或错误封签带入，登记会拒绝。
3. 记录拓片 `PHOTO-N7` 摘要及 13 笔画、0.84 圆度、6.3 mm 间距、1 分叉，派 worker 评级。
4. LDA 以本发掘的 24 份示例项目进行三类区分。当前图记以两维判别坐标归到环形类。结果与原件已登记类不相容则拒签。
5. 把拓片挂到实际方格交接凭据。若暂无交接可以留判别结果，但不能进入联签。
6. 来源馆先签，接收馆再按自己的角色与凭据签入出处页。签出后原件封条、交接编号、分类输入摘要和两馆身份可核读。

分类输入来自归档描述符，拓片图像仍在外部证据柜。模型提供匹配情况，签发要求地格、保全和两馆分别核查均成立。5 服务是 Python 3.11/FastAPI、PostgreSQL、Redis、worker、Nginx。业务在 `backend/domain`，数据定义在 `backend/migrations`，种子用 `backend/scripts/seed_demo.py`。角色见 `001_core.sql`，类别见 `excavation_registry.py`、`010_excavation_seals.sql` 与 `020_rubbing_descriptors.sql`，联签角色见 `030_joint_provenance.sql` 及 `joint_routes.py`。本地安装依赖并配置数据库、Redis、JWT，在 `backend` 运行 `uvicorn main:app` 及 `python -m core.queue_worker`。许可证见 [LICENSE](LICENSE)。

## 同原印补录批次、证据贴近闸口与重试幂等

`040_ring_evidence_batch.sql` 为环类原印补录场景补齐了三块能力：

- `source_imprints` 增加原印自身的四维实测读数（缺省取该类规范值：环形 `13/0.84/6.3mm/1`）；`known_mark_descriptors.original` 把每份参考图记挂到具体原印（如 `STAMP-N7`），同一枚环类原印可登记任意多份补录。
- `provenance_predictions` 记录 `evidence_distance / evidence_close / reason_code / verify_reason / resolved_at`，`rubbing_dossiers` 记录 `registered_at / batch_ref`，用于“登记→判别可回读”的百分位计时与待核缘由回读。
- `registration_batches` 是批次幂等台账：同一 `batch_ref` 且载荷摘要一致的重试直接回放首次结果（HTTP 200、`replayed=true`），不会重复插入参考份数、拓片或派单。

批量入口（操作员/管理员）：

```sh
curl -s -X POST http://127.0.0.1:19621/intake/batches \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"batch_ref":"BATCH-0042","references":[...],"rubbings":[...]}'
```

同一处理器也挂在 `/batches`、`/descriptors/batch`、`/rubbings/batch`；`GET /intake/batches/{batch_ref}` 回读批次内每件的判别状态与 `registration_to_readback_ms`。不带 `batch_ref` 重放时，描述符 `ref` 与拓片 `code` 的主键冲突走 `ON CONFLICT DO NOTHING`，同样只生效一次。

签认侧的不变量：

1. **参考份数不决定可签性。** LDA 仍按站点参考盘判类；`domain/evidence.py` 另算拓片四维特征与**所用原印实测读数**的归一化欧氏距离（尺度 `strokes=3、roundness=0.10、spacing_mm=1.5、forks=2`，容差 `EVIDENCE_DISTANCE_LIMIT=2.0`，可用环境变量覆盖）。补录同一原印只会移动 LDA 边界/先验，不能放宽这条与份数无关的证据闸。距离超限的边界件在源馆、接收馆两次签认都会收到 409 和中文待核缘由，且不产生出处页。
2. **足够贴近原印的仍正常签出。** 判类与原印一致、置信度 ≥ `SIGN_CONFIDENCE_MIN`（默认 0.65）且距离在容差内的拓片，照常完成两馆签认。
3. **重试不丢记录。** `POST /rubbings/{code}/source-signature` 对已有源馆签名原样返回；`POST /rubbings/{code}/provenance` 对已有出处页回放完整页与双签名；任何补录重试都不删除或改写已签页与签名。
4. **按原拓片回读可见原印与缘由。** `GET /rubbings/{code}` 除 `rubbing` 与 `graphic_evidence` 外，返回 `original_imprint`（含 `source_seal` 与实测特征）、`verification`（`status/reason_code/reason/evidence_distance/close_enough/checks`）以及 `used_original`、`original_seal`、`verify_reason` 等扁平别名；未判别时给出 `AWAITING_CLASSIFICATION` 说明。
5. **性能。** 104 份参考图记与 120 件拓片同批进入时，单件登记到判别可回读的 P95 实测约 5–9 秒（高负载共享主机），远低于 35 秒上限；单件逐件登记路径的服务端 P95 约 0.4 秒。

完整场景（80 份同原印补录、104+120 同批、贴近边界件走完两馆签认、被份数推回环类但证据偏远的陷阱件被拒、批次/签认重试幂等、P95 与回读断言）可在已启动的栈上运行：

```sh
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
ACCEPTANCE_BASE_URL=http://127.0.0.1:18621 python backend/scripts/acceptance_batch.py
# 或直连 API：ACCEPTANCE_BASE_URL=http://127.0.0.1:19621 python scripts/acceptance_batch.py
```

## 目录结构

```text
├── backend/                       FastAPI 应用、业务处理和后台任务
│   ├── main.py                    应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                 构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt           Python 依赖清单
│   ├── core/                      运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py              读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py         登录和身份查询接口
│   │   ├── jobs.py                后台任务入队与状态查询
│   │   └── queue_worker.py        从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                    出土地格、实物拓片、图记判别与出处页联签
│   │   ├── routes.py              业务 API 的路由入口
│   │   ├── rubbing_catalog.py     登记拓片及对应实物编号
│   │   ├── lda_projection.py      以线性判别分析投影图记特征
│   │   ├── projection_service.py  使用图记库生成拓片候选并落证据裁决
│   │   ├── evidence.py            与所用原印的特征贴近距离及待核缘由（与参考份数无关）
│   │   ├── batch_intake.py        104 参考图记 + 120 拓片同批登记与批次幂等
│   │   ├── batch_routes.py        /intake/batches 等批量补录与重试回读接口
│   │   ├── joint_page.py          生成并会签拓片出处页（含幂等签认与证据闸）
│   │   ├── tasks.py               为 worker 注册本项目的异步任务
│   │   └── seed.py                准备业务演示数据
│   ├── migrations/                按编号执行的 PostgreSQL 迁移，覆盖出土印记、拓片特征、联签来源与补录批次
│   │   ├── 001_core.sql           创建账号、审计事件和任务队列表
│   │   └── 040_ring_evidence_batch.sql  原印实测读数、参考件挂原印、证据裁决与批次幂等台账
│   └── scripts/                   演示环境初始化命令
│       ├── seed_demo.py           初始化演示账号并导入业务样例
│       └── acceptance_batch.py    104+120 补录批次/证据闸口/幂等重试/P95 验收脚本
├── gateway/                       Nginx 网关配置
│   └── default.conf               转发 HTTP 请求到 API，并限制登录频率
├── .env.example                   本地启动所需的环境变量示例
└── docker-compose.yml             编排网关、API、worker、PostgreSQL 与 Redis
```
