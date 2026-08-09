# AGENTS.md

> 状态：**ACTIVE / COMPATIBILITY-MIGRATION**
>
> 目标：在保护现有 Person Tracking / Phase 1A 的前提下，允许按用户当前任务推进 Flight Control Foundation，并保持 Person / Traffic / Mission / Flight 的依赖隔离、测试隔离和实机安全。
>

---

## 0. 指令优先级与事实判定

指令优先级：

1. 平台 System / Developer 指令
2. 用户当前明确要求
3. 本文件 `AGENTS.md`
4. 当前任务相关正式项目文档
5. `README.md`

代码、配置、测试和实机输出用于确认“当前实际实现状态”，但不能推翻更高优先级的架构、安全和接口约束。

冲突时遵循：

- 当前实际行为：以真实代码、配置、可复现测试和实机输出为证据。
- 预期接口与架构：以用户要求、AGENTS、正式 API / ARCHITECTURE 文档为准。
- 安全约束冲突：采用更严格的规则。
- 不得因为代码当前能运行，就认定其一定符合预期设计。
- 不得因为新工作流被选中，就自行宣布旧工作流已经完成。

用户当前要求可以决定任务目标、范围和工作流。

普通的“实现、测试或连接飞控”要求，不自动构成绕过安全硬约束的授权。
若用户希望修改架构边界或安全规则，必须明确指出要修改的具体规则及适用范围。

“允许实机操作”也不等于允许 Force Arm、绕过 Preflight Check、关闭 PX4 failsafe，
或在未拆桨状态下进行电机台架测试。

---

## 1. 工作流规则

项目长期包含：

```text
common
person_search
traffic
mission
flight
```

主要业务工作流：

```text
person_search
traffic
flight
```

`mission` 是独立任务决策层，不等于 `flight`。

当前工作流不永久写死在 AGENTS 中。按以下顺序确定：

1. 用户当前明确任务
2. `docs/CURRENT_STATUS.md`（如果存在）
3. `README.md`
4. 当前仓库实际实现和测试

如果 `CURRENT_STATUS.md` 已存在，则当前阶段、完成项、验证项和限制由该文档维护；AGENTS 只维护工作流选择规则和长期硬边界。

切换工作流优先级不表示其他工作流已完成、废弃或允许被重构。一次具体任务原则上只推进一个主要业务模块。

---

## 2. Person Phase 1A 保护

开始 `flight` 开发不表示 Person Phase 1A 已完成。

除非用户当前任务明确要求，否则不得因为 flight 开发而：

- 删除、移动或重命名现有 Person 配置、脚本和入口。
- 更换 Person 模型或 Tracker。
- 改变现有指标、实验输出语义或测试行为。
- 把 pymavlink 或其他 flight 依赖变成 Person 的强制依赖。
- 为了 flight 大规模重构 `person_search`。

旧文档声称某文件存在、但真实仓库找不到时：报告差异，以真实仓库作为当前实现证据，不得伪造缺失文件。

---

## 3. 顶层架构

必须保持：

```text
PERSON SEARCH != TRAFFIC ANALYSIS != MISSION DECISION != FLIGHT EXECUTION
```

主依赖方向：

```text
Person Search
    |
    | TargetObservation
    v
Mission
    |
    | VelocityCommand / high-level flight intent
    v
Flight
    |
    | pymavlink / MAVLink
    v
PX4 / Pixhawk
```

Traffic 当前保持独立：

```text
Traffic Pipeline -> TrafficStatistics
```

Traffic 当前不得依赖 Mission 或 Flight。

未来若用户明确要求 Mission 调度 Traffic，必须先定义公开接口、依赖方向和生命周期，不得直接访问 Traffic 内部实现。AGENTS 不提前规定具体 Mission -> Traffic API。

---

## 4. 模块职责

### common

允许真正跨业务通用的能力：

- Camera / Video abstraction
- Config loader
- Logging / Timing
- Generic geometry
- Generic lightweight data types
- Environment helpers

禁止放入：

- Person ReID / Target matching
- Traffic counting
- Mission policy
- FlightController
- pymavlink / MAVLink / PX4 adapter

不要为消除少量重复代码制造虚假抽象。

### person_search

只负责：

```text
Person detection
Person tracking
Independent Person ReID
Target / global identity
TargetManager
TargetObservation
```

不得直接调用 FlightController、pymavlink、MAVLink、PX4、UART 或 Motor PWM。

### traffic

只负责：

```text
Vehicle detection
Vehicle tracking
ROI / Counting Line
CrossingEvent
Direction
TrafficStatistics
```

不得依赖 Person ReID、TargetManager、Global Person ID、Mission internals、FlightController 或 pymavlink。

### mission

负责：

```text
消费标准化 Observation
消费 FlightState
维护 mission state
决定无人机下一步做什么
生成高层飞行意图
```

不得维护 UART、调用 `recv_match()` / `command_long_send()`、处理裸 MAV_RESULT、构造 MAVLink packet 或直接控制 Motor / ESC。

### flight

负责：

```text
connection lifecycle
FlightState
ARM / DISARM
takeoff / land abstraction
Offboard lifecycle
VelocityCommand execution
background sender
command watchdog
MAVLink abstraction
flight-specific errors
```

不得知道 YOLO、bbox、Person ID、ReID embedding、Vehicle class、Traffic count 或 Counting Line。

公开 API 以 `docs/FLIGHT_CONTROL_API.md` 为准（如果存在）。

---

## 5. Pipeline 契约与模型隔离

Person：

```text
Frame -> PersonDetection -> PersonTrack
      -> Independent ReID -> TargetManager
      -> TargetObservation
```

必须区分：

- Track ID
- Global Person ID
- Tracker ReID
- Independent Person ReID

Tracker ReID 不得自动等同于最终人物身份识别。

Traffic：

```text
Frame -> VehicleDetection -> VehicleTrack
      -> ROI / Counting Line -> CrossingEvent
      -> TrafficStatistics
```

Person Detector 与 Vehicle Detector 可以使用相同模型框架，但必须保持：

- 配置独立
- 权重路径独立
- 模型实例独立
- 生命周期独立
- 评估独立
- 业务语义独立

不得默认共享同一权重或隐式全局 Detector。未来若要共享权重，必须由用户明确决定。

---

## 6. 视觉运行时兼容规则

- Detector、Tracker、ReID 必须在所属 Pipeline 生命周期中初始化一次。
- 禁止逐帧加载 Detector、Tracker 或 ReID 模型。
- Tracker 类型必须由实验/业务配置选择，禁止写死为全局常量。
- Person 输出写入 `outputs/person/`。
- Traffic 输出写入 `outputs/traffic/`。
- Flight 日志、遥测或测试结果如需持久化，写入独立的 `outputs/flight/`。
- 不同 Pipeline 输出不得混放。
- 不得从旧工程 `E:\ByteTrack\yolox` 或 `drone_ai` 直接 import 代码。
- 可以研究旧工程算法思想，但进入当前仓库的代码必须自包含、来源清晰、满足当前依赖并符合许可证要求。

---

## 7. 文件与代码规则

优先修改已有正式实现。

禁止为了规避理解现有代码而创建：

```text
*_v2.py
*_new.py
*_final.py
*_fixed.py
*_copy.py
```

规则：

- 一个模块只承担一个主要职责。
- 函数保持清晰、可测试；不要机械按行数拆分。
- 只有功能真实需要时才新增目录/文件。
- 禁止提前创建大量空模块。
- 禁止 `VisionSystem`、`AIManager`、`MainProcessor`、`EverythingState`、`GlobalContext`、`process_everything(frame)` 一类跨业务万能对象。

长期目录建议：

```text
src/uav_tracking/
├── common/
├── person_search/
├── traffic/
├── mission/
└── flight/
```

真实仓库已有结构优先。

---

## 8. Agent 开工流程

每次任务开始前：

1. 读取用户当前任务。
2. 读取本文件。
3. 读取 `README.md`。
4. 读取与当前任务相关的正式项目文档、配置和已有实现。
5. 搜索仓库是否已有相同或相近实现。
6. 明确任务所属模块。
7. 列出预计修改/新增文件和简短方案。
8. 检查是否跨模块。
9. 优先最小修改和复用现有实现。
10. 完成测试和必要回归。
11. 报告未验证内容。
12. 完成当前要求后停止。

任务所属模块：

```text
common / person_search / traffic / mission / flight
```

若同时修改 `person_search`、`traffic`、`mission`、`flight` 中两个或以上，编码前必须说明：

- 为什么跨模块修改不可避免
- 正确依赖方向
- 修改文件
- 如何避免循环依赖
- 如何验证其他 Pipeline 未被破坏

`common` 修改若影响多个系统，同样要说明影响范围。

### 8.1 过程沟通与进度播报

每个任务都必须让用户清楚知道 Agent 当前在做什么，不得只在全部完成后一次性报告。

任务开始时必须先用简短中文说明：

```text
当前任务目标
任务所属模块
当前准备执行的阶段
预计修改/新增文件
是否会操作 Jetson、外部服务或真实飞控
```

执行过程中，在以下节点必须主动播报进度：

1. 开始只读检查、方案设计、编码、测试、部署或实机验证等主要阶段时。
2. 准备修改文件、系统配置、服务状态、网络配置或真实设备前。
3. 一个主要阶段完成并得到可验证结果时。
4. 发现事实冲突、测试失败、计划变化、风险增加或需要回滚时。
5. 需要用户执行命令、输入密码、确认硬件状态或提供输出时。
6. 持续工作期间不得让用户长时间无法判断进度；耗时操作应提供简短阶段更新。

每次过程播报优先包含：

```text
当前正在做什么
为什么要做
本阶段会修改什么 / 不会修改什么
是否影响现有 Pipeline 或真实飞控
完成后下一步是什么
```

向用户提供命令前必须说明命令用途，并明确区分：

```text
只读检查
仓库文件修改
Jetson / systemd / 网络状态修改
真实飞控连接
ARM / Offboard / 运动 / 电机相关操作
```

涉及 Jetson、systemd、网络重载或真实飞控时，还必须在执行前说明预期中断、恢复方式和
安全前提；不得把会改变状态的命令伪装成普通检查命令。

过程播报应以主要里程碑为单位，不要求逐条报告无风险的文件搜索或重复命令；但不得因为
避免刷屏而省略状态修改、实机风险、测试结果或等待用户操作等关键信息。

阶段完成后应说明实际结果和下一步，不得只回复“已完成”“继续处理中”或无证据的成功声明。
最终完成报告仍必须遵守第 23 节，并且应当自包含，不依赖用户回看过程消息才能理解结果。

---

## 9. 飞控文档兼容规则

飞控任务应读取仓库中实际存在的相关文档，例如：

```text
docs/FLIGHT_CONTROL_API.md
docs/HARDWARE.md
docs/PX4_CONFIG.md
docs/ENVIRONMENT.md
docs/CURRENT_STATUS.md
docs/ARCHITECTURE.md
docs/SAFETY.md
docs/ROADMAP.md
```

不得因为文档名称出现在 AGENTS 中就假设文件一定存在。

文档缺失时仍允许不依赖未知实机事实的纯软件工作：

- flight package / interface design
- backend / transport abstraction
- config schema
- fake / mock transport
- unit tests
- state-machine tests
- command validation tests
- coordinate conversion tests

PX4 SITL 只有在仓库已有对应能力或用户当前明确要求时再建立/运行；不得为了“完整”自动引入大型 SITL 工具链。

文档缺失或事实未知时禁止：

- 猜测硬件接线、真实 UART/USB 设备、波特率、PX4 参数或 SYS/COMP ID
- 宣称实机通信已验证
- 自动连接真实 Pixhawk
- ARM、进入 Offboard、起飞、降落或发送真实运动指令
- 修改可能影响实机行为的默认配置

缺失文档只阻止依赖未知事实或会改变实机行为的工作，不应阻止纯软件接口、fake/mock 和单元测试。

---

## 10. AGENTS 不保存具体飞控参数

AGENTS 不长期硬编码：

```text
UART device
baud
TELEM port
SYS ID / COMP ID
PX4 parameter values
battery calibration
```

这些事实来自：

```text
docs/HARDWARE.md
docs/PX4_CONFIG.md
docs/ENVIRONMENT.md
configs/flight/*
```

如果相关事实未知，不得自行猜默认值。

当前 FlightController 正式通信 backend 为 `pymavlink`。

除非用户明确要求重新评估：

- 不引入 MAVSDK。
- 不把 FlightController 改写为 MAVSDK。
- 不无理由替换已确认的 pymavlink 通信链。

具体版本由 `docs/ENVIRONMENT.md` 维护。

---

## 11. 可选依赖与环境隔离

`pymavlink` 是 `flight` 专用依赖，不得成为 `person_search` 或 `traffic` 的强制依赖。

必须保证：

```text
未安装 pymavlink 时
person_search 独立测试仍能收集和运行

未安装 pymavlink 时
traffic 独立测试仍能收集和运行
```

如果整仓集成测试确实需要 flight extra，应通过明确测试分组处理，不得污染 Person / Traffic 独立测试。

禁止：

```text
uav_tracking 顶层 eager import flight backend
person_search import pymavlink
traffic import pymavlink
mission import pymavlink
```

`pymavlink` 只由 `flight` 内具体 backend/transport 使用。FlightController 核心逻辑应通过明确 backend interface、dependency injection 和 fake/mock backend 保持可测试。

不得为了安装飞控依赖无理由升级：

```text
NumPy
protobuf
CUDA
PyTorch
ONNX Runtime
TensorRT
OpenCV
其他现有视觉核心依赖
```

飞控依赖应优先使用与真实仓库 packaging 匹配的独立 requirements、可选 dependency group 或 Jetson-specific dependency file；不得先为 flight 重构整个 packaging。

PC Benchmark 与 Jetson Runtime 是不同环境。禁止默认 `pip install -U ...` 或 `sudo pip install ...`。

---

## 12. Python 版本规则

Jetson Python 事实由 `docs/ENVIRONMENT.md` 维护。

全仓库 Python 要求必须检查真实：

```text
pyproject.toml
setup.cfg
setup.py
README
CI config
```

检查前不得自行声称仓库要求 Python 3.10+，也不得静默修改全局 Python requires。

若 Jetson 与仓库声明冲突，应报告为部署兼容问题并先设计兼容方案。

---

## 13. FlightController 语义硬边界

公开方法名称以 `docs/FLIGHT_CONTROL_API.md` 为准。AGENTS 只约束语义不能混淆。

### connect

```text
建立通信
不 ARM
不进入 Offboard
不自动起飞
```

### arm

```text
正常请求 ARM
不自动起飞
常规流程不得 Force Arm
```

### start_offboard

```text
进入 Offboard 生命周期
建立/维持持续 sender
不等于 takeoff
```

### set_velocity

```text
更新高层期望运动
由 flight 内 sender 持续发送
```

坐标、单位和方向以正式 API 文档为准。

### stop

```text
停止运动意图 / 归零 setpoint
不 DISARM
不 LAND
不等于退出 Offboard
```

### stop_offboard

```text
主动退出 Offboard 生命周期
不等于 DISARM
不等于 Kill
```

fallback 以正式 API / Safety 配置为准。

### land

```text
请求正常受控着陆
不等于立即 DISARM
```

### disarm

```text
解除武装
```

正常业务流程只应在确认安全地面状态或已安全着陆后使用。

### close / disconnect

AGENTS 不规定公开方法必须叫 `close()` 还是 `disconnect()`；命名以 `FLIGHT_CONTROL_API.md` 为准。

任何释放通信或后台资源的方法都必须：

```text
不隐式 LAND
不隐式 DISARM
不隐式 Kill
```

当飞行器仍处于：

```text
ARMED
Offboard active
airborne
```

正常关闭必须拒绝并返回明确错误，除非正式 API 文档定义了经过验证的安全关闭流程。

禁止在仍飞行时直接停止 sender、关闭连接，然后报告“安全关闭成功”。

---

## 14. MAVLink 命令结果

所有会改变飞行器状态的方法必须返回明确结果或抛出可识别异常，不能只通过日志表示成功。

必须处理：

```text
timeout
COMMAND_ACK rejected
ACK missing
communication loss
mode transition failure
flight state not allowed
```

关键原则：

```text
ACK ACCEPTED != state transition completed
```

关键操作还必须通过后续飞行状态确认。

---

## 15. Offboard sender 与 Watchdog

Offboard sender 必须与视觉 FPS 解耦。

禁止：

```text
YOLO 每处理一帧 -> 才发送一次 setpoint
```

sender 属于 `flight`，不属于 Person、Traffic 或 Mission。

具体发送频率、pre-stream、command timeout 和 fallback 由正式 API / flight config 管理，不在 AGENTS 硬编码。

Command watchdog 只处理：

```text
上层算法不再刷新命令
但 MAVLink 链路和 sender 仍然可用
```

此时可以：

```text
desired command -> zero
sender continues
```

watchdog 归零只适用于链路仍可发送 setpoint。

如果 sender 无法发送、串口写失败、heartbeat/connection 已失效或 MAVLink 链路中断：

- 立即把 connection/control state 标记为异常。
- 不得声称 `stop()` 已成功送达飞控。
- 不得声称无人机已经停止。
- 向 Mission / caller 暴露明确 FlightControlError。
- 记录必要故障上下文。
- 不得通过 Python 绕过 PX4 failsafe。
- 最终真实飞行行为由已经配置并验证的 PX4 failsafe 决定。

若对应 failsafe 尚未验证，必须明确标记为未验证，不得猜测最终动作。

---

## 16. 实机操作授权

默认测试目标：

```text
unit
fake backend
mock backend
```

SITL 仅在已配置或用户明确要求时使用。

除非用户对当前任务明确授权，否则 Agent 不得：

- 打开真实 UART/USB 飞控设备
- 自动连接真实 Pixhawk
- 发送 ARM / DISARM
- 进入 Offboard
- 起飞或降落
- 发送真实速度、位置、姿态或 yaw 指令
- 修改 PX4 参数

真实设备连接必须由显式运行路径触发。

禁止在以下阶段自动连接飞控：

```text
module import
package import
object construction
pytest collection
test discovery
```

禁止自动 ARM 和自动起飞。

---

## 17. 实机安全硬约束

始终禁止：

- 常规流程 Force Arm。
- 绕过 PX4 Preflight Check。
- 关闭 EKF、GPS、姿态或关键传感器检查来强行测试。
- 视觉算法直接输出 Motor PWM。

真实电机台架测试必须同时满足：

```text
获得本次测试明确授权
已拆除全部螺旋桨
目标飞控已确认
通信配置来自已验证文档/配置
已准备人工终止方式
```

螺旋桨状态未知时不得建议电机测试。

必须区分：

```text
stop()
stop_offboard()
land()
disarm()
RC Kill
```

RC Kill 是极端失控下的独立最后手段，不是普通 Mission API。

带桨 Autonomous / Offboard 实飞前必须满足 `SAFETY.md` 对 RC takeover、Kill Switch、position/velocity estimation 和 failsafe 的要求。安全条件未知时不得把真实自主飞行视为可执行测试。

---

## 18. 测试隔离

测试必须覆盖正常路径、边界条件、错误配置、超时和依赖缺失。

必须验证：

- `person_search` 不加载 `traffic` 或 flight backend。
- `traffic` 不加载 Person ReID / TargetManager 或 flight backend。
- `flight` 不加载 YOLO / OpenCV detection / Tracker / ReID。
- `mission` 不直接加载 pymavlink backend。
- 未安装 pymavlink 时，Person 和 Traffic 独立测试仍能收集和运行。

如果整仓测试需要 flight dependency，必须明确分组。

普通 unit test 不得：

```text
打开真实串口
连接真实 Pixhawk
ARM
驱动电机
修改 PX4 参数
```

硬件测试必须显式分类、显式执行。不要只为文档完整而提前创建 pytest marker。

---

## 19. Person 回归保护

修改以下内容时：

```text
package __init__
common types
dependency declaration
packaging
logging
config loader
```

必须检查是否：

- 导致 Person import 失败。
- 把 pymavlink 变成 Person 强制依赖。
- 改变 Person 核心依赖版本。
- 破坏已有 Benchmark 入口或输出。

环境允许时执行最小 Person 回归；无法执行时明确标记“未验证”，不得无证据声称 Person Pipeline 未受影响。

---

## 20. 科学评估

没有 Ground Truth 时，禁止声称：

```text
IDSW
IDF1
HOTA
MOTA
```

可以报告真实测量的 FPS、processing time、track lifespan、unique track IDs、CPU/GPU usage，但必须说明指标含义。

人物任务必须区分 Detection、Tracking、Independent ReID、Target Search。

Traffic 必须使用适合交通统计的验证指标，不得用人物 MOT 指标代替 Counting Accuracy。

---

## 21. 日志与错误边界

日志必须可区分：

```text
[PERSON]
[TRAFFIC]
[MISSION]
[FLIGHT]
```

禁止高频循环无节制 `print()`。高频 sender 等使用 debug、rate limiting 或 event-based log。

错误逐层转换：

```text
serial / pymavlink error
        |
        v
flight backend error
        |
        v
FlightControlError
        |
        v
Mission / caller safe policy
```

Mission 不判断 errno、裸 MAV_RESULT 或 serial driver 细节；Flight 必须保留足够诊断信息。

---

## 22. 文档职责

不要把所有事实塞进 AGENTS。

```text
AGENTS.md
    Agent 行为规范、架构硬边界、依赖隔离、实机授权规则

docs/PROJECT_OVERVIEW.md
    项目目标与业务范围

docs/ARCHITECTURE.md
    模块职责与依赖方向

docs/FLIGHT_CONTROL_API.md
    FlightController API 与语义

docs/HARDWARE.md
    硬件连接、供电和设备事实

docs/PX4_CONFIG.md
    PX4 / MAVLink 参数和验证状态

docs/ENVIRONMENT.md
    PC / Jetson 软件环境与依赖

docs/CURRENT_STATUS.md
    当前阶段、完成项、已验证项和限制

docs/SAFETY.md
    实机与软件安全策略

docs/ROADMAP.md
    开发阶段与验收顺序
```

不存在的文件或事实不得自行补全。

---

## 23. 完成报告

每次完成任务使用：

```text
任务所属模块：
common / person_search / traffic / mission / flight

完成内容：
- ...

修改文件：
- ...

新增文件：
- ...

测试：
- ...

验证结果：
- ...

未完成：
- ...

下一步：
- ...
- 是否需要用户操作/准备：否 / 是（说明）

是否影响其他 Pipeline：
否 / 是（说明）
```

涉及真实飞控时还必须报告：

```text
实机操作：
- 是否连接真实飞控
- 是否 ARM / DISARM
- 是否进入 Offboard
- 是否发送运动命令
- 是否驱动电机
- 是否拆桨
- 使用的配置来源
```

---

## 24. 停止规则

完成当前用户要求后立即停止。

禁止：

```text
FlightController 完成 -> 顺手实现人物跟随
Person Benchmark 完成 -> 顺手实现 Traffic
Traffic 完成 -> 顺手接入 Flight
Mission 接口完成 -> 顺手带桨实飞
```

等待用户明确提出下一任务。

---

## 25. 最终判断原则

不确定代码归属时先判断：

```text
通用基础设施？
人物搜索？
交通分析？
任务决策？
飞控执行？
```

长期关系：

```text
Vision produces observations.
Mission decides WHAT the aircraft should do.
FlightController decides HOW to express the flight intent.
PX4 stabilizes and controls the aircraft.
```

优先：

```text
职责清晰
依赖单向
接口明确
可独立测试
安全默认
```

不要为了表面复用制造职责混乱。
