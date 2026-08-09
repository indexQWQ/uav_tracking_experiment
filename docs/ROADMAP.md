# ROADMAP.md

> 状态：**AUDITED**
>
> 审计日期：2026-08-09
>
> 本文档定义项目的长期开发阶段、阶段目标、验收门槛和停止规则。
>
> **当前实际阶段与完成度以 `docs/CURRENT_STATUS.md` 为准。**
> ROADMAP 负责“以后按什么顺序推进”，不负责永久保存当前状态快照。
>
> 状态标签：
>
> - `NOT STARTED`
> - `CURRENT PRIORITY`
> - `IN DEVELOPMENT`
> - `IMPLEMENTED`
> - `UNIT VERIFIED`
> - `MOCK VERIFIED`
> - `BENCH VERIFIED`
> - `FLIGHT VERIFIED`
> - `COMPLETE`
> - `BLOCKED`
> - `UNKNOWN`
>
> 不允许使用“差不多”“应该可以”“基本完成”代替明确状态。

---

# 1. 总体推进原则

项目按：

```text
小阶段
  ->
明确实现
  ->
明确测试
  ->
记录验证等级
  ->
停止
  ->
用户确认下一步
```

推进。

每个阶段都必须明确：

```text
目标
边界
输入
输出
验收标准
安全门槛
未完成项
```

Coding Agent 不得因为当前阶段完成而自动进入下一阶段。

---

# 2. 独立工作流

项目包含三个主要业务工作流：

```text
A. Flight Control
B. Person Search
C. Traffic Analysis
```

另有两个后续协调层：

```text
D. Mission
E. Full System Integration
```

这些工作流：

```text
可以根据用户任务切换优先级
```

但：

```text
一次具体任务原则上只推进一个主要模块
```

工作流优先级变化不表示其他工作流已完成或废弃。

---

# 3. 当前状态来源

当前正在做什么，不在 ROADMAP 中永久写死。

判断顺序：

1. 用户当前明确要求
2. `docs/CURRENT_STATUS.md`
3. `README.md`
4. 当前仓库实现与测试证据

如果状态信息冲突：

```text
报告冲突
不得自行宣布某阶段完成
```

本轮审计时，用户明确工作重点是：

```text
Flight Control Foundation
```

但其真实代码实现完成度仍必须通过仓库检查确认。

---

# 4. Flight Control 路线总览

Flight 工作流到“稳定、可复用、完成基础 Offboard 实飞验证”为止：

```text
F0  Hardware / MAVLink Bring-up
 |
 v
F1  FlightController Foundation
 |
 v
F2  Safe Hardware Integration
 |
 v
F3  Position / Velocity Estimation
 |
 v
F4  Basic Offboard Flight
```

**MissionManager 不再属于 Flight 工作流内部阶段。**

它在独立 Mission 工作流中推进。

---

# 5. Phase F0 — Hardware / MAVLink Bring-up

目标：

```text
证明 Jetson <-> Pixhawk 的基础通信和控制链可用
```

本轮已有实机证据支持：

```text
[VERIFIED]
Jetson <-> Pixhawk MAVLink communication
Normal ARM / DISARM
Offboard transition
Offboard + ARM
prop-off four-motor response
```

台架电机验证条件：

```text
propellers removed
flight battery connected
```

电池部分必须精确描述：

```text
[VERIFIED]
Power Module 主路径下电压测量已校准到接近外部测量

[UNKNOWN]
电流测量最终精度

[OBSERVED]
USB 接入条件下曾出现系统特定的 battery telemetry 异常状态
```

F0 不因为电池 current accuracy 未最终标定而退回“通信未完成”，但也不得把整个 Battery Telemetry 写成无条件 PASS。

### F0 停止规则

如果没有新的明确故障：

```text
禁止继续制造 heartbeat_v2 / arm_final / offboard_new 等重复脚本
```

临时 bring-up 脚本不得演化成第二套正式 FlightController。

---

# 6. Phase F1 — FlightController Foundation

目标：

```text
建立正式、可测试、与视觉隔离的 FlightController 软件层
```

F1 默认优先：

```text
Code
Unit
Mock/Fake
```

**F1 本身不要求真实 Pixhawk 集成通过。**
真实硬件正式接入属于 F2。

---

## F1.1 开工检查

Coding Agent 必须：

```text
1. 阅读 AGENTS.md
2. 阅读 README.md
3. 阅读 docs/ARCHITECTURE.md
4. 阅读 docs/FLIGHT_CONTROL_API.md
5. 阅读 docs/CURRENT_STATUS.md
6. 阅读 docs/ENVIRONMENT.md
7. 阅读 docs/SAFETY.md
8. 搜索现有 flight 代码、tests、scripts、configs
```

不得未检查真实仓库就直接创建全新 flight 子系统。

---

## F1.2 类型与状态模型

建立必要类型，例如：

```text
FlightState
VelocityCommand
ConnectionState
```

验收：

```text
[ ] 不把 pymavlink message 暴露到 Mission/业务层
[ ] 不包含 YOLO / ReID / Traffic 字段
[ ] invalid / stale state 可以明确表达
[ ] 有 unit test
```

---

## F1.3 MAVLink Backend

目标：

```text
把 pymavlink 细节隔离到 flight 内部 backend/transport
```

覆盖：

```text
connection
heartbeat
message receive
command send
mode request
setpoint send
ACK decode
```

验收：

```text
[ ] pymavlink 仅为 flight 专用依赖
[ ] Person / Traffic 测试不要求安装 pymavlink
[ ] connection 参数来自配置
[ ] target SYS/COMP 可过滤
[ ] ACK 被转换成明确内部结果
[ ] backend 不包含视觉或 Mission policy
[ ] 可以用 fake/mock backend 替换
```

---

## F1.4 Connection Lifecycle

公开方法名称以 `FLIGHT_CONTROL_API.md` 为准。

需要覆盖的语义：

```text
connect
connection health
close/disconnect-style resource release
```

验收：

```text
[ ] connect 不 ARM
[ ] connect 不自动进入 Offboard
[ ] heartbeat timeout 有明确异常
[ ] connection health 不只检查 Python object 是否存在
[ ] 后台线程/任务可以干净收尾
[ ] ARMED / Offboard / airborne 状态下普通关闭会被拒绝
[ ] 不隐式 LAND / DISARM / Kill
```

---

## F1.5 FlightState

至少考虑：

```text
armed
mode
connected
attitude
battery
GPS basic state
position_valid
velocity_valid
timestamp / freshness
```

验收：

```text
[ ] 业务层不直接 recv_match()
[ ] state 有 freshness
[ ] unavailable 使用 None / invalid 状态
[ ] 不把“收到 GPS message”等同于定位有效
```

---

## F1.6 ARM / DISARM

实现正常：

```text
arm()
disarm()
```

验收：

```text
[x] 正常 PX4 arm/disarm
[x] 不使用 Force Arm
[x] ACK 后继续确认真实 armed state
[x] rejected / timeout 可诊断
[x] 不通过关闭安全检查修复拒绝
```

---

## F1.7 Offboard Lifecycle

实现：

```text
start_offboard()
stop_offboard()
```

官方 PX4 v1.17 行为：

```text
continuous proof-of-life > 2 Hz
进入 Offboard 前持续流 > 1 s
```

项目具体频率由配置/API 决定。

验收：

```text
[x] pre-stream
[x] sender 独立于视觉 FPS
[x] Offboard 状态使用真实状态确认
[x] mode_string_v10() 不能作为唯一依据
[x] stop_offboard != stop
[x] stop_offboard != disarm
[x] 切换 fallback 成功前 sender 不提前退出
[x] fallback 未配置时不自行猜模式
```

PX4 官方依据：`docs.px4.io/v1.17/en/flight_modes/offboard`。

---

## F1.8 Background Sender

建立独立 sender。

项目候选：

```text
[PROPOSED]
20 Hz
```

不是 PX4 强制频率。

验收：

```text
[x] 配置化
[x] 与 Mission / YOLO loop 解耦
[x] 并发访问有明确同步策略
[x] 可启动/停止
[x] 发送异常可上报
[x] 不高频 print 刷屏
```

---

## F1.9 Command Watchdog

项目候选：

```text
[PROPOSED]
command timeout = 0.5 s
```

链路正常时：

```text
stale command
    ->
desired velocity / yaw_rate = 0
    ->
sender continues
```

验收：

```text
[x] 旧运动指令不会永久保持
[x] timeout 后归零
[x] 不自动 DISARM
[x] unit/mock test
```

如果链路本身已经失效：

```text
不得声称 zero command 已送达
```

必须产生明确连接/控制故障，由 PX4 已配置 failsafe 决定真实飞行器行为。

---

## F1.10 Velocity API

实现语义以 `FLIGHT_CONTROL_API.md` 为准：

```python
set_velocity(
    forward,
    right,
    up,
    yaw_rate,
)
```

已确定业务语义：

```text
forward > 0 : 前
right   > 0 : 右
up      > 0 : 上
yaw_rate     : rad/s，正值向右偏航
```

验收：

```text
[x] 上层不处理 NED / MAV_FRAME / type_mask
[x] BODY/NED 转换仅在 flight 内
[x] NaN / inf / None / 错误类型被拒绝
[x] 超过应用层 limit 的命令被明确拒绝
[x] 不 silent clamp
[x] set_velocity 只更新 desired command
[x] sender 负责持续发送
```

---

## F1.11 stop()

验收：

```text
[x] velocity / yaw_rate 目标归零
[x] 仍保持 Offboard sender
[x] 不 DISARM
[x] 不 LAND
[x] 不关闭连接
[x] link 已失效时不虚假报告 stop 成功
```

---

## F1.12 takeoff() / land()

F1 只建立：

```text
API
input validation
PX4 command/mode abstraction
state/error handling
```

当前不要求：

```text
真实自动起飞
真实自动降落
```

验收：

```text
[x] takeoff(height) 语义与正式 API 一致
[x] height 为相对起飞点语义
[x] land 使用 PX4 正常受控降落
[x] land != thrust 0
[x] 不把未实飞行为写成 FLIGHT VERIFIED
```

---

# 7. F1 测试要求

优先：

```text
Unit
Fake/Mock Backend
```

至少覆盖：

```text
connection timeout
connection state
heartbeat filtering
ARM accepted / rejected
ACK != final state
Offboard pre-stream
sender lifecycle
watchdog
link failure
velocity mapping
limit rejection
stop()
stop_offboard ordering
close while safe
close while ARMED/Offboard
takeoff/land API validation
```

---

# 8. F1 完成标准

只有真实仓库中全部满足，才可声明：

```text
FlightController Foundation COMPLETE
```

最低要求：

```text
[x] 正式 FlightController
[x] 正式 pymavlink backend
[x] backend interface / fake ability
[x] FlightState
[x] VelocityCommand
[x] connection lifecycle
[x] arm / disarm
[x] start_offboard / stop_offboard
[x] set_velocity
[x] stop
[x] takeoff / land abstraction
[x] background sender
[x] watchdog
[x] input/limit validation
[x] clear exceptions
[x] unit/mock tests
[x] Person / Traffic 不被 pymavlink 强制依赖污染
[x] 无 MAVSDK
[x] 无视觉依赖
[x] 无直接 Motor PWM
[x] 文档与代码一致
```

F1 完成后：

```text
STOP
```

等待用户决定是否进入 F2。

---

# 9. Phase F2 — Safe Hardware Integration

目标：

```text
让正式 FlightController
而不是临时 demo
安全连接真实 Jetson + Pixhawk
```

所有电机相关测试：

```text
四桨全部拆除
```

F2 需要验证：

```text
connect
FlightState
normal ARM / DISARM
Offboard enter / exit
sender continuity
watchdog under healthy link
link error reporting
safe close rejection
router configuration-file startup
router-owned UART with FlightController local TCP
wireless QGC + FlightController simultaneous access
systemd startup only after manual configuration validation
```

当前已只读实机验证无线 QGC、本地 `tcp:127.0.0.1:5760` heartbeat、双客户端同时访问、
正式配置文件启动，以及 systemd enable 与 Jetson 重启后的自动恢复。`127.0.0.1:14551`
仍不得作为已验证 FlightController 路径。

---

## F2.1 安全参数准备

进入带桨阶段之前，在 F2 完成拆桨配置/验证：

```text
[DESIGN TARGET]
COM_RC_OVERRIDE = 3
COM_DISARM_MAN  = 0
```

必须：

```text
读取原值
修改
重新读取确认
拆桨验证对应 RC 行为
更新 PX4_CONFIG.md / CURRENT_STATUS.md
```

同时必须：

```text
选择实体 RC Kill Switch 物理通道
配置 RC_MAP_KILL_SW
拆桨验证
```

通道不得由 Coding Agent 猜测。

---

## F2 完成标准

```text
[x] 正式 FlightController 连接真实 Pixhawk
[x] telemetry/state 正常
[x] ARM/DISARM 正常
[x] Offboard enter/exit 正常
[x] sender continuity
[x] watchdog 健康链路行为
[x] sender/link failure 能明确报错
[x] ARMED/Offboard 状态普通 close 被拒绝
[x] wireless QGC through manually started mavlink-router
[x] local router TCP heartbeat path
[x] QGC + local Python simultaneous access
[x] /etc/mavlink-router/main.conf file-based foreground startup verified
[x] mavlink-router systemd enable / boot startup verified
[x] single-source router/Flight deployment config implemented and unit verified
[x] root interactive DISARMED-gated reload helper implemented and unit verified
[x] automatic apply + root reload script first Jetson execution verified
[x] 2026-08-09 RC/battery handoff conflict 已通过只读回读解决
[x] COM_RC_OVERRIDE=3 当前值已确认；已解锁/空中 takeover 行为未确认
[x] COM_DISARM_MAN=0 当前值与官方语义已确认；空中行为未实飞
[x] RC_MAP_KILL_SW=6 当前映射已确认；拆桨行为沿用 2026-08-08 验证记录
[ ] RC mode takeover path 在确认后的安全参数基线上验收
```

允许做有限、低风险的 prop-off motor response，但无需重复大量 thrust 实验。

`COM_DISARM_MAN=0` 约束的是 MC 手动推力模式中的空中手动 Disarm。地面拆桨状态不能验证该空中保护，因此 F2 只验收参数应用、回读和官方语义核对；行为验证留给经过批准的带桨飞行测试方案，不得伪造 airborne 状态。

CH5 模式开关已在拆桨、未解锁、零速度 Offboard 中验证可以退出 Offboard：低位约 999 为 STABILIZED，高位约 1999 为 RTL。该 F2 台架验收不等于已验证空中 RTL 导航或带桨接管。

真实 `mavserial` 会吞掉串口 write exception、仅设置 `portdead=True`。PymavlinkBackend 已将该状态转换为 BackendConnectionError；拆桨、未解锁、零速度 Offboard 的 UART 句柄关闭注入已验证 sender、公开控制接口和 connection state 均明确报错。该项只验收软件故障上报，不等于 Offboard-loss 空中 fallback 已验证。

健康 UART 链路的 command watchdog 已在拆桨、`armed=False` 条件下验证：0.05 m/s 前向期望在配置的 0.5 s timeout 后，于更新后 0.523 s 自动归零；sender 在归零前后均持续发送，heartbeat/control state 保持健康，最终正常返回 STABILIZED。该测试验证应用层超时归零，不等于真实飞行停止距离或制动效果验证。

---

# 10. Phase F3 — Position / Velocity Estimation

这是进入水平自主飞行前的必要阶段。

当前：

```text
[VERIFIED CURRENT]
GPS fix = 0
No Optical Flow
No VIO
No External Vision Position
```

可能路线：

```text
[PROPOSED]
A. Outdoor GPS
B. Optical Flow + suitable range source
C. Jetson VIO
D. External Vision
```

最终方案：

```text
[UNKNOWN]
```

不得因为 roadmap 列出某路线，就默认硬件已存在。

2026-08-08 已完成路线无关的软件与只读实机基础：FlightState 增加独立 `vertical_position_valid`，PymavlinkBackend 将 `LOCAL_POSITION_NED.z` 从 NED 向下为正转换为向上为正的 `relative_altitude_m`，takeoff 安全门同时要求高度数值与有效垂直位置估计。室内静置 5 s 只读采样中，水平 position/velocity validity 始终为 false，垂直位置有效，高度跨度约 0.0367 m。该高度相对本地估计器原点，不是 AGL；F3 完成项仍未因此勾选。

随后补充 north/east 本地位置、NED 三轴速度以及独立水平/垂直速度 validity。室内静置 10 s、92 样本中，水平位置/速度 validity 为 0/92；原始北/东位置和速度仍有数值，但仅作未验证诊断。相对本地原点高度跨度约 0.121 m，尚不足以验收 estimator stable 或 stationary behavior。

用户当前无法提供室外 GPS，且现有文档确认没有 Optical Flow、VIO 或 External Vision，因此 F3 实机验收暂停，不进入 F4。软件侧已增加 ARMED 非零平移命令的按轴 estimator validity 门禁：水平运动要求有效水平速度，垂直运动要求有效垂直速度；零命令、stop、DISARMED 拆桨台架和纯 yaw-rate 不被错误阻断。该门禁不能替代 PX4 estimator/preflight checks。

同时修复跨连接 stale state：PymavlinkBackend 在新连接开始和正常关闭时重建 FlightState，旧的 GPS、position/velocity validity、本地位置/速度、高度、ARM/Offboard 与电池缓存不会进入下一连接。该项只完成软件安全基础，不改变 F3 实机验收状态。

Estimator freshness 已与一般 telemetry freshness 分离：只有新的 `ESTIMATOR_STATUS` 会更新 `estimator_timestamp`。2026-08-08 只读实机采样 29 个状态，周期中位数约 0.9998 s、最大约 1.0024 s；正式配置据此冻结 `estimator.max_status_age_s=2.5`。ARMED 平移仍同时要求对应轴 validity，不能用 freshness 代替有效估计。

正常主动 `stop_offboard()` 已选择 `POSCTL`，并增加三维 position/velocity validity 与 Estimator freshness 应用层安全门；条件不足时不会发送模式请求，sender 继续运行。首轮应用层限值选择 forward/right 0.5 m/s、up/down 0.3 m/s、yaw rate 0.5 rad/s。这些均为软件策略，不表示 POSCTL、Offboard-loss 或带桨运动已经实机验证。

在室外 GPS 可用前，所有依赖有效水平估计的项目合并保留为同一后续批次：F2 armed RC takeover、F3 validity/stability/静置行为、HOME/Return 前提、目标控制模式接受情况，以及 F4 中依赖导航的 RC-loss/Offboard-loss 与基础水平飞行。不得把这些项目拆开伪验收。

---

## F3 完成标准

必须真实验证：

```text
[ ] intended mode 所需 estimator 有效
[ ] position / velocity validity 明确
[ ] estimator stable
[ ] stationary/low-motion behavior 可接受
[ ] PX4 接受目标控制模式
[ ] HOME / Return 前提（如要使用 Return）有效
```

未满足：

```text
禁止水平 Offboard 带桨实飞
```

---

# 11. Phase F4 — Basic Offboard Flight

只有 F2 和 F3 安全门槛满足后进入。

首次带桨顺序：

```text
1. motor/prop/frame installation inspection
2. manual/basic stabilization validation
3. low-risk takeoff
4. basic hover
5. basic landing
6. RC takeover validation
7. very-low-speed Offboard
8. stop()
9. orderly Offboard exit
10. staged failsafe validation
```

不得第一场带桨测试直接执行：

```text
Person Following
Obstacle Avoidance
Autonomous Mission
```

---

## F4.1 实飞准入

必须满足 `SAFETY.md` checklist，至少包括：

```text
[ ] valid estimator
[ ] COM_RC_OVERRIDE=3 verified
[ ] COM_DISARM_MAN=0 verified
[x] physical RC Kill Switch verified
[ ] manual RC takeover path verified
[x] Offboard-loss fallback policy reviewed（1.0 s -> Position；行为未实飞）
[x] RC-loss policy reviewed（Return；行为未实飞）
[ ] battery failsafe strategy reviewed
[x] motor order/direction verified (user confirmed)
[x] propeller direction verified (user confirmed)
[x] frame orientation verified (user confirmed)
[ ] battery healthy
[ ] suitable flight area
```

---

## F4.2 Failsafe 验证必须分场景

不能用一个“掉线测试”代替全部：

```text
command watchdog
Offboard setpoint/link loss
RC loss
GCS data-link loss
battery failsafe
```

每项都必须：

```text
先确认预期动作
先确认环境允许
提供人工终止方案
再执行分阶段验证
```

不得为了验证 failsafe 而直接制造高风险失控。

---

## F4 完成标准

真实验证：

```text
[ ] basic takeoff
[ ] basic landing
[ ] hover/stability
[ ] very-low-speed forward/back
[ ] very-low-speed left/right
[ ] very-low-speed vertical
[ ] yaw_rate
[ ] stop
[ ] normal Offboard exit
[ ] RC takeover
[ ] selected Offboard-loss behavior
```

只有此阶段后，相关能力才能标：

```text
FLIGHT VERIFIED
```

---

# 12. Person Search 路线

```text
P1 Tracking Benchmark
 |
 v
P2 Tracker Selection
 |
 v
P3 Independent ReID
 |
 v
P4 Target Gallery
 |
 v
P5 TargetManager / Global Identity
 |
 v
P6 Target Search
 |
 v
P7 Jetson Deployment
```

这些阶段与 Flight 可以按用户任务切换优先级，不要求先全部 Person 后才能写 Flight。

---

# 13. P1 — Tracking Benchmark

目标：

```text
Person Video
 -> Person Detector
 -> Multiple MOT Trackers
 -> Reproducible Comparison
```

真实仓库中具体已有：

```text
tracker list
configs
scripts
weights
outputs
```

必须在执行 Person 任务时重新检查。

ROADMAP 不凭旧文档把具体文件永久标成“已存在”。

---

## P1 指标

有合法 Ground Truth 时才能报告：

```text
IDSW
IDF1
HOTA
MOTA
```

可以始终报告实际测量的：

```text
FPS
processing time
resource usage
```

无 Ground Truth 时不得伪造正式 MOT 指标。

---

# 14. P2 — Tracker Selection

只有完成可复现实验后选择最终 Tracker。

综合：

```text
tracking accuracy
ID stability
FPS
Jetson feasibility
GPU memory
complexity
maintenance cost
```

不因算法更新或更复杂就默认更优。

---

# 15. P3 — Independent Person ReID

必须与 Tracker ReID 分离。

验收：

```text
[ ] independent ReID interface
[ ] gallery comparison
[ ] threshold strategy
[ ] target / unknown
[ ] evaluation set
```

---

# 16. P4 — Target Gallery

解决：

```text
multiple reference images
feature quality
update strategy
bad sample handling
persistence format
```

没有需求时不提前引入数据库。

---

# 17. P5 — TargetManager / Global Identity

输入：

```text
PersonTrack + Independent ReID + Gallery
```

输出：

```text
TargetObservation
```

这是 `person_search -> mission` 的标准业务边界。

---

# 18. P6 — Target Search

需要验证：

```text
target acquisition
target retention
reacquisition
false-target rate
latency
```

不得只凭 YOLO mAP 宣称“找人准确”。

---

# 19. P7 — Jetson Deployment

实际测量：

```text
FPS
latency
GPU memory
CPU usage
thermal
model initialization time
long-running stability
```

不能把 PC 结果直接等同于 Jetson 性能。

---

# 20. Traffic 路线

```text
T1 Vehicle Detection Baseline
 |
 v
T2 Vehicle Tracking
 |
 v
T3 ROI / Counting Line
 |
 v
T4 Crossing Event
 |
 v
T5 Statistics
 |
 v
T6 Jetson Performance
```

---

# 21. T1 — Vehicle Detection

Vehicle Detector 与 Person Detector：

```text
可以使用相同算法框架
```

但：

```text
[DESIGN]
配置独立
权重路径独立
模型实例独立
生命周期独立
评估独立
```

**不再把“暂时共用人物权重”作为 ROADMAP 默认路线。**

如果未来实验确实要共用权重，必须由用户重新明确决定。

---

# 22. T2 — Vehicle Tracking

可以从简单实时 baseline 开始：

```text
[PROPOSED]
YOLO + ByteTrack
```

只有数据证明：

```text
ID instability
counting errors
```

确实影响业务后，再增加 Tracker 复杂度。

---

# 23. T3 / T4 / T5 — Counting Pipeline

T3：

```text
ROI
Counting Line
Direction definition
```

全部配置化。

T4 产生标准：

```text
CrossingEvent
```

T5 输出：

```text
total count
direction count
class count
time-window statistics
```

优先：

```text
CSV
JSON
```

无明确需求不引入数据库。

---

# 24. T6 — Traffic Jetson Performance

必须单独评价：

```text
Detection FPS
Tracking FPS
Counting Accuracy
Direction Accuracy
GPU Memory
CPU Usage
Temperature
Latency
```

Person FPS 不能代表 Traffic FPS。

---

# 25. Mission 路线

Mission 是独立工作流，不属于 flight 子目录。

进入 Mission 正式开发至少需要：

```text
稳定 FlightController interface
+
至少一个稳定 Observation source
```

可按需求拆分：

```text
M1 Mission core/types
M2 Target-follow policy
M3 Lost-target policy
M4 Safety constraints
M5 Obstacle integration
M6 Mission + Flight integration
```

具体优先级由用户任务决定。

---

# 26. M1 — Mission Core

可以定义：

```text
MissionState
VelocityCommand / high-level intents
policy state
```

`ObstacleObservation` 当前仍属于未来设计：

```text
[PROPOSED]
```

Mission 不接触：

```text
MAVLink
pymavlink
raw Tracker internals
raw ReID embedding
```

---

# 27. M2 / M3 — Person Follow Policy

输入：

```text
TargetObservation
FlightState
```

输出：

```text
VelocityCommand / high-level action
```

第一版：

```text
简单
可解释
限幅明确
可停止
```

目标丢失或观测不可靠：

```text
停止新的主动追踪运动
```

不得无限沿用最后速度。

---

# 28. M4 / M5 — Safety / Obstacle

Obstacle pipeline 当前：

```text
[PROPOSED]
```

最终传感器与算法：

```text
[UNKNOWN]
```

若未来启用：

```text
Obstacle perception
 -> ObstacleObservation
 -> Mission
```

安全优先级：

```text
Obstacle safety > target chasing
```

Obstacle 模块不直接调用 MAVLink。

---

# 29. M6 — Mission + Flight Integration

只有：

```text
Mission policy 可独立测试
FlightController interface 稳定
```

后才接起来。

验收：

```text
[ ] Mission 只调用公开 FlightController API
[ ] Flight 不依赖 Mission
[ ] Mission 不读取 pymavlink
[ ] bad Observation 有 safe policy
[ ] FlightControlError 能反馈到 Mission
```

---

# 30. Full System Integration

只有各核心模块分别达到相应验证等级后进入。

目标关系：

```text
Camera
  |
  +--> Person Search ----+
  |                      |
  +--> Traffic Analysis  |   (独立统计任务)
                         |
                  standardized observations
                         |
                         v
                      Mission
                         |
                         v
                  FlightController
                         |
                         v
                        PX4
```

Obstacle perception 若未来启用：

```text
Obstacle Perception -> ObstacleObservation -> Mission
```

Traffic 是否被 Mission 调度：

```text
当前不预设
```

需要时重新设计公开生命周期接口。

---

# 31. Full-System Jetson Profiling

集成后必须实际测量：

```text
Person FPS
Traffic FPS
Total System FPS
GPU Memory
CPU Usage
Temperature
End-to-end latency
```

不能假设：

```text
两个模型分别实时
=
同时运行仍实时
```

---

# 32. 模型优化阶段

只有真实 Jetson profiling 后再决定：

```text
TensorRT
FP16
INT8
smaller model
lower resolution
frame skipping
pipeline scheduling
```

不要提前优化不存在的瓶颈。

---

# 33. GUI / Frontend

GUI 当前不是核心依赖。

未来需要时再评估：

```text
Qt
Web UI
Telemetry panel
Mission UI
```

GUI 不成为：

```text
global state owner
MAVLink direct sender
Detector internal owner
```

---

# 34. 文档更新规则

阶段完成后至少更新：

```text
docs/CURRENT_STATUS.md
```

涉及硬件：

```text
docs/HARDWARE.md
```

涉及 PX4 / safety parameter：

```text
docs/PX4_CONFIG.md
docs/SAFETY.md
```

涉及环境/依赖：

```text
docs/ENVIRONMENT.md
```

涉及 API：

```text
docs/FLIGHT_CONTROL_API.md
```

涉及长期架构：

```text
docs/ARCHITECTURE.md
AGENTS.md（仅当 Agent 规则确实改变）
```

禁止代码已经变化但文档继续声称旧事实。

---

# 35. Coding Agent 每次任务循环

```text
READ USER TASK
   |
READ AGENTS + README + RELEVANT DOCS
   |
SEARCH EXISTING CODE
   |
DECLARE MODULE
   |
PLAN MINIMAL CHANGE
   |
IMPLEMENT
   |
TEST
   |
REPORT
   |
STOP
```

模块：

```text
common / person_search / traffic / mission / flight
```

---

# 36. 禁止一口气跨工作流

例如用户说：

```text
实现 FlightController
```

不得顺手：

```text
Person Following
Traffic Counter
Obstacle Avoidance
GUI
ROS
Database
Web Server
```

用户说：

```text
实现 Traffic Counter
```

也不得顺手重构 FlightController。

---

# 37. 状态使用规则

不同状态含义必须清楚：

```text
IMPLEMENTED
    代码存在

UNIT VERIFIED
    unit tests 支持

MOCK VERIFIED
    fake/mock 行为支持

BENCH VERIFIED
    拆桨真实硬件验证

FLIGHT VERIFIED
    带桨真实飞行验证

COMPLETE
    当前阶段定义的全部验收项通过
```

状态不能跨级推断。

例如：

```text
BENCH VERIFIED != FLIGHT VERIFIED
```

---

# 38. 当前工程优先任务

当前真实优先级以 `CURRENT_STATUS.md` 和用户指令为准。

本轮文档审计结束后，如果用户仍明确继续 Flight Foundation，则 Coding Agent 的第一步应是：

```text
检查真实仓库
```

不是立即写代码。

建议第一项工程任务：

```text
阅读 AGENTS.md、README.md 和全部 flight 相关 docs。

检查：
src/uav_tracking/flight/
tests/
scripts/
configs/
packaging/dependencies

不要修改代码。

先报告：
1. 当前真实实现；
2. 与 FLIGHT_CONTROL_API / ARCHITECTURE 的差异；
3. 可复用代码；
4. 最小新增/修改文件集合；
5. F1 实现顺序；
6. 风险和文档冲突。

报告后停止。
```

---

# 39. F1 推荐任务拆分

```text
F1-1
Inspect repository only

F1-2
Flight types + config schema

F1-3
Backend interface + fake/mock backend

F1-4
pymavlink backend

F1-5
Connection + FlightState

F1-6
ARM / DISARM

F1-7
Offboard sender + watchdog

F1-8
Velocity API + stop + stop_offboard

F1-9
takeoff / land abstraction

F1-10
Unit + mock regression
```

**真实 Jetson + Pixhawk integration 不属于 F1-10。**

它属于：

```text
F2
```

这样 F1 可以在不接真实飞控的情况下完成软件 Foundation。

---

# 40. 长期里程碑

以下是能力里程碑，不是强制的全局串行顺序：

```text
Reliable FlightController
Reliable Person Search
Reliable Traffic Analysis
Reliable Position / Velocity Estimation
MissionManager + Person Following
Obstacle Avoidance
Jetson Full-System Optimization
Safe Autonomous Flight Validation
```

其中存在明确依赖：

```text
Basic horizontal Offboard Flight
    requires valid estimator + F2 safety gates

Person Following flight
    requires Person Search + Mission + FlightController + safe basic flight

Obstacle Avoidance flight
    requires obstacle perception + Mission + safe basic flight
```

Person、Traffic 和 Flight 的非实飞开发仍可按用户需求独立推进。

---

# 41. 最终原则

项目不追求：

```text
最快写出最多代码
```

而追求：

```text
每一层职责明确
每一层可独立测试
每个状态有证据
每个工作流边界清晰
实机风险逐级增加
PX4 safety 始终保留
```

开发节奏：

```text
Build one layer.
Verify one layer.
Record one layer.
Then move forward.
```

---

# 审计结论

本轮 ROADMAP 审计完成以下关键修正：

```text
1. ROADMAP 不再作为 CURRENT_STATUS 的副本；
   当前状态由 CURRENT_STATUS.md 维护。

2. Flight 路线改为 F0-F4。
   MissionManager 从 Flight 内部 F5/F6 移出，
   与已审计 ARCHITECTURE.md 一致。

3. F1 明确为纯软件 Foundation：
   Unit + Mock 为核心，
   不要求真实 Pixhawk 集成。

4. 原来的 F1-10 Jetson + Pixhawk integration
   移入 F2，避免阶段边界自相矛盾。

5. close/disconnect 安全语义与 FLIGHT_CONTROL_API.md 对齐：
   ARMED/Offboard/airborne 时普通关闭应拒绝。

6. Offboard sender 20Hz、watchdog 0.5s
   标记为 PROPOSED，不冒充 PX4 强制要求。

7. velocity limit 行为改为 reject + explicit error，
   不再使用模糊“限幅”。

8. F2 增加已决定的安全目标：
   COM_RC_OVERRIDE=3
   COM_DISARM_MAN=0
   RC Kill Switch prop-off validation。

9. F4 增加 SAFETY.md 的完整带桨准入门槛，
   并区分 watchdog / Offboard loss / RC loss /
   GCS data-link / battery failsafe。

10. Traffic Detector 不再默认允许共用 Person 权重，
    与 ARCHITECTURE.md 一致。

11. Mission 改成独立工作流，
    ObstacleObservation 保持 PROPOSED。

12. 当前 Person Phase 真实文件/测试状态
    不在 ROADMAP 中未经仓库检查就宣称。

13. 长期里程碑明确为 capability milestones，
    不是强制全局串行开发顺序。
