# 生态巡护协同台

保护站、巡护员和管理局协同记录巡护路线、上报动植物观测、跟踪违法线索、评估栖息地变化并进行年度统计归档。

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
│   ├── app/routers/circulation.py  样本查借/移库流转接口（固定前缀，先于资源路由注册）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   ├── app/circulation.py       样本查借单、移库单与科研跟踪采纳领域逻辑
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
| 巡护路线 | `patrol_route` | 路线 | 路线名称、覆盖区域、路线长度 |
| 物种观测 | `observation` | 观测记录 | 观测物种、观测数量、发现位置 |
| 违法线索 | `illegal_clue` | 线索 | 线索编号、违法类型、发现地点 |
| 栖息地评估 | `habitat` | 评估记录 | 评估区域、植被覆盖率、水源情况 |
| 红外相机 | `camera_trap` | 相机 | 相机编号、安装位置、安装日期 |
| 样本采集 | `sample` | 样本 | 样本编号、样本类型、采集地点 |
| 突发事件 | `incident` | 事件 | 事件类型、发生地点、发生时间 |
| 社区共管 | `community` | 共管记录 | 社区名称、共管区域、共管事项 |
| 装备管理 | `equipment` | 装备 | 装备名称、型号规格、配备人员 |
| 培训管理 | `training` | 培训记录 | 培训主题、培训对象、培训日期 |
| 气象记录 | `meteorology` | 气象数据 | 记录站点、气温、降水量 |
| 防火监测 | `fire_prevention` | 监测记录 | 监测区域、监测方式、火险等级 |
| 访客管理 | `tourism` | 访客 | 访客姓名、到访日期、到访区域 |
| 科研合作 | `research` | 合作项目 | 项目名称、合作单位、研究方向 |
| 种质保存 | `seed_bank` | 保存记录 | 物种名称、采集地点、采集数量 |
| 资金使用 | `funding` | 资金单 | 资金编号、资金来源、拨付金额 |
| 年度报告 | `report` | 报告 | 报告年份、报告类型、报告内容 |
| 志愿者管理 | `volunteer` | 志愿者 | 姓名、专业背景、服务领域 |
| 疫病监测 | `disease` | 监测记录 | 监测物种、疑似症状、样本送检 |
| 植被恢复 | `restoration` | 恢复记录 | 恢复区域、恢复面积、种植物种 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个业务模块的领域逻辑位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 样本查借与移库流转

样本采集模块在原有字段外增加「归属站点（不可变）、当前保管点、实物状态、保管轨迹」，
用于回答“历史样本记录里哪些真正仍有实物、仍可借阅”。流转能力挂在独立路由
`/api/sample-circulation`（不注册为第 21 个通用模块，运营概览模块数保持 20），
前端入口为侧边栏「样本查借流转」。

关键业务规则：

- **同编号分站点定位**：同一编号（如 Q17）在不同站点是不同实物，各自独立成档；
  所有办理动作都以样本记录 `id` 定位，不能只按编号。
- **可借阅检索**：`GET /available?sample_no=&station=` 只返回实物状态为“在库”的档案，
  历史送检/已借出/已归档样本不会混入。
- **本单位授权办理**：仅本站授权保管员（甲站-保管员甲、乙站-保管员乙、丙站-保管员丙）
  能确认本站交接，越权返回 403。
- **同一实物只允许一个站点签出**：查借单（待受理→已受理→已发放→已归还）与移库单
  （待受理→已受理→已签收）可同时在办；发放要求实物在库、办理站即当前保管点，
  已借出的实物不能再完成移库签收。
- **历史不可改写**：移库签收只改“当前保管点”，“归属站点”与查借单“申请站点”作为
  快照保留；保管轨迹只追加，保管方变化后历史签办人仍归属原站点。
- **沿原申请续办**：移库完成后新保管点凭原查借单受理、发放，不另开单。
- **科研跟踪采纳**：`POST /research/{project_id}/track` 只认真实“发放签字”；
  未发放或只有移库签收时成果留作“待补”，同一查借单本期只采纳一次（幂等）。
- 测试隔离用 `app.circulation.reset_circulation()` 把样本档案与流转单据恢复到种子状态。
