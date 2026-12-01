# 应急救灾协同台

指挥部、救援队和物资中心协同管理灾害事件、调度救援队伍、调配应急物资、跟踪人员搜救并记录灾后损失与恢复进展。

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
| 灾害事件 | `disaster_event` | 灾害 | 灾害名称、灾害类型、发生地点 |
| 队伍调度 | `team_deploy` | 调度单 | 队伍名称、出动人数、装备清单 |
| 物资调配 | `material_alloc` | 调配单 | 物资名称、调配数量、来源站点 |
| 搜救跟踪 | `search_rescue` | 搜救记录 | 搜救区域、搜救对象、搜救状态 |
| 物资储备 | `supply_station` | 储备站 | 站点名称、站点位置、物资品类 |
| 医疗救治 | `first_aid` | 救治记录 | 伤者姓名、伤情类别、救治措施 |
| 通信保障 | `comm_tower` | 通信站 | 站点位置、覆盖范围、设备类型 |
| 灾民安置 | `affiliate` | 安置记录 | 安置点名称、容纳人数、已安置人数 |
| 损失评估 | `damage` | 损失单 | 评估区域、评估对象、损失类型 |
| 恢复重建 | `restore` | 重建方案 | 方案编号、重建区域、重建内容 |
| 志愿者调配 | `volunteer` | 志愿者 | 姓名、特长、调配岗位 |
| 预警发布 | `warning` | 预警 | 预警编号、预警类型、发布范围 |
| 区域巡逻 | `patrol` | 巡逻记录 | 巡逻区域、巡逻人员、巡逻时间 |
| 社会捐赠 | `donation` | 捐赠记录 | 捐赠方、捐赠内容、评估价值 |
| 避难场所 | `shelter` | 场所 | 场所名称、场所类型、容纳人数 |
| 场所办理 | `shelter_handling` | 准备依据联 | 依据联编号、预警编号、接收资格 |
| 交通调度 | `transport` | 交通单 | 车辆编号、车辆类型、出发地点 |
| 善后工作 | `aftermath` | 善后记录 | 涉及家庭、善后事项、处理进展 |
| 演练管理 | `training` | 演练记录 | 演练主题、参演单位、演练日期 |
| 技术支撑 | `tech_support` | 支撑记录 | 技术类型、支撑事项、投入设备 |
| 对外联络 | `liaison` | 联络记录 | 联络对象、联络事项、联络方式 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 避难场所办理（准备依据联）

预警发布与避难场所之间以「准备依据联」衔接，规则集中在
`backend/app/services/shelter_handling.py`：

- 预警「确认接收」会持续给出「已生效」事实，「解除预警」给出「解除」事实；
  事实只追加，同一预警对同一场所的重复确认只记一次。
- 每次生效都为受影响场所生成一张准备依据联；值班员也可以按预警来历登记
  准备依据（`POST /api/shelter-handling/shelters/{id}/basis`）生成依据联。
- 影响范围不包含该场所的预警不能生成准备资格。判定优先用预警上的
  `覆盖场所`，否则用`发布范围`与场所`所在区域`的行政区划前缀匹配。
- 只要仍有一份覆盖本场所的有效预警，解除另一份不会让准备失效；全部解除后
  才允许「结束准备」。
- 「关闭撤离」要求没有有效预警覆盖、也没有仍在接收的家庭；仅凭单份解除关场
  会被拒绝，返回具体原因。
- 依据联保留登记时的预警编号与接收资格；家庭进门登记记录实际使用的依据联
  和预警编号，预警解除后回看原记录仍能读到当时的来源。
- 交班时用 `POST /api/shelter-handling/shifts/{id}/snapshot` 固化快照；办理页
  `GET /api/shelter-handling/shelters/{id}/view?shift_id=` 可切换班次核对
  场所状态、纳入的预警编号和已安排家庭，并给出与上个班是否一致的结论。

前端入口：侧栏「场所办理」或避难场所页的「打开场所办理页」。
