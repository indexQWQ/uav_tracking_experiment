# PROJECT_OVERVIEW.md

> 状态：**AUDITED**
>
> 审计日期：2026-08-09
>
> 本文档只说明：
>
> ```text
> 项目最终要做什么
> 有哪些长期业务能力
> 各系统之间是什么关系
> 哪些边界必须保持
> 当前已经验证到什么层级的大致背景
> ```
>
> 当前阶段、完成度和最新实机状态以：
>
> ```text
> docs/CURRENT_STATUS.md
> ```
>
> 为准。
>
> 开发顺序以：
>
> ```text
> docs/ROADMAP.md
> ```
>
> 为准。
>
> 本文件不作为参数、接线、环境版本或当前阶段状态的唯一事实来源。

---

# 1. 项目总体目标

本项目目标是构建一套基于：

```text
Jetson Nano
+
Pixhawk 6C Mini
+
PX4
```

的智能无人机系统。

Jetson 作为：

```text
high-level companion computer
```

负责：

```text
视觉感知
人物身份分析
交通分析
任务决策
高层飞行指令生成
```

Pixhawk / PX4 负责：

```text
传感器融合
姿态稳定
速度 / 位置控制
控制分配
Failsafe
Actuator output
```

Jetson 不替代 PX4。

---

# 2. 长期核心能力

项目长期包含三个主要业务能力：

```text
1. Person Search
2. Traffic Analysis
3. Flight Control
```

并通过独立的：

```text
4. Mission
```

把感知结果与飞行执行连接起来。

未来还可能加入：

```text
5. Obstacle Perception / Avoidance
6. Full Autonomous Mission Integration
```

其中避障硬件、距离来源和最终算法当前仍属于未来设计，不得从本文件推断已经存在。

---

# 3. 核心设计原则

长期架构必须保持：

```text
PERSON SEARCH
    !=
TRAFFIC ANALYSIS
    !=
MISSION DECISION
    !=
FLIGHT EXECUTION
```

四层职责：

```text
Person / Traffic
    负责感知与业务结果

Mission
    决定“现在应该做什么”

FlightController
    把高层飞行意图安全表达给 PX4

PX4
    真正稳定并控制飞机
```

禁止：

```text
YOLO -> MAVLink
TrafficCounter -> FlightController
Vision -> Motor PWM
Mission -> Motor PWM
```

---

# 4. 系统一：Person Search

Person Search 的最终目标：

```text
在人群中持续找到指定目标人物
```

长期链路：

```text
Camera / Video
      |
      v
Person Detector
      |
      v
Person Tracker
      |
      v
Independent Person ReID
      |
      v
TargetManager
      |
      v
TargetObservation
```

Person Search 需要分别解决：

```text
人物检测
人物跟踪
遮挡
ID Switch
目标丢失
重新关联
人物身份重识别
目标确认
```

这些不是同一个问题。

---

# 5. Person Detection

Person Detector 负责：

```text
Frame -> PersonDetection[]
```

典型输出：

```text
bbox
confidence
class
```

它不负责：

```text
最终人物身份判断
Mission decision
Flight control
Traffic statistics
```

项目可以使用 YOLO 类检测框架，但具体模型、权重、输入尺寸和运行性能必须以真实仓库和实验结果为准。

---

# 6. Person Tracking

Person Tracker 负责：

```text
PersonDetection[]
    |
    v
PersonTrack[]
```

Track ID 只是：

```text
temporary tracking identity
```

不是：

```text
global person identity
```

项目可比较多种 Tracker，例如：

```text
ByteTrack
BoT-SORT
Deep OC-SORT
TrackTrack
及其适用的 ReID 配置
```

这些属于候选/实验路线。

具体哪些 Tracker、配置、脚本和结果已经存在：

```text
必须检查真实仓库
```

不得仅凭 PROJECT_OVERVIEW 宣称已经实现。

---

# 7. Tracker ReID 与 Independent Person ReID

必须区分：

```text
Tracker ReID
```

和：

```text
Independent Person ReID
```

Tracker ReID：

```text
辅助 data association
减少 ID Switch
```

Independent Person ReID：

```text
判断当前人物是否为目标人物
```

二者不能互相替代。

---

# 8. TargetManager

TargetManager 综合：

```text
PersonTrack
+
Independent ReID evidence
+
Target Gallery
```

产生：

```text
TargetObservation
```

候选字段：

```text
target_visible
target_x
target_y
bbox
confidence
timestamp
global_person_id
```

具体正式字段以代码接口和 `ARCHITECTURE.md` 为准。

`TargetObservation` 是：

```text
person_search -> mission
```

的标准业务边界。

---

# 9. 系统二：Traffic Analysis

Traffic Analysis 与 Person Search 是独立业务。

目标：

```text
检测道路车辆
持续跟踪车辆
统计车辆通过数量
识别方向
输出交通统计结果
```

长期链路：

```text
Camera / Video
      |
      v
Vehicle Detector
      |
      v
Vehicle Tracker
      |
      v
ROI / Counting Line
      |
      v
CrossingEvent
      |
      v
TrafficStatistics
```

---

# 10. Person Model 与 Traffic Model

Person 与 Traffic：

```text
可以使用相同算法框架
例如都基于 YOLO
```

但长期设计已经确定：

```text
Person model
!=
Traffic model
```

必须保持：

```text
配置独立
权重路径独立
模型实例独立
生命周期独立
评估独立
业务语义独立
```

不默认使用同一权重文件。

未来若实验提出共享权重，必须作为新的设计决定重新评估。

---

# 11. Traffic 业务边界

Traffic 主要关注：

```text
Vehicle Detection
Vehicle Tracking
ROI
Counting Line
Crossing Event
Direction
Vehicle Class
Traffic Statistics
```

它不负责：

```text
Person ReID
Target Person Search
Mission decision
Flight control
MAVLink
```

Traffic 当前保持独立，不直接依赖 Mission 或 Flight。

未来如果出现：

```text
无人机飞到区域 A -> 统计 -> 飞到区域 B -> 统计
```

需要先重新定义：

```text
Mission 与 Traffic 的公开接口
生命周期
依赖方向
```

不得直接：

```text
TrafficCounter -> FlightController
```

---

# 12. 系统三：Mission

Mission 是独立任务决策层。

它回答：

```text
根据当前任务、感知结果和 FlightState，
无人机现在应该做什么？
```

它可以消费：

```text
TargetObservation
FlightState
Mission state
Operator command
未来正式定义的 ObstacleObservation
```

并产生：

```text
VelocityCommand
takeoff intent
land intent
stop intent
mission state transition
```

Mission 不负责：

```text
UART
pymavlink
MAVLink packet
PX4 custom mode bit
Motor PWM
```

---

# 13. VelocityCommand

Person Following 等任务最终不应直接产生 MAVLink。

推荐关系：

```text
TargetObservation
      |
      v
Mission
      |
      v
VelocityCommand
      |
      v
FlightController
```

项目标准运动语义：

```text
forward
right
up
yaw_rate
```

正式单位、坐标约定和错误行为以：

```text
docs/FLIGHT_CONTROL_API.md
```

为准。

---

# 14. 系统四：Flight Control

Flight Control 负责：

```text
把高层飞行意图
转换成 PX4 可执行的控制
```

核心链路：

```text
Mission
   |
   v
FlightController
   |
   v
pymavlink
   |
   v
mavlink-routerd
   |
   v
PX4 / Pixhawk
   |
   v
ESC / Motor
```

`flight/` 不读取：

```text
YOLO results
bbox internals
Tracker internals
ReID embedding
Traffic count
```

---

# 15. FlightController

FlightController 是项目正式飞控执行入口。

它负责的能力包括：

```text
connection lifecycle
FlightState
normal ARM / DISARM
takeoff / land abstraction
Offboard lifecycle
VelocityCommand execution
stop
background sender
command watchdog
MAVLink abstraction
flight-specific errors
```

公开 API：

```text
[DESIGN]
以 docs/FLIGHT_CONTROL_API.md 为准
```

实际代码是否已经全部实现：

```text
必须检查真实仓库 / CURRENT_STATUS
```

不能因为接口已经设计完成，就自动写成 IMPLEMENTED。

---

# 16. Person Following 最终数据流

长期目标：

```text
Camera
  |
Person Detector
  |
Person Tracker
  |
Independent ReID
  |
TargetManager
  |
TargetObservation
  |
Mission
  |
VelocityCommand
  |
FlightController
  |
PX4
```

好处：

```text
人物算法可以替换
Mission policy 可以替换
Flight backend 可以演进
各层仍保持稳定边界
```

---

# 17. Obstacle Avoidance

当前：

```text
[PROPOSED]
Obstacle perception / avoidance
```

当前未知：

```text
[UNKNOWN]
最终 sensor
最终 depth/distance source
最终 algorithm
最终 interface
```

候选架构原则：

```text
Obstacle Perception
       |
       v
ObstacleObservation
       |
       v
Mission
```

Obstacle 模块不得直接发送 MAVLink。

长期安全原则：

```text
Obstacle safety > target chasing
```

但这不表示当前避障能力已经实现。

---

# 18. Camera / Shared Infrastructure

Person 和 Traffic 可以共享真正无业务语义的基础设施：

```text
Camera abstraction
Video Reader / Writer
Config loader
Logging
Timing
Generic visualization utilities
```

不能共享：

```text
Person identity logic
Traffic counting logic
TargetManager
Vehicle statistics state
```

当前已知：

```text
[VERIFIED]
CSI Camera physically connected
```

但：

```text
[UNKNOWN]
exact camera model
final resolution
final FPS
```

因此 Overview 不写死这些参数。

---

# 19. 当前硬件基础

当前核心平台事实：

```text
[VERIFIED]
Jetson Nano
Pixhawk 6C Mini
PX4 1.17.0
4S 3300mAh LiPo
Power Module
GPS module communication
RC receiver
4 ESC
4 motors
CSI camera physically connected
```

详细硬件和接线只以：

```text
docs/HARDWARE.md
```

为准。

特别注意：

```text
[UNKNOWN]
最终 onboard/in-flight Jetson power solution
```

当前台架开发供电状态不能自动等同于最终飞行供电方案。

---

# 20. 当前 Flight 基础验证

当前已经有实机证据支持：

```text
[VERIFIED]
Jetson <-> Pixhawk bidirectional MAVLink

Wireless QGroundControl through Jetson mavlink-router

Jetson Python through tcp:127.0.0.1:5760

QGC and Jetson Python simultaneous access without UART contention

Normal ARM / DISARM

Offboard transition

Offboard + ARM

Jetson -> PX4 -> ESC -> Motor
prop-off bench response
```

当前只有 `mavlink-routerd` 应直接拥有 `/dev/ttyTHS1`。2026-08-09 已安装
`/etc/mavlink-router/main.conf`，验证文件配置前台启动、systemd 启动/enable，并在 Jetson
重启后确认 QGC 自动恢复与本地 Python 再次收到真实 PX4 heartbeat。当前持久化部署基线已完成；
QGC 地址仍是部署时网络事实，不得假设永远保持 `192.168.3.25`。

易变部署值统一维护在 `configs/flight/jetson_pixhawk6c.yaml`；
`scripts/configure_mavlink_router.py` 可校验、备份并应用生成的 router 配置。使用说明见
`MAVLINK_ROUTER_CONFIG.md`。自动应用实现已通过 fake/unit 测试，并于 2026-08-09 在 Jetson
完成首次 DISARMED 安全重载、配置一致性、服务恢复、PX4 heartbeat 与 QGC 重连验收。

台架 motor response 的验证条件包括：

```text
flight battery connected
all four propellers removed
```

这些证明：

```text
基础通信与 actuator chain 已打通
```

不证明：

```text
带桨飞行安全
水平 velocity flight 已验证
autonomous takeoff/landing 已验证
```

---

# 21. Battery Telemetry 的准确描述

不能笼统写：

```text
Battery telemetry fully verified
```

当前更准确的是：

```text
[VERIFIED]
Power Module 主路径 battery voltage
已校准到接近外部测量

[UNKNOWN]
current measurement final accuracy

[OBSERVED]
USB + Pixhawk 条件下曾出现系统特定
battery telemetry/status 异常
```

详细参数以：

```text
docs/PX4_CONFIG.md
```

为准。

---

# 22. 当前定位限制

当前：

```text
[VERIFIED]
GPS driver / UBX communication works
GPS fix = 0
satellites_used = 0

No Optical Flow
No VIO
No External Vision Position
```

因此：

```text
[NOT FLIGHT VERIFIED]
Horizontal velocity flight
Horizontal position flight
Position hold
Autonomous hover
Autonomous takeoff
Autonomous landing
Person-following flight
```

GPS driver communication正常：

```text
!=
有效定位
```

---

# 23. 当前安全准备状态

当前已有 RC，三个参数目标已经应用：

```text
[VERIFIED PARAMETER]
COM_RC_OVERRIDE = 3

[VERIFIED PARAMETER]
COM_DISARM_MAN = 0

[VERIFIED PARAMETER + PROP-OFF BEHAVIOR]
RC_MAP_KILL_SW = 6
```

CH6 Kill 已完成四桨拆除、4S 动力供电下的电机级验证。RC stick/mode takeover 仍未完成。`COM_DISARM_MAN=0` 已应用并回读，但其官方语义约束 MC 手动推力模式中的空中手动 Disarm，不能用地面拆桨测试伪装成行为验证；该项保留为后续飞行准入审查。

所以：

```text
[SAFETY REQUIREMENT]
任何带桨 Autonomous / Offboard 实飞前
必须完成 RC takeover / Kill Switch 等 SAFETY.md 准入要求
```

PROJECT_OVERVIEW 不负责保存完整 PX4 safety parameter 列表。

详细安全事实以：

```text
docs/SAFETY.md
docs/PX4_CONFIG.md
```

为准。

---

# 24. 当前开发状态如何记录

PROJECT_OVERVIEW 不永久维护：

```text
CURRENT
DONE
BLOCKED
```

等阶段快照。

当前阶段统一由：

```text
docs/CURRENT_STATUS.md
```

维护。

长期开发路线由：

```text
docs/ROADMAP.md
```

维护。

因此本文件不会因为某一阶段切换而频繁改写。

---

# 25. 工作流不是严格单线顺序

项目不要求：

```text
Person 全部完成
    ->
Traffic 全部完成
    ->
Flight 才能开始
```

Person、Traffic、Flight 可以根据当前任务独立推进。

但每次具体任务要明确主要模块，并避免无必要跨模块修改。

Mission 与 Full Integration 则必须尊重前置接口成熟度。

---

# 26. 当前不作为核心目标的内容

除非用户以后明确提出，不优先引入：

```text
复杂 GUI
Web dashboard
数据库
ROS / ROS2
云服务
复杂地图系统
自定义 PX4 firmware
直接 Motor PWM
多无人机集群
```

其中：

```text
ROS_DOMAIN_ID 环境变量存在
```

不等于：

```text
项目已经采用 ROS
```

---

# 27. 性能评估原则

不同系统必须分别评价。

Person：

```text
Detection
Tracking
Independent ReID
Target Search
FPS / latency / resource usage
```

Traffic：

```text
Detection
Tracking
Counting Accuracy
Direction Accuracy
FPS / latency / resource usage
```

Flight：

```text
connection health
command handling
setpoint continuity
watchdog behavior
state transition
error handling
```

Jetson 整体：

```text
GPU memory
CPU usage
temperature
end-to-end latency
total throughput
```

禁止：

```text
用 YOLO mAP 代表整个系统能力
```

---

# 28. Ground Truth 与指标

没有正式 Ground Truth 时：

```text
不得声称 IDSW / IDF1 / HOTA / MOTA
```

可以报告真实测量：

```text
FPS
processing time
track lifespan
unique track IDs
resource usage
```

Traffic 的 Counting Accuracy 也必须基于人工或正式 Ground Truth。

---

# 29. 模型策略

模型选择以任务为中心。

Person 优先：

```text
person detection reliability
tracking stability
ReID reliability
target-search reliability
Jetson performance
```

Traffic 优先：

```text
vehicle detection accuracy
tracking suitability
counting reliability
direction reliability
Jetson performance
```

长期设计：

```text
Person 与 Traffic 使用独立模型配置和权重生命周期
```

---

# 30. Jetson 的最终角色

Jetson 是：

```text
high-level intelligent companion computer
```

负责：

```text
Perception
Identity
Traffic Analysis
Mission Decision
Flight Command Generation
```

Jetson 不是：

```text
replacement flight controller
```

---

# 31. Pixhawk / PX4 的最终角色

Pixhawk / PX4 负责：

```text
real-time flight control
sensor fusion
attitude stabilization
position / velocity control
control allocation
failsafe
actuator output
```

Mission 不替代 PX4。

FlightController 也不是重新实现姿态控制器。

---

# 32. 目标使用体验

最终业务代码应表现为：

```text
业务层调用稳定 FlightController API
```

而不是在视觉代码中散落：

```python
mavutil.mavlink_connection(...)
command_long_send(...)
set_position_target_local_ned_send(...)
```

概念上可以是：

```python
flight.connect()
flight.arm()
flight.takeoff(height)

while mission_running:
    observation = person_pipeline.process(frame)
    command = mission.step(observation, flight.get_state())
    flight.set_velocity(
        forward=command.forward,
        right=command.right,
        up=command.up,
        yaw_rate=command.yaw_rate,
    )

flight.stop()
flight.land()
```

这只是：

```text
[DESIGN EXAMPLE]
```

不是对当前真实类名、Mission API 或代码实现状态的声明。

---

# 33. 项目成功标准

项目最终成功不是：

```text
“电机可以转”
```

而是能够分别证明：

```text
1. Person Search 能可靠检测、跟踪、识别并重新找到目标人物。

2. Traffic Analysis 能作为独立 Pipeline
   可靠完成车辆检测、跟踪、过线和统计。

3. FlightController 提供稳定、可测试、
   与视觉隔离的飞行控制接口。

4. Mission 能把标准化 Observation
   转换成受约束的高层飞行意图。

5. 有满足目标飞行模式需求的可靠位置/速度估计。

6. 基础带桨飞行、RC takeover、Failsafe 和 Offboard
   按 SAFETY.md 分阶段完成验证。

7. Person Following / Obstacle Avoidance 等自主任务
   只有在基础飞行安全验证完成后再进入实飞。

8. 各模块可以独立测试、替换和优化。

9. Jetson 整体性能满足最终部署需求。
```

---

# 34. 文档职责

```text
AGENTS.md
    Coding Agent 行为规范

docs/PROJECT_OVERVIEW.md
    项目长期目标和业务范围

docs/ARCHITECTURE.md
    模块职责和依赖方向

docs/FLIGHT_CONTROL_API.md
    FlightController 接口和语义

docs/HARDWARE.md
    实际硬件、接线和供电

docs/PX4_CONFIG.md
    PX4 / MAVLink 参数和验证状态

docs/ENVIRONMENT.md
    PC / Jetson 软件环境

docs/CURRENT_STATUS.md
    当前阶段、完成项、已验证项和限制

docs/SAFETY.md
    实机与软件安全规则

docs/ROADMAP.md
    长期阶段和验收顺序
```

不要让 PROJECT_OVERVIEW 与上述文档重复保存容易变化的具体参数。

---

# 35. 最终原则

长期保持：

```text
Person Search focuses on identity.

Traffic Analysis focuses on statistics.

Mission focuses on decisions.

FlightController focuses on safe flight execution.

PX4 focuses on stabilizing and controlling the aircraft.
```

项目优先：

```text
职责清晰
接口明确
依赖单向
独立测试
事实可验证
安全默认
```

而不是构建一个什么都做的万能系统。

最终目标是一套：

```text
可理解
可维护
可测试
可替换
可部署到 Jetson
可与真实 PX4 飞控安全集成
```

的完整智能无人机系统。

---

# 审计结论

本轮 PROJECT_OVERVIEW 审计完成以下关键修正：

```text
1. PROJECT_OVERVIEW 不再永久维护“当前阶段”；
   当前状态统一交给 CURRENT_STATUS.md。

2. 将 Mission 明确为独立层，
   不再把人物、交通、Flight 三层直接混成同一级业务关系。

3. Person -> Mission -> Flight -> PX4
   与已审计 ARCHITECTURE.md 对齐。

4. Traffic 当前保持独立，
   删除预设的 Mission -> Traffic 具体调度设计。

5. Person / Traffic 明确使用独立模型配置、
   权重路径、实例和生命周期；
   不再保留“早期默认同权重”的表述。

6. FlightController API 被标为设计契约；
   不因为文档存在就宣称代码已经实现。

7. 修正“Battery telemetry 已全部验证”的过度声明，
   区分电压校准、电流精度和 USB 条件异常观察。

8. GPS communication 与 GPS fix 明确分开。

9. 增加当前 Autonomous / Offboard
   尚未实飞验证的安全边界。

10. 增加 RC takeover / Kill Switch
    在带桨自主飞行前的准入要求。

11. Obstacle Avoidance 保持 PROPOSED / UNKNOWN，
    不假设已有传感器或算法。

12. 具体 Tracker、配置、模型、脚本的真实存在状态
    交给仓库检查，而不是 Overview 直接宣称。

13. 将成功标准从“模块存在”
    提升为“各层能力有明确验证证据”。
