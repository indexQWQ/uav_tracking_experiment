# FLIGHT_CONTROL_API.md

> 审计状态：**AUDITED**  
> 审计日期：2026-08-09  
> 平台：Jetson Nano + Pixhawk 6C Mini + PX4 1.17.0

本文档定义 `FlightController` 的公开接口、行为语义、安全边界和第一版实现约束。

状态标签：

- `[VERIFIED]`：实机已经验证
- `[OBSERVED]`：实际观察到但未完整验收
- `[DESIGN]`：已经确定的项目设计
- `[PROPOSED]`：候选默认值，尚未实飞验证
- `[REVIEW REQUIRED]`：需要后续安全决策
- `[UNKNOWN]`：当前未知
- `[NOT FLIGHT VERIFIED]`：可以实现，但尚未完成真实飞行验收

> 本文档定义的是接口契约，不代表真实仓库已经完成实现。Coding Agent 开始工作前必须先搜索现有代码。

---

## 1. 架构边界

```text
Vision / Tracking / ReID / Obstacle Avoidance
                    |
                    v
              MissionManager
                    |
                    v
            FlightController
                    |
                    v
               pymavlink
                    |
                    v
                MAVLink
                    |
                    v
              PX4 / Pixhawk
```

`FlightController` 是任务层进入飞控的唯一正式入口。

它负责：

```text
connection lifecycle
telemetry/state abstraction
normal ARM / DISARM
Offboard lifecycle
velocity commands
takeoff / land abstraction
command watchdog
MAVLink abstraction
```

它不负责 YOLO、Tracker、ReID、bbox/person ID、交通分析、障碍物检测业务逻辑或普通业务层 raw Motor PWM。

---

## 2. 已验证底层能力

```text
[VERIFIED]
Jetson <-> Pixhawk UART
pymavlink <-> PX4 MAVLink
Heartbeat
Telemetry
Normal ARM
Normal DISARM
OFFBOARD
OFFBOARD + ARM
4-motor bench response
```

因此后续不再以重复 heartbeat / ARM / Offboard demo 为主要任务。

---

## 3. Backend

```text
[DESIGN]
backend = pymavlink
```

当前环境：

```text
[VERIFIED]
Python      = 3.10.12
pymavlink   = 2.4.49
device      = tcp:127.0.0.1:5760
target SYS  = 1
target COMP = 1
```

`device` 字段是 pymavlink connection string。`mavlink-routerd` 是
`/dev/ttyTHS1 @ 921600` 的唯一目标拥有者；FlightController 不再默认直接打开 UART。
该 TCP 路径已通过真实 PX4 heartbeat 只读验证。2026-08-09 已安装正式 router 配置文件，
验证文件配置前台启动、systemd 启动/enable，并确认 Jetson 重启后 QGC 自动恢复与本地
Python 再次收到 SYS/COMP `1/1` 的 PX4 heartbeat。

当前不使用 MAVSDK。Mission / Vision 层不得直接依赖 pymavlink message。

---

## 4. 第一版公开 API

```python
connect()
is_connected()
get_state()

arm()
disarm()

takeoff(height)
land()

start_offboard()
stop_offboard()

set_velocity(
    forward,
    right,
    up,
    yaw_rate,
)

stop()
close()
```

第一版**不提供普通业务层 `kill()`**。紧急停机由独立 RC 安全链路负责。

---

## 5. connect()

建议：

```python
connect(timeout: float = 10.0) -> None
```

`10 s` 为 `[PROPOSED]` 默认值。

流程：

```text
open local router TCP connection
 -> wait target heartbeat
 -> confirm SYS=1 / COMP=1
 -> initialize state cache
 -> start receiver if required
```

失败时必须明确报错，不 ARM、不进入 Offboard、不留下半连接状态。

每次新连接开始和正常关闭都必须重建干净的 FlightState。禁止跨连接沿用旧的 ARM/Offboard、GPS、位置/速度 validity、本地位置/速度、高度或电池缓存；新连接必须等待新的目标遥测重新建立状态。

---

## 6. is_connected()

```python
is_connected() -> bool
```

不能只判断：

```python
self.connection is not None
```

应依据目标飞控最近一次有效 heartbeat 的时间。

```text
[PROPOSED]
heartbeat_timeout_s = 3.0
```

---

## 7. get_state()

```python
get_state() -> FlightState
```

建议至少包含：

```python
connected: bool
armed: bool
mode: str
offboard_active: bool

roll_deg: float | None
pitch_deg: float | None
yaw_deg: float | None

battery_voltage: float | None
battery_current_a: float | None
battery_remaining: float | None
battery_timestamp: float | None

gps_fix_type: int | None
satellites_visible: int | None

local_position_north_m: float | None
local_position_east_m: float | None
local_velocity_north_m_s: float | None
local_velocity_east_m_s: float | None
local_velocity_down_m_s: float | None

position_valid: bool
velocity_valid: bool
horizontal_velocity_valid: bool
vertical_velocity_valid: bool
vertical_position_valid: bool
landed: bool | None
relative_altitude_m: float | None

timestamp: float
estimator_timestamp: float | None
```

业务层不得自己 `recv_match()`。

本地位置与速度数值来自 `LOCAL_POSITION_NED`：north/east/down 均保持 NED 语义和 SI 单位。数值存在只表示收到遥测，不表示 estimator 有效。

`position_valid` 表示水平位置估计有效；`horizontal_velocity_valid` / `vertical_velocity_valid` 分别表示水平/垂直速度有效；兼容字段 `velocity_valid` 仅在两者都有效时为真；`vertical_position_valid` 单独表示垂直位置估计有效。这些字段必须根据真实 estimator 状态判断，不能因为收到 GPS 或 `LOCAL_POSITION_NED` 消息就直接置真。

`relative_altitude_m` 来自 `LOCAL_POSITION_NED.z` 的符号转换：NED 的 `z` 向下为正，公开状态按向上为正，因此 `relative_altitude_m = -z`。它相对本地估计器原点，不是地形 AGL，也不保证等于相对 HOME 高度；正常 takeoff 仅使用同一估计原点下的高度差。

`estimator_timestamp` 只在收到新的 `ESTIMATOR_STATUS` 时更新，不能用一般遥测或 heartbeat 的 `timestamp` 代替。ARMED 平移控制除要求对应轴 validity 为真外，还要求 estimator 状态未超过配置的 freshness 阈值。

`battery_voltage`、`battery_current_a` 和 `battery_remaining` 当前由 `SYS_STATUS` 归一化：电压从 mV 转为 V，电流从 10 mA 转为 A，MAVLink 无效哨兵值转为 `None`。`battery_remaining` 直接采用 PX4 已计算并发送的百分比，FlightController 不按电压自行重算。`battery_timestamp` 只在收到新的电池状态消息时更新；调用方可用 `battery_age_s()` / `is_battery_fresh()` 区分“有历史值”和“当前数据仍新鲜”。

---

## 8. arm()

```python
arm(timeout: float = 8.0) -> None
```

`8 s` 为 `[PROPOSED]`。

必须：

```text
发送 normal ARM
 -> 等待 COMMAND_ACK
 -> 继续确认 HEARTBEAT armed flag == true
```

`ACK=ACCEPTED` 不等于最终 ARM 已完成。

禁止 Force Arm 或关闭 PX4 Arming Check。

---

## 9. disarm()

```python
disarm(timeout: float = 8.0) -> None
```

成功条件：

```text
HEARTBEAT armed == false
```

当前软件安全门：

```text
[DESIGN]
如果已经 disarmed：
    no-op

如果仍 armed：
    只有 landed == true 才发送 normal DISARM

landed == false / unknown：
    reject with InvalidFlightStateError
```

必须区分：

```text
stop()          != disarm()
land()          != disarm()
stop_offboard() != disarm()
```

`disarm()` 不是普通空中停止功能。

---

## 10. takeoff(height)

```python
takeoff(height: float, timeout: float) -> None
```

当前实现状态：

```text
[VERIFIED - SOFTWARE]
height and timeout must be explicit positive finite values
requires connected + armed + landed=True
rejects active Offboard lifecycle
requires relative_altitude_m telemetry at the takeoff baseline
requires vertical_position_valid=True
ACK accepted != target reached
success requires landed=False and altitude delta >= height
```

安全门：

```text
[NOT FLIGHT VERIFIED]
PymavlinkBackend real takeoff send is disabled
relative-height command framing is not yet verified

[VERIFIED - READ ONLY]
LOCAL_POSITION_NED.z is mapped to relative_altitude_m=-z
```

本轮已经确定：

```text
[DESIGN]
height = 相对本次起飞点向上的目标高度
unit   = m
```

例如：

```python
takeoff(1.5)
```

表示请求正常起飞到相对起飞点约 1.5 m，而不是绝对海拔。

实现原则：

```text
优先使用 PX4 正常 Takeoff 行为
不得在 takeoff() 中直接做 raw motor thrust 控制
```

当前：

```text
GPS fix = 0
No Optical Flow
No VIO
No External Vision
```

因此：

```text
[NOT FLIGHT VERIFIED]
Autonomous takeoff
```

---

## 11. land()

```python
land(timeout: float) -> None
```

当前实现状态：

```text
[VERIFIED - SOFTWARE]
timeout must be an explicit positive finite value
already landed -> no-op
requires known landed=False while armed
Offboard active -> confirm zero command before normal LAND
ACK accepted != landed
success requires landed=True
application sends no DISARM
```

PX4 可能依据自身 `COM_DISARM_LAND` 在落地后自动解除武装；这不等于
`FlightController.land()` 主动发送 DISARM。

语义：

```text
[DESIGN]
请求 PX4 正常受控降落
```

不是 `thrust = 0`，也不是 immediate disarm。

当前自动降落：

```text
[NOT FLIGHT VERIFIED]
```

---

## 12. PX4 Offboard 官方行为基线

PX4 1.17 官方要求：

```text
外部控制器必须持续提供 Offboard proof-of-life / setpoint

发送频率：
> 2 Hz

进入/在 Offboard 中解锁前：
必须已经持续发送超过 1 秒

如果 stream 低于要求：
PX4 在 COM_OF_LOSS_T 后退出 Offboard
并执行 COM_OBL_RC_ACT 指定动作
```

当前实机：

```text
[VERIFIED]
COM_OF_LOSS_T  = 1.0 s
COM_OBL_RC_ACT = Position
```

该 fallback 的真实飞行效果：

```text
[NOT FLIGHT VERIFIED]
```

因为当前没有有效水平位置估计。

---

## 13. start_offboard()

建议：

```python
start_offboard(timeout: float = 5.0) -> None
```

当前 F1-7 实现使用安全零速度命令进行 pre-stream，并在方法返回后由
`flight` 内独立线程继续发送。上层速度更新和 command watchdog 属于后续阶段。
`timeout` 覆盖 pre-stream、模式 ACK 和最终状态确认，因此必须大于配置的
`offboard.prestream_s`。

流程：

```text
ensure safe initial desired command
 -> start sender
 -> pre-stream > 1 s
 -> request OFFBOARD
 -> confirm PX4 main_mode == 6
 -> offboard_active = true
```

失败语义：

```text
pre-stream / request rejected before entry:
    stop sender

COMMAND_ACK timeout or ACK 后状态确认 timeout:
    transition outcome may be uncertain
    keep sender active
    raise OffboardStartError
```

当前：

```text
[VERIFIED]
PX4 main_mode = 6 -> OFFBOARD
```

曾观察：

```text
[OBSERVED]
mavutil.mode_string_v10() 对 PX4 OFFBOARD 返回 UNKNOWN
```

因此不能只依赖该字符串。

候选：

```text
[PROPOSED]
prestream_s = 1.5
```

---

## 14. stop_offboard()

```python
stop_offboard(timeout: float = 5.0) -> None
```

`stop_offboard()`：

```text
[DESIGN]
主动、安全退出 FlightController 的 Offboard 生命周期
```

它不是 `stop()`、`land()`、`disarm()` 或 Kill。

### fallback 设计

本轮已经确定：

```text
[DESIGN]
不在代码中永久写死 Position / Stabilized / Land。
fallback 必须由安全配置显式指定。
```

当前：

```text
[SELECTED SOFTWARE POLICY]
offboard.exit_mode = POSCTL
```

该选择只定义正常、主动的 `stop_offboard()`，不定义 MAVLink/Offboard 链路意外丢失时的 PX4 failsafe。POSCTL 尚未实机验证，因此退出前必须满足：

```text
position_valid = true
horizontal_velocity_valid = true
vertical_position_valid = true
vertical_velocity_valid = true
estimator.max_status_age_s is configured
estimator status is fresh
```

任一条件不满足时，`stop_offboard()` 必须在发送模式请求前明确拒绝，并继续维持 sender；不得假设 PX4 会接受 POSCTL，也不得静默降级为 Stabilized/Land/Return。

### 正确退出顺序

不能先停 sender 再切模式。

必须：

```text
sender remains active
 -> request configured fallback mode
 -> confirm mode transition
 -> offboard_active = false
 -> stop Offboard sender
```

如果当前状态已经确认不在 Offboard，则只清理残留 sender，不发送模式命令。

如果模式切换失败：

```text
[DESIGN]
不得静默停止 sender
必须明确报错
```

如果仍 ARMED/airborne 且没有配置安全 fallback：

```text
stop_offboard() 应拒绝执行
```

不得自己猜模式。

---

## 15. set_velocity() 最终语义

```python
set_velocity(
    forward: float,
    right: float,
    up: float,
    yaw_rate: float = 0.0,
) -> None
```

当前实现状态：

```text
[VERIFIED - SOFTWARE]
finite-number validation
connected + Offboard-active state gate
configured application-limit rejection without clamping
desired-command update only
sender performs continuous delivery
ARMED translation requires axis-specific estimator validity
ARMED translation requires fresh ESTIMATOR_STATUS telemetry
```

Estimator 门禁：

```text
DISARMED:
  允许通过其他安全门的受限非零命令，用于拆桨台架验证。

ARMED + forward/right 非零:
  requires horizontal_velocity_valid=True

ARMED + up 非零:
  requires vertical_velocity_valid=True

ARMED + any translation:
  requires estimator.max_status_age_s configured
  requires estimator_timestamp age <= max_status_age_s

zero command / stop():
  不被 estimator invalid 阻止

yaw_rate only:
  不要求水平或垂直速度 validity
```

门禁拒绝使用 `InvalidFlightStateError`，不得把无效 estimator 静默转换成零、也不得发送后再只记录警告。

限值语义：

```text
abs(forward)  <= max_forward_m_s
abs(right)    <= max_right_m_s
up >= 0       <= max_up_m_s
abs(up < 0)   <= max_down_m_s
abs(yaw_rate) <= max_yaw_rate_rad_s
```

正式配置已选择首轮保守应用层限值：

```text
max_forward_m_s      = 0.5
max_right_m_s        = 0.5
max_up_m_s           = 0.3
max_down_m_s         = 0.3
max_yaw_rate_rad_s   = 0.5
```

这些值只限制 FlightController，不修改 PX4 `MPC_*` 最大值。超限继续抛出 `InvalidCommandError`，不执行 clamp。

本轮已经确定：

```text
[DESIGN]
BODY-RELATIVE velocity
```

即：

```text
forward > 0 : 相对当前机头向前
right   > 0 : 相对机体向右
up      > 0 : 向上
```

无人机改变航向后，`forward` 也跟随新的机头方向。

---

## 16. MAVLink velocity 映射

PX4 1.17 对多旋翼 `SET_POSITION_TARGET_LOCAL_NED` 明确支持：

```text
MAV_FRAME_LOCAL_NED
MAV_FRAME_BODY_NED
```

本项目使用：

```text
[DESIGN]
MAV_FRAME_BODY_NED
```

用于 body-relative velocity。

velocity body frame：

```text
X = Forward
Y = Right
Z = Down
```

因此：

```text
vx =  forward
vy =  right
vz = -up
```

NED、frame、type_mask 全部隐藏在 backend 内。

注意：MAVLink 通用规范已经把 `MAV_FRAME_BODY_NED` 标注为由 `MAV_FRAME_BODY_FRD` 取代；但 PX4 1.17 的 Offboard 文档对 `SET_POSITION_TARGET_LOCAL_NED` 当前明确列出的支持 frame 仍包括 `MAV_FRAME_BODY_NED`。第一版按 PX4 1.17 已确认支持行为实现，不得仅凭通用枚举弃用标记擅自替换。

---

## 17. yaw_rate 最终语义

本轮已经确定：

```text
[DESIGN]
unit = rad/s
```

正方向：

```text
yaw_rate > 0
= 向右偏航
= 从无人机上方往下看顺时针
```

全项目禁止混用 `deg/s` 与 `rad/s`。

---

## 18. set_velocity() 不直接只发一包

`set_velocity()`：

```text
[DESIGN]
只更新 desired command
```

不是只发送一个 MAVLink packet。

持续发送由 FlightController 内部 sender 完成，使 Offboard stream 与视觉 FPS 解耦。

---

## 19. Background Offboard Sender

当前实现状态：

```text
[VERIFIED - SOFTWARE]
internal OffboardSender
configured send_rate_hz
immutable desired-command snapshot
thread-safe atomic command replacement
independent start / stop lifecycle
latched asynchronous send error
```

F1-8 只建立内部 sender 基础设施。公开 `set_velocity()`、速度限制和 command
watchdog 分别由后续阶段接入；在它们完成前，`start_offboard()` 仍以零速度命令启动。

PX4 官方最低要求：

```text
> 2 Hz
```

项目候选默认：

```text
[PROPOSED]
send_rate_hz = 20
```

20 Hz 不是 PX4 强制值，必须配置化。

---

## 20. Command Watchdog

当前实现状态：

```text
[VERIFIED - SOFTWARE]
command refresh timestamp uses an injected monotonic clock
stale non-zero desired command -> zero
sender continues at configured rate
last successful backend write tracked separately
failed zero write -> latched sender error, not reported as delivered
```

F1-9 watchdog 已在内部 sender 落地。公开命令更新由后续 `set_velocity()`
接入；watchdog 不发送 ARM、DISARM、LAND 或模式切换命令。

用途：

```text
上层算法停止刷新命令
但 FlightController/sender 仍然活着
```

候选：

```text
[PROPOSED]
command_timeout_s = 0.5
```

超时：

```text
forward  -> 0
right    -> 0
up       -> 0
yaw_rate -> 0

sender continues
Offboard remains active
```

必须区分：

```text
Mission command stale
 -> FlightController watchdog
 -> zero command

FlightController / Jetson / sender dies
 -> Offboard stream stops
 -> PX4 COM_OF_LOSS_T
 -> PX4 Offboard-loss action
```

watchdog 不执行 DISARM/Kill。

---

## 21. stop()

```python
stop() -> None
```

当前实现状态：

```text
[VERIFIED - SOFTWARE]
desired command -> immutable zero command
wait for this command revision to be successfully written
confirmation budget = offboard.command_timeout_s
Offboard sender continues
ARM / mode / connection state unchanged
write failure or confirmation timeout -> FlightControlError
```

语义：

```text
[DESIGN]
将期望速度和 yaw_rate 归零
仍保持 Offboard 生命周期
```

它不 DISARM、不 LAND、不 close()、不退出 Offboard。

实际零速度能否形成稳定悬停，仍取决于 PX4 是否具有该控制所需的有效估计。

---

## 22. 输入检查与限幅

公开 API 必须拒绝：

```text
NaN
inf
None
错误类型
```

本轮已经确定：

```text
[DESIGN]
超过 FlightController 软件限制
-> REJECT + explicit error
```

不 silent clamp。

具体应用层速度限制：

```text
[REVIEW REQUIRED]
尚未冻结
```

不得直接把 PX4 的：

```text
MPC_XY_VEL_MAX = 12
MPC_Z_VEL_MAX_UP = 3
MPC_Z_VEL_MAX_DN = 1.5
```

当成项目应用层允许速度。

---

## 23. close()

```python
close() -> None
```

正常职责：停止后台 worker、释放连接、清理资源。

但：

```text
close() != disarm()
close() != kill()
```

为了避免空中静默切断 sender：

```text
[DESIGN]
明确调用 close() 时如果仍 ARMED，
正常 close() 应拒绝并抛出 InvalidFlightStateError，
而不是直接关闭 sender/connection。
```

程序崩溃或 Jetson 掉电属于异常，由 PX4 failsafe 处理。

---

## 24. 状态模型

推荐：

```python
connection_state: ConnectionState
armed: bool
offboard_active: bool
mode: str
```

不要把 `CONNECTED / ARMED / OFFBOARD` 强行设计成单一互斥 enum，因为 `ARMED + OFFBOARD` 可以同时存在。

---

## 25. COMMAND_ACK

```text
ACK ACCEPTED != state transition completed
```

关键动作必须二次确认：

```text
ARM      -> heartbeat armed
DISARM   -> heartbeat disarmed
OFFBOARD -> main_mode == 6
LAND     -> subsequent flight/land state
```

---

## 26. Heartbeat 来源过滤

当前主飞控：

```text
[VERIFIED]
SYS=1
COMP=1
```

状态确认必须过滤来源。

---

## 27. Telemetry

FlightController 统一维护最新状态。

可按需要使用：

```text
HEARTBEAT
ATTITUDE
SYS_STATUS / BATTERY_STATUS
GPS_RAW_INT
LOCAL_POSITION_NED
ESTIMATOR_STATUS / relevant validity data
EXTENDED_SYS_STATE
```

具体消息集合属于内部实现细节。

`LOCAL_POSITION_NED` 只提供数值，不负责证明估计有效；有效性仍来自 `ESTIMATOR_STATUS` 或等价的 PX4 validity 数据。

MissionManager 不直接读取 pymavlink 消息。

---

## 28. 定位有效性

当前：

```text
[VERIFIED]
GPS fix = 0
satellites_used = 0

No Optical Flow
No VIO
No External Vision Position
```

因此：

```text
[NOT FLIGHT VERIFIED]
horizontal velocity flight
horizontal position flight
Position hold
autonomous takeoff
autonomous landing
```

不能通过 Force Arm、关闭 EKF/GPS/position checks 绕过。

---

## 29. Attitude 台架测试 != 正式 Velocity API

此前 `SET_ATTITUDE_TARGET` 已用于拆桨台架链路验证。

它证明：

```text
Jetson -> PX4 -> actuator chain works
```

但正式普通业务接口仍采用：

```text
set_velocity(...)
```

不把 raw attitude/thrust 暴露给视觉层。

---

## 30. Emergency / Kill

紧急安全分三层。

### 软件停止

```text
stop()
```

只停止运动意图。

### 人工接管

异常时通过 RC 切换模式并人工接管。

具体 RC safety 配置由 `PX4_CONFIG.md` / `SAFETY.md` 决定。

### RC Kill Switch

严重失控、继续飞行比坠落更危险时，使用 RC Kill Switch 作为最后手段。

当前：

```text
[VERIFIED 2026-08-08]
RC_MAP_KILL_SW = 6
```

Microzone 6C-MINI 的 CH6 已映射为独立 Kill Switch，并已在四桨拆除、4S 动力供电下完成电机级验证：正常 ARM 后 CH6 高位使四电机立即全部停止，PX4 Flight Termination 与 `armed=False` 已确认。

因此：

```text
[SAFETY REQUIREMENT]
任何带桨 Autonomous / Offboard 实飞前，
实体 RC Kill Switch 必须保持可用；本机映射和拆桨验证已完成。
```

Kill 链路不得依赖 Jetson、Wi-Fi 或 QGroundControl。

第一版 FlightController 不提供普通公开 `kill()`，避免 Mission/视觉算法轻易触发立即停电机。

---

## 31. RC Override

当前：

```text
[VERIFIED PARAMETER 2026-08-08]
COM_RC_OVERRIDE = 3
```

参数已开启 Auto 与 Offboard stick override，但已解锁接管行为尚未验证。拆桨、`armed=False` 的零速度 Offboard 测试中，CH1 约 1501 -> 1999 未触发退出；该结果不能外推到已解锁状态。

因此：

```text
[REVIEW REQUIRED]
在遥控器恢复供电、CH6 Kill 可用和单独授权条件下，
拆桨验证已解锁 Offboard stick override。
```

不能写成“猛推摇杆一定自动退出 Offboard”。

---

## 32. 五种操作必须分开

```text
stop()
    归零运动命令，仍在 Offboard

stop_offboard()
    主动切到配置的安全 fallback

land()
    正常受控降落

disarm()
    解除武装

RC Kill
    极端紧急，立即停电机
```

---

## 33. Config

建议：

```yaml
connection:
  device: tcp:127.0.0.1:5760
  # Schema compatibility; ignored by the TCP transport.
  baud: 921600
  system_id: 1
  component_id: 1
  heartbeat_timeout_s: 3.0

router:
  uart_device: /dev/ttyTHS1
  qgroundcontrol_address: 192.168.3.25
  qgroundcontrol_port: 14550
  flow_control: false

deployment:
  ssh_address: 192.168.3.67
  ssh_user: jetson

offboard:
  send_rate_hz: 20
  prestream_s: 1.5
  command_timeout_s: 0.5
  exit_mode: POSCTL

estimator:
  max_status_age_s: 2.5

limits:
  max_forward_m_s: 0.5
  max_right_m_s: 0.5
  max_up_m_s: 0.3
  max_down_m_s: 0.3
  max_yaw_rate_rad_s: 0.5
```

分类：

```text
device=tcp:127.0.0.1:5760 / SYS / COMP
    [VERIFIED READ-ONLY PATH]

baud=921600
    [VERIFIED ROUTER UART]

router.*
    [JETSON DEPLOYMENT CONFIG / VALIDATED SOFTWARE]

deployment.*
    [EXTERNAL SSH METADATA / DOES NOT AFFECT FLIGHT CONTROL]

heartbeat_timeout_s=3.0
send_rate_hz=20
prestream_s=1.5
command_timeout_s=0.5
    [PROPOSED]

application velocity limits
exit_mode=POSCTL
    [SELECTED SOFTWARE POLICY]

estimator.max_status_age_s
    [SELECTED SOFTWARE POLICY / READ-ONLY HARDWARE SAMPLED]
```

`configs/flight/jetson_pixhawk6c.yaml` 是 Flight endpoint 与 router 部署值的唯一修改入口。
`scripts/configure_mavlink_router.py` 从 `connection.device` 提取 TCP server port，从
`connection.baud` 取得 UART baud，并结合 `router.*` 生成/应用 Jetson `main.conf`。
`deployment.*` 只形成 Windows 使用的 SSH 目标，不写入 router 配置，也不参与飞行控制。
2026-08-09 根目录 `reload_mavlink_config.sh` 已在 Jetson 完成首次 DISARMED 安全应用验收；
它会重启通信服务，因此只允许在 FlightController 任务停止且飞控保持 DISARMED 时运行。
完整操作流程见 `MAVLINK_ROUTER_CONFIG.md`。router 部署字段不参与 ARM、Offboard 或
运动控制决策。

2026-08-08 只读实机采样得到 29 个 `ESTIMATOR_STATUS`，周期中位数约 `0.9998 s`、最大约 `1.0024 s`。`2.5 s` 用于容纳正常抖动并在连续漏掉约两次以上状态更新后拒绝 ARMED 平移；对应轴 estimator validity 仍是独立硬条件。

---

## 34. 异常

建议最小异常：

```python
FlightControlError
ConnectionTimeoutError
CommandRejectedError
CommandTimeoutError
OffboardStartError
OffboardExitError
InvalidFlightStateError
InvalidCommandError
```

业务层不直接处理底层 serial exception 或裸 COMMAND_ACK 数值。

`CommandTimeoutError` 用于区分：

```text
COMMAND_ACK timeout
ACK 后最终状态确认 timeout
```

---

## 35. 测试分层

### Level 1 — Unit

```text
input validation
body velocity mapping
up -> -down
yaw_rate sign/unit
limit rejection
watchdog
state logic
```

### Level 2 — Mock Backend

```text
sender frequency
pre-stream lifecycle
ACK + state confirmation
heartbeat filter
stop_offboard ordering
timeout paths
```

### Level 3 — Jetson + Pixhawk

```text
router-owned UART
local router TCP heartbeat / telemetry
QGC + FlightController simultaneous access
normal ARM/DISARM
OFFBOARD mode transitions
```

其中 router TCP heartbeat、双客户端访问、正式配置文件启动与 systemd 重启自恢复均已
分别验证；这些通信验证不能替代状态改变型 FlightController 测试验收。

### Level 4 — 拆桨台架

必须拆掉全部螺旋桨。

```text
actuator response
RC Kill Switch
RC takeover
safe failsafe tests
```

### Level 5 — 低风险实飞

只有在以下条件满足后进行：

```text
valid position/velocity estimate
safety config finalized
RC emergency chain verified
suitable flight environment
```

---

## 36. 第一版禁止自动建议的实机测试

Coding Agent 不得未经明确要求直接建议：

```text
带桨高推力台架
Force Arm
关闭 EKF
关闭 GPS/position checks
高速水平速度实飞
自动起飞实飞
自动降落实飞
人物跟随实飞
避障实飞
带桨 Kill Switch 测试
```

---

## 37. 第一版验收标准

```text
[x] inspect existing repository flight code
[x] connect()
[x] is_connected()
[x] get_state()
[x] normal arm()
[x] normal disarm()
[x] start_offboard()
[x] stop_offboard()
[x] set_velocity()
[x] stop()

[x] body-relative forward/right/up
[x] yaw_rate rad/s, positive right
[x] independent background sender
[x] sender rate configurable
[x] pre-stream satisfies PX4 requirement
[x] command watchdog
[x] reject out-of-range commands
[x] explicit errors
[x] unit tests
[x] mock tests

[x] no MAVSDK
[x] no vision-heavy imports in flight
[x] no raw Motor PWM business API
[x] no general-purpose public software kill
```

`takeoff()` / `land()` 可以实现接口，但真实飞行验收单独进行。

---

## 38. 已冻结的 API 设计

本轮用户已确认：

```text
[DESIGN]

Velocity coordinates:
    body-relative

forward:
    + = vehicle forward

right:
    + = vehicle right

up:
    + = upward

yaw_rate:
    unit = rad/s
    + = yaw right / clockwise viewed from above

Software velocity limit violation:
    reject with explicit error

takeoff(height):
    relative to takeoff point

stop_offboard():
    configured normal exit mode = POSCTL
    requires valid, fresh 3D estimator state
```

---

## 39. 尚未冻结

```text
[PROPOSED]
send_rate_hz = 20
prestream_s = 1.5
command_timeout_s = 0.5
heartbeat_timeout_s = 3.0

[REVIEW REQUIRED]
low-battery action

[SELECTED, NOT FLIGHT VERIFIED]
estimator.max_status_age_s = 2.5
Offboard-loss = 1.0 s -> Position
RC-loss = Return
GCS datalink-loss = disabled
Offboard RC stick override = enabled
```

已选择项不能写成真实空中行为已验证；低电动作在电流/容量、阈值和 Return 前提验证前仍不得冻结。

---

## 40. 官方依据

PX4 v1.17 Offboard：

```text
https://docs.px4.io/v1.17/en/flight_modes/offboard
```

MAVLink Common：

```text
https://mavlink.io/en/messages/common.html
```

据此核验：

```text
Offboard stream > 2 Hz
pre-stream > 1 second
COM_OF_LOSS_T / COM_OBL_RC_ACT
SET_POSITION_TARGET_LOCAL_NED
PX4 v1.17 supported MAV_FRAME_BODY_NED
velocity unit m/s
yaw_rate unit rad/s
body X Forward / Y Right / Z Down
```

---

# 审计结论

`FLIGHT_CONTROL_API.md` 本轮审计完成。

主要修正：

```text
设计值与实机事实分离

冻结：
- body-relative velocity
- yaw_rate rad/s + 正值向右
- 超限 reject
- takeoff 相对高度
- stop_offboard fallback 配置化

修正：
- Offboard 官方 >2 Hz / >1 s 要求
- stop_offboard 先切模式再停 sender
- watchdog 与 PX4 Offboard-loss 分层

新增：
- stop / stop_offboard / land / disarm / RC Kill 明确边界
- 带桨自主实飞前必须完成 RC Kill Switch 拆桨验证
```

该版本可作为 Coding Agent 的 FlightController API 基线。
