# ARCHITECTURE.md

> 审计状态：**AUDITED**
>
> 审计日期：2026-08-09  
> 当前阶段：**Flight Control Foundation**
>
> 本文档定义项目长期软件架构、模块职责、依赖方向、数据边界和禁止跨层调用规则。
>
> 状态标签：
>
> - `[VERIFIED]`：实机或当前环境已经确认
> - `[OBSERVED]`：实际观察到但未完整验收
> - `[DESIGN]`：已经确定的软件架构设计
> - `[PROPOSED]`：候选设计，尚未最终实现/验证
> - `[UNKNOWN]`：当前未知，Coding Agent 必须先检查真实仓库/硬件
> - `[NOT IMPLEMENTED]`：当前没有证据证明已经实现
>
> **重要：本文档定义的是目标架构。不能根据本文档反推真实仓库一定已经存在对应文件、类或模块。Coding Agent 开工前必须先搜索真实仓库。**

---

## 1. 顶层架构

项目采用五个明确边界：

```text
common/
person_search/
traffic/
mission/
flight/
```

关系：

```text
                    +----------------+
                    |     common     |
                    | camera/config  |
                    | logging/types  |
                    +--------+-------+
                             |
          +------------------+------------------+
          |                  |                  |
          v                  v                  v
  person_search/         traffic/          flight/
          |                  |                  ^
          |                  |                  |
          v                  v                  |
 TargetObservation    TrafficStatistics         |
          |                                     |
          +--------------> mission/ -------------+
                              |
                              v
                       FlightCommand /
                       VelocityCommand
```

核心原则：

```text
[DESIGN]

PERSON SEARCH != TRAFFIC ANALYSIS

VISION != FLIGHT

MISSION DECISION != FLIGHT EXECUTION

FLIGHT EXECUTION != PX4 LOW-LEVEL CONTROL
```

---

## 2. 各层一句话职责

```text
common/
    提供真正通用的基础设施。

person_search/
    找人、跟人、判断是不是目标人物。

traffic/
    检测车辆、跟踪车辆、统计车流。

mission/
    根据感知和飞行状态决定“无人机现在应该做什么”。

flight/
    把高层飞行意图安全转换成 pymavlink / PX4 控制。

PX4
    负责姿态稳定、速度/位置控制、控制分配、电机输出和 failsafe。
```

---

## 3. 人物任务完整数据流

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
      |
      v
MissionManager
      |
      v
VelocityCommand / High-level Flight Intent
      |
      v
FlightController
      |
      v
pymavlink / MAVLink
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

这条链路中：

```text
Person Detector
Person Tracker
Independent ReID
TargetManager
```

全部禁止直接访问：

```text
pymavlink
MAVLink
PX4 mode
UART
Motor PWM
```

---

## 4. 交通任务完整数据流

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
      |
      v
CSV / JSON / Visualization
```

默认：

```text
[DESIGN]
Traffic Analysis 不直接控制飞行器。
```

如果未来任务要求：

```text
飞到区域 A
统计车流
飞到区域 B
继续统计
```

也应该由 `mission/` 协调：

```text
mission/
   |
   +--> flight/
   |
   +--> traffic/ start/stop
```

而不是：

```text
traffic/ -> FlightController
```

---

## 5. 推荐目录边界

长期建议：

```text
src/uav_tracking/
├── common/
├── person_search/
├── traffic/
├── mission/
└── flight/

configs/
├── common/
├── person/
├── traffic/
├── mission/
├── flight/
├── trackers/
└── experiments/

tests/
├── common/
├── person_search/
├── traffic/
├── mission/
└── flight/

models/
outputs/
├── person/
└── traffic/
```

规则：

```text
[DESIGN]
只有功能真正需要时才创建文件。
禁止为了“看起来完整”提前生成大量空模块。
优先修改已有实现，而不是平行创建新版本。
```

---

## 6. common/

`common/` 只保存真正跨业务通用的基础设施。

允许：

```text
Camera abstraction
VideoReader
VideoWriter
Config loader
Logging
Timer
Generic geometry/data utilities
Environment detection
lightweight shared dataclasses
```

禁止：

```text
Person ReID
Target matching
Traffic counting
Vehicle direction
Mission decision
FlightController
MAVLink command
PX4 mode handling
```

判断标准：

> 删除 Person、Traffic、Mission 和 Flight 之后，这段代码依然有明确通用意义，才适合进入 `common/`。

---

# PERSON SEARCH

## 7. person_search/

职责：

```text
Detect person
Track person
Re-identify person
Manage target/global identity
Find target
Output TargetObservation
```

建议核心数据：

```text
PersonDetection
PersonTrack
ReIDFeature
TargetIdentity
TargetObservation
```

---

## 8. Person Detector

接口概念：

```text
Frame -> PersonDetection[]
```

它可以知道：

```text
image
bbox
confidence
class
```

它不知道：

```text
MAVLink
PX4
FlightController
traffic ROI
vehicle count
mission policy
```

---

## 9. Person Tracker

接口：

```text
PersonDetection[] -> PersonTrack[]
```

Track ID 是：

```text
temporary tracking identity
```

不是：

```text
global person identity
```

Tracker 内部 ReID 如果存在，只服务：

```text
data association
reduce ID switches
```

不能直接当作最终目标人物身份判断。

---

## 10. Independent Person ReID

职责：

```text
person crop
    |
    v
embedding
    |
    v
gallery comparison
    |
    v
identity evidence
```

它与 Tracker 内部 ReID 概念上必须分开。

它不负责：

```text
MOT lifecycle
Mission decision
Flight control
Traffic statistics
```

---

## 11. TargetManager

职责：

```text
PersonTrack
+
Independent ReID result
+
Target Gallery
        |
        v
Global Target Identity
        |
        v
TargetObservation
```

它可以处理：

```text
target visible
target lost
target reacquired
identity confidence
target confidence
```

它不得生成 MAVLink 或直接调用 FlightController。

---

## 12. TargetObservation

人物业务对外统一输出：

```text
TargetObservation
```

候选字段：

```python
target_visible: bool
target_x: float | None
target_y: float | None
bbox: ...
confidence: float
timestamp: float
global_person_id: ...
frame_width: int | None
frame_height: int | None
target_scale: float | None
```

禁止放入：

```text
MAVLink packet
PX4 mode
Motor value
raw ReID embedding
tracker internal object
```

---

# TRAFFIC

## 13. traffic/

职责：

```text
vehicle detection
vehicle tracking
ROI
counting line
crossing detection
direction
traffic statistics
```

候选数据：

```text
VehicleDetection
VehicleTrack
CrossingEvent
TrafficStatistics
```

禁止依赖：

```text
Person ReID
TargetManager
Global Person ID
FlightController
```

---

## 14. Person Detector 与 Vehicle Detector 必须分离

本轮架构审计明确修正原文。

最终规则：

```text
[DESIGN]

Person Detector:
    使用人物任务自己的配置和模型权重。

Vehicle Detector:
    使用交通任务自己的配置和模型权重。
```

二者：

```text
model config       独立
weight path        独立
model instance     独立
lifecycle          独立
evaluation         独立
output semantics   独立
```

可以：

```text
使用同一种模型框架，例如都基于 YOLO。
```

但不得默认：

```text
person 与 traffic 指向同一个权重文件
person 与 traffic 共用一个全局 detector 实例
```

如果未来实验明确证明共享权重更合适，必须作为一次新的架构决定，而不是默认行为。

---

## 15. Vehicle Detector

接口：

```text
Frame -> VehicleDetection[]
```

车辆类别由 `traffic` 自己的配置控制。

不得从 Person Detector 配置隐式继承车辆类别。

---

## 16. Vehicle Tracker

接口：

```text
VehicleDetection[] -> VehicleTrack[]
```

可以从轻量实时方案建立基线，例如：

```text
[PROPOSED]
YOLO + ByteTrack
```

但具体算法取决于交通任务实际指标。

不得因为人物任务用了复杂 Tracker / ReID，就自动复制到交通系统。

---

## 17. Traffic Counter

职责：

```text
VehicleTrack
+
ROI
+
Counting Line
        |
        v
CrossingEvent
        |
        v
TrafficStatistics
```

禁止：

```text
TrafficCounter -> pymavlink
TrafficCounter -> FlightController
```

---

# MISSION

## 18. mission/ 是独立层

本轮正式确定：

```text
[DESIGN]
MissionManager 从 flight/ 中移出，
成为独立 mission/ 层。
```

原因：

```text
MissionManager 需要消费人物/障碍/飞行状态，
而 flight/ 不应该反向依赖 person_search/ 或其他业务模块。
```

因此：

```text
mission/ != flight/
```

---

## 19. MissionManager 的职责

MissionManager 回答：

> 根据当前任务、感知结果和飞机状态，无人机现在应该做什么？

它可以消费：

```text
TargetObservation
ObstacleObservation
FlightState
Mission state
operator command
```

它可以产生：

```text
takeoff intent
land intent
stop intent
VelocityCommand
mission state transition
```

---

## 20. VelocityCommand

Mission 与 Flight 之间统一使用一个明确运动对象。

建议：

```python
@dataclass
class VelocityCommand:
    forward: float
    right: float
    up: float
    yaw_rate: float
```

语义与 `FLIGHT_CONTROL_API.md` 一致：

```text
forward + = 向机头前方
right   + = 向机体右侧
up      + = 向上

yaw_rate unit = rad/s
yaw_rate +    = 向右偏航
```

不再设计独立、含义重复的 `yaw intent` 通道。

---

## 21. MissionManager 不做什么

禁止 MissionManager：

```text
直接 command_long_send()
维护 /dev/ttyTHS1
解析 HEARTBEAT
处理 COMMAND_ACK 数值
自己转换 NED
自己构造 SET_POSITION_TARGET_LOCAL_NED
直接操作 ESC / Motor
```

这些属于：

```text
flight/
FlightController
MAVLink Backend
```

---

## 22. 人物跟随中的职责边界

例如：

```text
TargetObservation:
    target is left
    target is far
          |
          v
MissionManager:
    decide velocity intent
          |
          v
VelocityCommand:
    forward=...
    right=...
    up=...
    yaw_rate=...
          |
          v
FlightController
```

Person Search 负责“看见什么”。

Mission 负责“应该怎么动”。

Flight 负责“安全执行这个运动意图”。

---

# FLIGHT

## 23. flight/

`flight/` 是飞控执行层。

它回答：

> 上层已经决定了运动意图，我如何可靠、安全地把它交给 PX4？

职责：

```text
connection lifecycle
heartbeat / telemetry state
ARM / DISARM
takeoff / land abstraction
Offboard lifecycle
velocity command
stop
watchdog
MAVLink abstraction
error conversion
```

公开 API 以：

```text
FLIGHT_CONTROL_API.md
```

为准。

---

## 24. FlightController 不知道业务细节

FlightController 不知道：

```text
YOLO
bbox
target ID
ReID embedding
traffic count
vehicle class
counting line
person gallery
```

它只接收：

```text
flight intent
VelocityCommand
takeoff
land
stop
```

---

## 25. MAVLink Backend

建议把 pymavlink 细节隔离在 `flight/` 内。

候选：

```text
flight/mavlink_backend.py
```

但真实仓库已有结构优先。

职责：

```text
configured MAVLink transport connection
heartbeat receive
message receive
COMMAND_LONG
mode request
setpoint send
COMMAND_ACK decode
PX4 mode decode
```

内部接口可以类似：

```python
backend.connect()
backend.send_arm()
backend.send_disarm()
backend.request_mode(...)
backend.send_velocity_setpoint(...)
backend.read_state()
```

这些不是业务公开 API。

当前正式部署目标：

```text
FlightController
    |
    v
PymavlinkBackend
    |
    | tcp:127.0.0.1:5760
    v
mavlink-routerd on Jetson
    |                     \
    | TELEM2 UART          +-- UDP/Wi-Fi --> QGroundControl
    v
PX4 / Pixhawk
```

只有 router 直接拥有 `/dev/ttyTHS1`。QGC endpoint 地址属于 Jetson 部署配置，
不属于 FlightController、Mission 或视觉业务配置。

---

## 26. pymavlink 边界

当前：

```text
[VERIFIED]
pymavlink 2.4.49
```

当前正式 backend：

```text
[DESIGN]
pymavlink
```

Person / Traffic / Mission 默认不得：

```python
from pymavlink import mavutil
```

正常情况下只有 `flight/` 可以依赖 pymavlink。

---

## 27. PX4 与 Jetson 的职责

PX4 负责：

```text
attitude stabilization
rate control
position/velocity control
control allocation
motor output
sensor fusion
arming checks
failsafe
```

Jetson：

```text
发送高层飞行意图
```

项目禁止：

```text
Jetson business code -> raw Motor PWM
```

关系：

```text
Jetson asks for motion.
PX4 controls the aircraft.
```

---

## 28. 飞行坐标边界

业务层统一：

```text
forward
right
up
yaw_rate
```

Mission 不处理：

```text
NED down
MAV_FRAME
type_mask
PX4 custom mode bitfields
```

这些由：

```text
FlightController / MAVLink Backend
```

处理。

---

## 29. Offboard Sender

Offboard sender 属于：

```text
flight/
```

不属于：

```text
mission/
vision loop
person_search/
traffic/
common/
```

数据流：

```text
MissionManager
      |
      | update VelocityCommand
      v
FlightController
      |
      v
desired command
      |
      v
background sender
      |
      v
PymavlinkBackend
      |
      v
local mavlink-router TCP
      |
      v
PX4
```

PX4 官方最低 Offboard proof-of-life 要求：

```text
> 2 Hz
```

项目候选：

```text
[PROPOSED]
20 Hz
```

不能把 20 Hz 写成 PX4 强制要求。

---

## 30. Command Watchdog

watchdog 属于 `flight/`。

用途：

```text
上层停止更新 command
        |
        v
command stale
        |
        v
desired velocity -> zero
```

不是：

```text
DISARM
RC Kill
```

当前候选：

```text
[PROPOSED]
command_timeout = 0.5 s
```

---

# OBSTACLE AVOIDANCE

## 31. 避障架构状态

当前避障属于未来设计：

```text
[PROPOSED]
Obstacle perception pipeline
```

当前：

```text
[UNKNOWN]
最终避障传感器
最终距离/深度来源
最终算法
最终数据格式
```

因此不能写成硬件已经存在。

候选关系：

```text
Depth / Distance / Vision Source
        |
        v
Obstacle Detector
        |
        v
ObstacleObservation
        |
        v
MissionManager
```

禁止：

```text
ObstacleDetector -> pymavlink
ObstacleDetector -> Motor
```

---

## 32. ObstacleObservation

如果未来实现，应该只表达感知事实，例如：

```text
obstacle detected
direction
distance
confidence
timestamp
```

不直接表达：

```text
MAVLink command
PWM
PX4 mode
```

是否减速、停止或绕行由 Mission 决定。

---

# DATA / DEPENDENCIES

## 33. 数据结构原则

优先使用明确类型：

```python
@dataclass
class PersonDetection:
    ...

@dataclass
class TargetObservation:
    ...

@dataclass
class TrafficStatistics:
    ...

@dataclass
class VelocityCommand:
    ...
```

避免：

```python
dict
```

在各层之间传递不透明字段。

禁止万能对象：

```text
AIResult
EverythingState
GlobalContext
MainData
```

---

## 34. 依赖方向

允许：

```text
person_search -> common
traffic       -> common
mission       -> common
flight        -> common
```

允许的业务流：

```text
person_search -> mission
mission       -> flight
```

交通默认：

```text
traffic -> output
```

如果任务编排确实需要：

```text
mission -> traffic public control interface
```

可以由 mission 控制 pipeline start/stop，但不能访问 traffic 内部模型对象。

---

## 35. 禁止依赖

```text
person_search -X-> flight
traffic       -X-> flight

flight -X-> person_search
flight -X-> traffic
flight -X-> mission

person_search -X-> traffic
traffic       -X-> person_search
```

特别禁止循环：

```text
person_search -> mission -> flight -> person_search
MissionManager -> PersonTracker -> MissionManager
```

---

## 36. 接口优先于内部对象

正确：

```python
observation = person_pipeline.process(frame)
mission.update_target(observation)
command = mission.step(state)
flight.set_velocity(...)
```

错误：

```python
mission.person_tracker.detector.model.results...
```

禁止跨层抓取另一个模块深层对象。

---

# CONFIG / MODEL LIFECYCLE

## 37. 配置必须分业务

推荐：

```text
configs/
├── person/
├── traffic/
├── mission/
├── flight/
├── trackers/
└── experiments/
```

不要把所有东西塞进一个万能 `config.yaml`。

尤其人物模型与交通模型配置必须分离。

---

## 38. 模型生命周期

每条业务 Pipeline 自己拥有模型实例。

```text
PersonSearchPipeline
    owns PersonDetector
    owns PersonTracker
    owns IndependentReID

TrafficPipeline
    owns VehicleDetector
    owns VehicleTracker
    owns TrafficCounter
```

禁止：

```text
逐帧初始化模型
隐式全局 detector
Person / Traffic 偷偷共享同一可变模型实例
```

---

# CURRENT PHASE

## 39. 当前阶段

当前开发重点：

```text
[DESIGN]
Flight Control Foundation
```

当前允许优先开发：

```text
flight/
MAVLink backend
FlightController
flight types
flight config
unit tests
mock tests
hardware-safe integration tests
```

当前不应顺手扩展：

```text
Person Following PID
Obstacle Avoidance
Traffic Counter
GUI
ROS conversion
Web Server
Database
```

---

## 40. 真实仓库资产状态

原文曾直接声明一些 Person Benchmark 文件“已经存在”。

在本轮架构审计中，没有重新读取真实代码仓库确认这些路径。

因此：

```text
[UNKNOWN]
configs/experiments/baseline.yaml
configs/trackers/*.yaml
models/visdrone_person_vehicle_finetune_960.pt
```

是否仍真实存在、是否仍是当前正式资产，应由 Coding Agent 在仓库中搜索确认。

规则：

```text
[DESIGN]
Flight Control Foundation 默认不修改 Person Benchmark 资产。
```

如果必须跨模块修改，先说明接口为什么不足。

---

# TESTING / SAFETY

## 41. 测试架构

建议：

```text
tests/
├── common/
├── person_search/
├── traffic/
├── mission/
└── flight/
```

Flight 测试区分：

```text
unit
mock backend
Jetson + Pixhawk integration
bench
flight
```

需要真实 Pixhawk 的测试不能当普通 unit test 自动执行。

---

## 42. 硬件测试隔离

普通自动测试：

```text
不得意外 ARM
不得驱动电机
```

真实硬件测试必须显式执行。

拆桨台架：

```text
REMOVE ALL PROPELLERS
```

任何带桨 Autonomous / Offboard 实飞前：

```text
[SAFETY REQUIREMENT]
RC emergency takeover chain verified
RC Kill Switch configured and bench-verified
position/velocity estimation valid
safety configuration finalized
```

具体安全规则维护在 `SAFETY.md`。

---

# LOGGING / ERRORS

## 43. 日志边界

建议前缀：

```text
[PERSON]
[TRAFFIC]
[MISSION]
[FLIGHT]
```

禁止高频循环无节制 `print()`。

---

## 44. 错误边界

底层错误逐层转换：

```text
transport / pymavlink error
        |
        v
flight backend error
        |
        v
FlightControlError
        |
        v
MissionManager safe policy
```

Mission 不判断：

```text
errno
MAV_RESULT numeric value
serial driver implementation detail
```

---

# FUTURE UI

## 45. UI

未来如果增加 UI：

```text
UI
 |
 +--> reads public system state
 |
 +--> sends high-level commands
```

UI 不应：

```text
直接拥有 detector internals
直接发送 MAVLink
保存所有 global mutable state
```

当前阶段不实现复杂 GUI。

---

# FINAL ARCHITECTURE

## 46. 最终职责链

```text
Camera produces frames.

Person Detector produces person detections.
Person Tracker produces temporary tracks.
Independent ReID produces identity evidence.
TargetManager produces TargetObservation.

Vehicle Detector produces vehicle detections.
Vehicle Tracker produces vehicle tracks.
Traffic Counter produces TrafficStatistics.

MissionManager consumes standardized observations and FlightState.
MissionManager decides what the aircraft should do.

FlightController executes high-level flight intentions.
pymavlink transports MAVLink.
mavlink-router routes MAVLink between the local client, UART, and QGC.
PX4 stabilizes and controls the aircraft.
```

---

## 47. 最终依赖图

```text
                    common
             /        |        \
            /         |         \
           v          v          v
 person_search      traffic     flight
       |                         ^
       |                         |
       v                         |
     mission --------------------+
```

更完整地：

```text
person_search
    |
    | TargetObservation
    v
mission
    |
    | VelocityCommand / takeoff / land / stop
    v
flight
    |
    | pymavlink / MAVLink
    v
mavlink-router
    |
    v
PX4
```

Traffic 默认独立：

```text
traffic -> TrafficStatistics
```

需要任务编排时：

```text
mission -> traffic public lifecycle interface
```

但：

```text
traffic -X-> flight
```

---

# 审计结论

本轮 `ARCHITECTURE.md` 已完成架构审计。

关键修正：

```text
1. MissionManager 从 flight/ 移出，独立为 mission/。

2. 修复原文内部矛盾：
   flight 不再需要依赖 person_search。

3. Person Detector 与 Vehicle Detector：
   框架可相同，
   但模型配置、权重、实例、生命周期和评估必须独立。

4. Mission -> Flight 统一使用 VelocityCommand：
   forward/right/up/yaw_rate。
   不再另外建立重复 yaw intent。

5. Obstacle Avoidance 明确为 [PROPOSED]，
   不假设当前已经存在避障传感器。

6. 原文声称“已存在”的 Person Benchmark 路径改为 [UNKNOWN]，
   等 Coding Agent 检查真实仓库后再确认。

7. Flight 继续保持纯执行层：
   不知道 YOLO/bbox/ReID/traffic。

8. 保留：
   stop / stop_offboard / land / disarm / RC Kill
   的职责分离，并把紧急安全交给 SAFETY.md。
```

该版本可以作为 Coding Agent 的长期软件架构基线。
