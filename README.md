# 信贷审批协作台

客户经理、风控专员和审批主管协同受理贷款申请、执行风险评估、多层审批放款并跟踪贷后管理。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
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
│   ├── app/routers/audit.py     内审稽核证据包接口（固定路径，先于通用路由注册）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/audit_pack.py  证据包归档/签入/撤回/复算/贷后更正规则
│   ├── app/services/base.py     共享服务骨架
│   ├── app/store.py          内存数据仓库与示例数据
│   └── tests/test_audit_pack.py  证据包全流程测试（12 个用例）
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/AuditPackView.vue  审计证据包工作台
│   └── src/api/audit-service.ts     证据包接口封装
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
| 贷款申请 | `application` | 申请单 | 申请人、身份证号、贷款金额 |
| 风险评估 | `risk_assess` | 评估单 | 关联申请、信用评分、收入负债比 |
| 审批流程 | `approval` | 审批单 | 关联申请、审批节点、审批人员 |
| 合同签订 | `contract` | 合同 | 关联申请、合同编号、借款金额 |
| 放款管理 | `disburse` | 放款单 | 关联合同、放款金额、收款账户 |
| 还款记录 | `repayment` | 还款记录 | 关联合同、应还日期、应还金额 |
| 催收管理 | `collection` | 催收单 | 关联合同、逾期金额、逾期天数 |
| 抵押物管理 | `collateral` | 抵押物 | 关联申请、抵押物类型、评估价值 |
| 客户档案 | `customer_profile` | 客户 | 客户姓名、身份证号、联系电话 |
| 授信额度 | `credit_line` | 额度单 | 关联客户、授信金额、已用额度 |
| 贷后检查 | `review_report` | 检查单 | 关联合同、检查类型、检查结论 |
| 费用管理 | `fee_mgmt` | 费用单 | 关联合同、费用类型、费用金额 |
| 担保管理 | `guarantee` | 担保单 | 关联申请、担保人、担保方式 |
| 渠道管理 | `channel_mgmt` | 渠道单 | 渠道名称、合作类型、引流数量 |
| 产品配置 | `product` | 产品单 | 产品名称、利率区间、期限范围 |
| 提前还款 | `early_settle` | 提前还款单 | 关联合同、剩余本金、申请日期 |
| 罚息管理 | `overdue_penalty` | 罚息单 | 关联合同、逾期本金、罚息天数 |
| 黑名单管理 | `blacklist` | 黑名单 | 人员姓名、身份证号、列入原因 |
| 报表统计 | `report` | 报表 | 报表名称、统计周期、放款总额 |
| 内审稽核 | `internal_audit` | 审计单 | 审计范围、审计日期、抽样笔数 |

## 内审稽核证据包

一般台账只能导出当前清单，证据包把「报表版本快照 + 抽样依据 + 抽查轮次 + 签认回执」
一并归档，供稽核人员签查和报表复算。入口在侧边栏「审计证据包」（`/audit-pack`）。

### 数据表（内存仓库）

| 表 | 说明 |
| --- | --- |
| `audit_rounds` | 抽查轮次（轮次编号、统计期间、抽样依据、负责人/稽核员） |
| `report_versions` | 报表版本快照，**一经生成不可变**；贷后更正只追加「待确认」新版本 |
| `audit_evidence` | 审计证据，每条绑定轮次、报表版本和抽样依据，带签认回执 |
| `recalc_todo` | 复算待办，同步接收报表统计期间，内审复算结果回写到这里 |

### 业务规则

- 已签审计结论按历史原值复核；随后出现的更正只追加待确认版本，**不覆盖**原版本与原结论。
- 每条证据与对应审批版本、抽查轮次匹配，复算永远读签入时绑定的快照，不混用更正前后的值。
- 证据撤回后不能再签入本轮抽样，其历史回执与已签意见仍可按原依据复算。
- 复算请求可带统计期间；月份不合时复算失败并标记待办，回到正确周期即可恢复核对。
- 确认更正后回写报表台账当前值；若本轮存在绑定旧版本的活跃证据，会提示**需另行交付**补充证据包。

### 接口（领域判断在 `app/services/audit_pack.py`，路由只转发）

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/audit/packs/{round_id}` | 组装证据包（含可立即复算清单与阻断原因） |
| `GET /api/audit/packs/{round_id}/export` | 下载证据包 CSV（含版本快照与抽样依据） |
| `POST /api/audit/evidence/{id}/sign-in` | 签入本轮抽样，绑定当前已签认版本并生成回执/待办 |
| `POST /api/audit/evidence/{id}/withdraw` | 撤回证据（不可再签入，回执仍可复算） |
| `POST /api/audit/recalc` | 凭回执（或证据ID）复算，可带 `period` 校验统计期间 |
| `POST /api/audit/reports/{id}/corrections` | 发起贷后更正，生成待确认新版本 |
| `POST /api/audit/versions/{id}/confirm-correction` | 确认更正，回写台账并判定是否需另行交付 |
| `GET /api/audit/{rounds,evidence,versions,todos,corrections}` | 各归档对象查询 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
