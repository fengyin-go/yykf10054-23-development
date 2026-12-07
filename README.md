# 故障诊断台

本地分类模型根据设备运行参数和历史检修记录判断故障类型，展示判断依据并将低置信度预测交给人工研判。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 设备台账 | `device` | 设备 | 设备编号、设备名称、设备类型 |
| 运行参数 | `parameter` | 参数 | 参数编号、参数名称、当前数值 |
| 诊断模型 | `model` | 模型 | 模型版本、训练日期、准确率值 |
| 诊断预测 | `prediction` | 预测 | 预测编号、设备编号、预测故障 |
| 人工研判 | `review` | 研判 | 研判编号、原预测项、研判意见 |
| 维修记录 | `repair_log` | 维修记录 | 记录编号、故障类型、报修时间 |
| 传感器校准 | `sensor` | 传感器 | 传感器编号、安装位置、校准日期 |
| 趋势分析 | `trend` | 趋势 | 趋势编号、参数编号、变化方向 |
| 振动监测 | `vibration` | 振动 | 监测编号、振动频率、振幅数值 |
| 温度热像 | `thermal` | 温度 | 热像编号、最高温度、异常区域 |
| 润滑油分析 | `lubrication` | 润滑油 | 油样编号、采样日期、粘度数值 |
| 部件关联 | `component` | 部件 | 部件编号、部件名称、适用设备 |
| 训练样本 | `training` | 样本 | 样本编号、故障现象、标注类型 |
| 纠错记录 | `feedback` | 纠错 | 纠错编号、错误预测、正确故障 |
| 停机记录 | `downtime` | 停机 | 停机编号、设备编号、停机时长 |
| 诊断规则 | `rule` | 规则 | 规则编号、规则条件、故障类型 |
| 告警策略 | `alarm` | 告警 | 策略编号、告警级别、通知方式 |
| 检修计划 | `plan` | 计划 | 计划编号、设备编号、计划日期 |
| 可靠性指标 | `mtbf` | 可靠性 | 指标编号、MTBF值、MTTR值 |
| 诊断审计 | `audit` | 审计 | 审计编号、诊断时间、模型版本 |
| 标注申诉 | `appeal` | 申诉 | 申诉编号、样本编号、争议标签、证据说明、申诉状态 |
| 试诊凭据 | `credential` | 试诊凭据 | 凭据编号、候选模型、申诉编号、凭据状态 |
| 试诊记录 | `trial` | 试诊记录 | 试诊编号、候选模型、试诊标签、诊断结果、结果详情 |

## 标注申诉与候选试诊流转

训练样本页新增面向算法员的标注申诉入口，把「已申请复核的训练标签」关联到候选模型的
**暂停试诊凭据**，形成可追溯、可按笔恢复的状态流转：

```text
训练样本（争议标签 + 样本原文快照保留，原标注不改写）
  └─ 发起申诉（训练样本行内「发起申诉」）
       ├─ 新建 appeal：待复核 →（开始复核）→ 复核中 → 复核驳回 / 复核支持
       ├─ 新建 credential：暂停中（与申诉一一对应，记录争议标签/样本原文）
       └─ 候选模型 model.接单状态 汇总为「暂停接单」
             ├─ GET /api/model/{id}/eligibility 用暂停凭据检查试诊资格
             ├─ 存在暂停中凭据时，POST /api/model/{id}/actions {action:"发起试诊"} 被拒绝
             └─ 试诊结果 trial.结果详情 回写 appeal_no/credential_no，
                GET /api/trial/{id}/appeal 可从实际模型结果定位申诉
  └─ 复核办结后「恢复资格」（/api/appeal/{id}/restore 或训练样本页按申诉恢复）
       └─ 只解除本笔申诉对应的那张凭据，再按剩余凭据汇总接单状态：
          同一故障样本的第二笔独立申诉未办结时，第一次恢复不会复活候选接单状态
```

关键约束：

- 申诉只允许关联**候选模型**；对「值班模型」发起申诉会被拒绝，任何流转都不修改值班模型。
- 申诉全程保留样本的`争议标签`（发起时的`标注类型`快照）与`样本原文`，复核/恢复不改写它们。
- 每笔申诉一张独立凭据；恢复操作按申诉/凭据精确解除，不做批量解除。
- 两名工程师对同一故障样本提交相反证据时，分别创建独立申诉与凭据（种子场景
  `TRAI-GEAR-11` / `MODEL-CAND-GEAR-11` / `APPEAL-0001`、`APPEAL-0002` 可直接演示）。
- 啸叫主场景种子数据：样本 `TRAI-HOWL-01`（高频啸叫原文 + `轴承标注`）、
  候选模型 `MODEL-CAND-HOWL-01`（`HOWL-CAND-v0.9`）、值班模型 `MODEL-DUTY-01`。

动作既可以走统一资源动作接口（参数放在 `values`，也支持平铺在载荷上）：

```bash
# 1. 用轴承标注对啸叫候选发起试诊
curl -X POST http://127.0.0.1:8000/api/model/4/actions \
  -H 'Content-Type: application/json' \
  -d '{"action":"发起试诊","values":{"training_sample_id":4,"label":"轴承标注"}}'
# 2. 对训练样本的轴承标注发起申诉并关联候选
curl -X POST http://127.0.0.1:8000/api/training/4/appeals \
  -H 'Content-Type: application/json' \
  -d '{"candidate_model_id":4,"evidence":"频谱与拆检证据……","engineer":"周屿（算法员）"}'
# 3. 复核驳回 → 恢复资格 → 重新进入试诊
curl -X POST http://127.0.0.1:8000/api/appeal/3/review \
  -H 'Content-Type: application/json' -d '{"decision":"驳回","reviewer":"沈砚"}'
curl -X POST http://127.0.0.1:8000/api/appeal/3/restore
```

后端场景测试见 `backend/tests/test_appeal_flow.py`（`cd backend && .venv/bin/python -m pytest tests/ -v`）。
前端页面：`/training`（训练样本 + 申诉入口/记录/复核/结果定位）、`/model`（候选试诊与资格徽标）、
`/appeal`（标注申诉复核台：申诉、凭据、试诊结果三个分区）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
