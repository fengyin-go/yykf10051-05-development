# 路面检测协作台

检测员协同记录路面裂缝、坑槽和车辙检测数据，分段评定路况等级并核对养护建议。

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
| 路段划分 | `segment` | 路段 | 路段编号、起点桩号、终点桩号 |
| 裂缝记录 | `crack` | 裂缝 | 裂缝编号、裂缝类型、裂缝长度 |
| 坑槽标记 | `pothole` | 坑槽 | 坑槽编号、坑槽面积、坑槽深度 |
| 车辙测量 | `rut` | 车辙 | 车辙编号、车辙深度、车辙宽度 |
| 路况评级 | `grade` | 路况评级 | 评级编号、路段编号、评定等级 |
| 养护方案 | `repair` | 养护方案 | 方案编号、病害类型、处置措施 |
| 纹理检测 | `texture` | 纹理 | 纹理编号、构造深度、摩擦系数 |
| 弯沉检测 | `deflection` | 弯沉 | 弯沉编号、弯沉数值、加载轴重 |
| 芯样采集 | `core` | 芯样 | 芯样编号、采集位置、芯样直径 |
| 标线评估 | `marking` | 标线 | 标线编号、标线类型、逆反射值 |
| 排水设施 | `drainage` | 排水设施 | 设施编号、设施类型、堵塞程度 |
| 材料取样 | `material` | 材料取样 | 取样编号、材料类型、取样日期 |
| 接缝检查 | `joint` | 接缝 | 接缝编号、接缝类型、嵌缝料状态 |
| 日常巡查 | `patrol` | 巡查 | 巡查编号、巡查路线、巡查日期 |
| 抗滑检测 | `skid` | 抗滑检测 | 检测编号、摆式摩擦值、检测速度 |
| 平整度测量 | `roughness` | 平整度 | 测量编号、IRI值、测量长度 |
| 桥面检测 | `bridge` | 桥面 | 桥面编号、桥面铺装、伸缩缝状态 |
| 气候记录 | `climate` | 气候 | 记录日期、气温读数、降水量值 |
| 完工验收 | `accept` | 完工验收 | 验收编号、养护方案、验收日期 |
| 费用台账 | `budget` | 费用台账 | 台账编号、费用类别、发生金额 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 按班次批量坑槽派工

坑槽标记页勾选多个坑槽后点「按班次批量坑槽派工」，一次提交完成一艘班车的派工，
结果回写到养护方案派工清单。领域逻辑在 `backend/app/services/dispatch.py`。

### 接口

| 方法与路径 | 用途 |
| --- | --- |
| `POST /api/pothole/dispatch` | 按班次批量派工，返回逐坑回执、未派出原因、实领与尚余 |
| `GET /api/pothole/dispatches` | 查派工批次（可按 `batch`、`shift`、`plan`、`pothole` 过滤） |
| `GET /api/repair/{id}/receipts` | 读取养护方案的实际回执、实领用量与未派出坑槽 |
| `POST /api/repair/{id}/dispatch-receipt` | 班组按逐坑回执登记养护方案（等价于动作「登记派工回执」） |

派工请求体：

```json
{
  "values": {
    "班次": "甲班",
    "本车袋数": 6,
    "批次号": "B-ORIGINAL",
    "方案编号": "REPA-0004",
    "坑槽": [
      {"坑槽编号": "P1", "袋数": 2},
      {"坑槽编号": "P2", "袋数": 3},
      {"坑槽编号": "P3", "袋数": 4},
      {"坑槽编号": "P4", "袋数": 5}
    ]
  }
}
```

### 规则

- 先校验临时封闭：未取得封闭的坑槽不占用班组材料，也不生成领料记录；
  本批次可用 `封闭: {"P3": "已取得"}` 申报最新封闭结论。
- 同一坑槽在同一作业轮次只能有一份有效派工；相邻班组先领的坑槽不会再派给本班。
- 材料按顺序分配，袋数不足的坑槽不派、不扣料，留给调度后续再派。
- 一次派工在一个 SQLite `BEGIN IMMEDIATE` 写事务里同时读坑槽、派工台账和养护方案，
  并发提交串行化，不会对同一坑槽重复发回执。
- 批次号幂等：网络恢复后重投原批次直接返回首次结果，已领取的坑槽和材料不再二次计算。
- 派工结果回写养护方案的派工清单、实领用量、尚余用料和未派出坑槽；
  班组可在养护方案页查看回执并按实际回执登记方案。
