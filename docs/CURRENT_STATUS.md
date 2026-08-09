# CURRENT_STATUS.md

> 审计状态：**AUDITED**
>
> 审计日期：2026-08-09  
> 当前工程阶段：**Phase F3 — Position / Velocity Estimation（F2 保留 1 项未完成）**
>
> 当前即时任务：**FlightController 的 direct UART -> mavlink-router TCP 迁移、单一 YAML 配置、自动应用脚本及首次 Jetson 安全重载验收均已完成。**
>
> 状态标签：
>
> - `[VERIFIED]`：已通过当前实机读取或测试确认。
> - `[OBSERVED]`：实际观察到，但尚未完成充分验证。
> - `[DESIGN]`：已经确定的项目架构或职责边界。
> - `[PROPOSED]`：计划方案，尚未最终冻结或实机验收。
> - `[REVIEW REQUIRED]`：当前事实已确认，但安全/配置决策尚未最终确定。
> - `[UNKNOWN]`：当前未知，禁止猜测。
> - `[NOT IMPLEMENTED]`：明确尚未实现。
> - `[NOT FLIGHT VERIFIED]`：可以设计/实现，但尚未完成真实飞行验收。
>
> 本文档用于记录“现在项目到底做到哪里”，不得把计划写成已经完成。

> **2026-08-09 安全事实冲突已只读消解：** 通过已验证的
> `tcp:127.0.0.1:5760 -> mavlink-routerd -> /dev/ttyTHS1` 链路重新读取后，当前实机值为
> `COM_RC_OVERRIDE=3`、`COM_DISARM_MAN=0`、`RC_MAP_KILL_SW=6`、
> `BAT1_CAPACITY=-1`。其中 UINT32 参数按 MAVLink bytewise encoding 解码；本次未写入任何 PX4 参数。

---

## 1. 当前总体状态

当前项目已经打通：

```text
[VERIFIED TRANSPORT / REPOSITORY DEFAULT MIGRATED]

Jetson Nano
    |
    +-- FlightController / pymavlink
    |       |
    |       +-- TCP 127.0.0.1:5760 --+
    |                                  |
    +-- mavlink-routerd <---------------+
            |
            +-- UDP/Wi-Fi --> Windows QGroundControl
            |
            +-- TELEM2 UART /dev/ttyTHS1 @ 921600
                    |
                    v
            Pixhawk 6C Mini / PX4
    |
    v
ESC
    |
    v
4 Motors
```

已经验证的底层能力包括：

```text
Jetson <-> Pixhawk 双向 MAVLink
Heartbeat
Telemetry
Battery telemetry
Normal ARM
Normal DISARM
OFFBOARD
OFFBOARD + ARM
4-motor bench response
```

因此当前主要问题已经不是：

```text
“Jetson 能不能和 Pixhawk 通信”
```

而是：

```text
“如何把已经验证的底层能力封装成稳定、
可复用、安全的 FlightController”
```

---

## 2. 当前工程阶段

当前工程阶段：

```text
[DESIGN]
Flight Control Foundation
```

当前直接目标：

```text
Reusable FlightController
```

当前即时工作：

```text
[VERIFIED - PROCESS]
在正式编码前审计：
PX4_CONFIG.md
HARDWARE.md
CURRENT_STATUS.md
ENVIRONMENT.md
FLIGHT_CONTROL_API.md
ARCHITECTURE.md
AGENTS.md
SAFETY.md
ROADMAP.md
PROJECT_OVERVIEW.md
```

截至本文件审计时：

```text
[VERIFIED]
PX4_CONFIG.md 已完成实机参数审计。
HARDWARE.md 已完成硬件事实审计。
```

---

## 3. 系统职责边界

项目正式依赖方向：

```text
[DESIGN]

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

FlightController 是视觉/任务层与 PX4 之间的正式飞控入口。

禁止：

```text
Detector -> MAVLink
Tracker  -> MAVLink
ReID     -> MAVLink

Jetson -> raw Motor PWM
```

---

## 4. 当前硬件平台

当前核心硬件：

```text
[VERIFIED]
Companion Computer : Jetson Nano
Flight Controller  : Pixhawk 6C Mini
Autopilot Firmware : PX4 1.17.0 stable
Battery            : 4S 3300mAh LiPo
Flight FC Link     : Jetson UART <-> Pixhawk TELEM2
Camera             : CSI camera connected
```

Jetson 当前调试供电：

```text
[VERIFIED]
外部适配器 / 实验室电源
```

Jetson 不通过 Pixhawk TELEM2 5V 供电。

最终机载 Jetson 供电方案：

```text
[UNKNOWN]
尚未完成实机验证。
```

详细硬件事实以：

```text
HARDWARE.md
```

为准。

---

## 5. Jetson <-> Pixhawk UART

当前物理接线：

```text
[VERIFIED]

Pixhawk TELEM2 Pin 2 TX  -> Jetson J41 Pin 10 RX
Pixhawk TELEM2 Pin 3 RX  <- Jetson J41 Pin 8 TX
Pixhawk TELEM2 Pin 6 GND <-> Jetson J41 Pin 6 GND

TELEM2 Pin 1 5V  : not connected
TELEM2 Pin 4 CTS : not connected
TELEM2 Pin 5 RTS : not connected
```

Jetson：

```text
[VERIFIED]
device = /dev/ttyTHS1
baud   = 921600
```

UART 双向通信：

```text
[VERIFIED] PASS
```

---

## 6. PX4 / MAVLink 当前基线

当前飞控：

```text
[VERIFIED]
PX4 1.17.0 stable
PX4_FMU_V6C
NuttX 11.0.0
```

主 MAVLink 身份：

```text
[VERIFIED]
System ID    = 1
Component ID = 1
```

TELEM2：

```text
[VERIFIED]
MAV_1_CONFIG   = 102
MAV_1_MODE     = 2
MAV_1_RATE     = 0
MAV_1_FORWARD  = 0
SER_TEL2_BAUD  = 921600
```

Flow control：

```text
[VERIFIED] MAV_1_FLOW_CTRL = 2
[VERIFIED] CTS / RTS physically not connected

[SELECTED / NO PARAMETER CHANGE]
保留 Auto-detected。PX4 1.17 建议只在自动检测失败时强制开/关；当前双向通信、sender 与链路故障验证均无失败证据。
```

完整参数以：

```text
PX4_CONFIG.md
```

为准。

---

## 7. 当前软件飞控通信栈

当前正式目标飞控 Python 栈：

```text
[VERIFIED TRANSPORT / FORMAL FLIGHTCONTROLLER INTEGRATION PENDING]

Python
  |
  v
pymavlink 2.4.49
  |
  v
tcp:127.0.0.1:5760
  |
  v
mavlink-routerd
  |
  v
/dev/ttyTHS1 @ 921600 (router-owned)
  |
  v
Pixhawk / PX4
```

当前不使用：

```text
MAVSDK
```

历史上：

```text
[OBSERVED - HISTORICAL]
MAVSDK 3.17.2 曾引入 protobuf 依赖冲突。
随后 MAVSDK 已卸载，
protobuf 恢复到 4.25.3。
```

因此：

```text
[DESIGN]
当前正式 FlightController backend 使用 pymavlink。
默认运行连接使用已验证的本地 router TCP endpoint，
不再由 FlightController 直接拥有 UART。
```

未经明确任务，不应重新切换到 MAVSDK。

```text
[IMPLEMENTED / UNIT VERIFIED]
configs/flight/jetson_pixhawk6c.yaml -> tcp:127.0.0.1:5760
TCP connection string config/backend mock coverage

[NOT YET HARDWARE VERIFIED]
正式 FlightController 使用该仓库配置连接真实 router/PX4
```

---

## 8. 已完成 MAVLink 基础验证

以下项目已经完成：

```text
[VERIFIED]

Jetson receives HEARTBEAT
Jetson receives ATTITUDE
Jetson receives GPS status
Jetson receives battery telemetry
Jetson can send MAV_CMD
Bidirectional MAVLink communication
```

这些测试不应因为开始正式开发而被重新复制成大量：

```text
*_v2.py
*_new.py
*_final.py
```

一次性脚本。

---

## 9. ARM / DISARM

已经验证：

```text
[VERIFIED]
Normal ARM    -> success
Normal DISARM -> success
```

未使用：

```text
Force Arm
```

实际链路：

```text
Jetson
 -> pymavlink
 -> MAVLink
 -> PX4 Commander
 -> ARM / DISARM state
```

正式 FlightController：

```text
[DESIGN]
不能只依赖 COMMAND_ACK，
还必须确认最终 Armed 状态。
```

---

## 10. OFFBOARD

已经验证：

```text
[VERIFIED]
Jetson 可以请求并进入 PX4 OFFBOARD。
```

当前确认：

```text
PX4 main_mode = 6 -> OFFBOARD
```

曾观察：

```text
pymavlink mavutil.mode_string_v10()
```

对 PX4 OFFBOARD 返回：

```text
UNKNOWN
```

因此：

```text
[DESIGN]
正式实现不能只使用 mode_string_v10()
判断 OFFBOARD。
```

曾使用：

```text
[OBSERVED]
SET_ATTITUDE_TARGET
约 10 Hz 持续 setpoint
```

成功进入/维持 OFFBOARD。

---

## 11. OFFBOARD + ARM

已经完成联合测试：

```text
[VERIFIED]

DISARMED
   |
continuous setpoint
   |
OFFBOARD
   |
ARM
   |
ARMED + OFFBOARD
   |
DISARM
   |
DISARMED
```

该基础链路无需重新证明。

---

## 12. 电机响应

所有相关台架测试：

```text
[VERIFIED]
四个螺旋桨均已拆除。
```

历史一次“四电机不转”：

```text
[VERIFIED - HISTORICAL]
当时飞行电池未连接，
ESC 没有主动力电源。
```

连接飞行电池后曾测试：

```text
OFFBOARD
+
ARM
+
attitude setpoint
+
约 15% thrust
```

结果：

```text
[VERIFIED]
Motor 1 : response
Motor 2 : response
Motor 3 : response
Motor 4 : response
```

因此：

```text
[VERIFIED]
Jetson -> MAVLink -> PX4 -> ESC -> Motors
实际动力控制链已经打通。
```

这不等于完成真实飞行验证。

---

## 13. 动力与供电现状

当前飞行动力：

```text
[VERIFIED]

4S 3300mAh LiPo
        |
        v
       PDB
      /   \
     v     v
  4 ESC   Power Module
    |          |
 4 Motors   Pixhawk POWER
```

Power Module 不是四个 ESC 的串联动力中转节点。

Jetson 当前使用外部电源，不属于当前飞行动力供电支路。

---

## 14. 电池状态

当前：

```text
[VERIFIED]
4S 3300mAh LiPo
Power Module battery source
BAT1_N_CELLS = 4
```

关键电压参数：

```text
[VERIFIED]
BAT1_V_CHANNEL = 8
BAT1_V_DIV     = 18.0
```

Power Module-only + Jetson TELEM2 场景曾读取：

```text
[VERIFIED]
voltage_battery = 15.363 V
```

并由外部检测器确认准确。

因此：

```text
[VERIFIED]
Battery voltage telemetry = PASS
```

电流：

```text
[OBSERVED]
current_battery ≈ 0.76 A
```

但：

```text
[UNKNOWN]
电流测量精度尚未通过独立电流表校准。
```

FlightController 现已归一化 `SYS_STATUS.current_battery` 为 A，并增加独立 `battery_timestamp` / freshness。`battery_remaining` 仍直接采用 PX4 已计算值，应用层不按电压重新计算。

2026-08-08 在切换纯电压策略前，真实链路复测 10 个样本：电压 `15.768-15.813 V`、电流 `0.66-0.99 A`、电池消息 age 约 `0.001-0.014 s`，但 PX4 百分比持续为 `0%`。`BATTERY_STATUS` 同时报告 `current_consumed=3265 mAh`，已超过当时的 `BAT1_CAPACITY=3000 mAh`，并报告 `charge_state=4 (Emergency)`、`fault_bitmask=0`。该历史诊断证明代码读取路径正常，并促成后续断电复测和纯电压策略选择。

用户随后完成 Pixhawk/ESC 完整断电约 10 s 并重新连接 4S。重启后 30 s / 15 样本中，`current_consumed` 从 8 增至 14 mAh，PX4 百分比恢复为 77-78%，`charge_state=1 (OK)`、`fault_bitmask=0`，电压 15.759-15.783 V、电流 0.71-0.78 A。因此旧的 0% 已确认是单次长时间上电累计量超过容量造成；电流绝对精度仍需独立仪表校准。

用户随后冻结电池策略为“不使用电流，以电压为电量，每节最低阈值 3.60 V”。2026-08-08 在目标 `1/1`、`armed=false` 条件下，已逐项写入并读回 `BAT1_CAPACITY: 3000 -> -1`、`BAT1_R_INTERNAL: -1 -> 0`；`BAT1_V_EMPTY=3.60`、`BAT1_V_CHARGED=4.05`、`BAT1_N_CELLS=4` 保持不变。参数修改后的 12 s / 60 个即时样本为 15.604-15.779 V、remaining 70-71%、charge state OK、fault 0；当时 `current_consumed=576 mAh`，但该累计量不再参与百分比。

用户随后完整断开 4S 至少 10 s 并重新上电。断电后的参数读回全部匹配；30 s 内收到 151 个 SYS_STATUS 和 15 个 BATTERY_STATUS，电压 15.459-15.716 V、remaining 65-66%、current_consumed 49→54 mAh、charge state OK、fault 0、全程 armed=false。因此纯电压策略的参数持久化与新上电行为已验证完成。

`BAT1_A_PER_V` 与电流遥测保留为诊断信息，其绝对精度仍未校准，但不再阻塞电量百分比策略。纯电压方案会直接反映带载压降，因此最终低电阈值和自动动作仍需在安全飞行条件下观察，不能把台架电压映射等同于空中行为验收。

---

## 15. 电池安全配置现状

当前电量阈值：

```text
[VERIFIED]
BAT_LOW_THR     = 12%
BAT_CRIT_THR    = 5%
BAT_EMERGEN_THR = 3%
COM_LOW_BAT_ACT = 0
```

因此：

```text
[REVIEW REQUIRED]
当前低电量没有配置自动 Return / Land。
阈值是否适合当前电池也尚未完成实飞放电验证。
```

Coding Agent 不得自行修改。

---

## 16. GPS / 定位状态

GPS 硬件通信：

```text
[VERIFIED]

protocol         = UBX
runtime port     = /dev/ttyS0
runtime baudrate = 38400
publication rate = 5 Hz
```

PX4 参数中串口 baud 为 Auto；38400 是当前运行时值。

当前定位：

```text
[VERIFIED]
fix_type        = 0
satellites_used = 0
vel_ned_valid   = false
horizontal_position_valid = false
velocity_valid            = false
vertical_position_valid   = true
```

2026-08-08 只读 FlightController 采样 5 s：46/46 个样本获得 `relative_altitude_m`，45/46 个样本在收到 estimator 状态后为 `vertical_position_valid=True`；高度范围 26.7315-26.7682 m，跨度约 0.0367 m。约 26.77 m 是相对本地估计器原点的高度，不是离地高度 AGL。

同日进一步只读采样 10 s、共 92 个状态样本：水平位置与水平速度 validity 均为 0/92；垂直位置与垂直速度在首个 estimator 状态到达后为 91/92。`LOCAL_POSITION_NED` 的原始北/东位置跨度分别约 0.0048 m / 0.0035 m，原始水平速度模均值约 0.0036 m/s，但因水平 validity=false，这些数值不得用于控制、定位精度或稳定性验收。相对本地原点高度跨度约 0.121 m，尚未判定静置性能可接受。

所以：

```text
[VERIFIED]
GPS hardware communication works.

[UNKNOWN]
Outdoor 3D GNSS fix not verified.
[UNKNOWN]
Positioning accuracy not verified.
```

不得把：

```text
GPS status OK
```

解释成：

```text
GPS positioning verified
```

---

## 17. 当前水平定位限制

当前没有：

```text
[VERIFIED - NOT PRESENT]
Optical Flow
VIO
External Vision Position
```

GPS 又尚无有效 Fix。

因此目前：

```text
[NOT FLIGHT VERIFIED]
Horizontal Velocity Offboard
Horizontal Position Offboard
Position Hold
Autonomous horizontal flight
Person-following flight
```

可以开发 API、坐标转换和消息逻辑，但不得直接进行或宣称真实水平自主飞行验收。

禁止为了测试：

```text
Force Arm
disable EKF
disable position checks
```

---

## 18. Magnetometer 当前状态

当前存在两只磁力计。

外置：

```text
[VERIFIED]
device_id = 73225
priority  = 75
rotation  = 0
error_count = 0
```

GPS / Compass 模块箭头：

```text
[VERIFIED]
朝机头正前方
```

当前 PX4 选择：

```text
[VERIFIED]
vehicle_magnetometer.device_id = 73225
```

内置：

```text
[VERIFIED]
device_id = 396321
priority  = 0
rotation  = -1
```

当前不作为正常融合来源，但仍发布 raw sensor data。

曾观察：

```text
[OBSERVED]
error_count = 1
```

---

## 19. IMU / Preflight 当前状态

当前 PX4 主用：

```text
[VERIFIED]
Accelerometer = 4259850
Gyroscope     = 4325386
```

备用组合：

```text
[VERIFIED]
Accelerometer = 2490378
Gyroscope     = 2490378
```

当前两组：

```text
[VERIFIED]
error_count = 0
no clipping
```

历史曾出现：

```text
[OBSERVED - HISTORICAL]
High Accelerometer Bias
```

当前重新检查：

```text
[VERIFIED]
commander check -> Preflight check: OK
```

因此当前不应把历史 Bias 继续描述成现存 IMU 故障。

---

## 20. RC 当前状态

当前实体 RC / receiver 存在。

当前链路：

```text
[VERIFIED]
input source   = SBUS
channel_count  = 18
rc_lost        = false
rc_failsafe    = false
```

主通道：

```text
[VERIFIED]
CH1 = Roll
CH2 = Pitch
CH3 = Throttle
CH4 = Yaw
CH5 = Flight Mode
```

CH5 有效飞行模式槽：

```text
[VERIFIED]
Stabilized
Position
Return
```

项目：

```text
[DESIGN]
保留实体 RC 作为人工接管手段。
```

---

## 21. RC / Offboard Failsafe 当前配置

RC loss：

```text
[VERIFIED]
COM_RC_LOSS_T  = 0.5 s
COM_FAIL_ACT_T = 5.0 s
NAV_RCL_ACT    = Return
COM_RCL_EXCEPT = 0
```

Offboard loss：

```text
[VERIFIED]
COM_OF_LOSS_T  = 1.0 s
COM_OBL_RC_ACT = Position
```

但：

```text
[NOT FLIGHT VERIFIED]
RC-loss RTL real-flight behavior
Offboard-loss fallback real-flight behavior
```

当前 GPS 无有效 Fix，因此不能把这些参数解释成“已经验证会安全返航/悬停”。

---

## 22. 当前安全待决项

2026-08-09 已通过 router TCP 链路只读重新确认以下当前值：

```text
[CURRENT PARAMETER READBACK VERIFIED 2026-08-09]
COM_RC_OVERRIDE = 3
  Parameter verified; prop-off stick takeover behavior remains pending.

RC_MAP_KILL_SW = 6
  CH6 mapping and motor-level prop-off Kill response verified.

COM_DISARM_MAN = 0
  Parameter verified. PX4 v1.17 defines this as disabling in-flight manual
  disarm in MC manual-thrust modes; a landed prop-off bench test cannot verify
  that airborne-only protection.

[REVIEW REQUIRED]
COM_LOW_BAT_ACT = 0
  Low battery currently does not automatically Return/Land.

BAT thresholds = 12% / 5% / 3%
  Voltage-only mapping selected; need loaded-flight validation.

BAT1_CAPACITY = -1; BAT1_R_INTERNAL = 0
  Voltage-only SOC selected; write/readback and full power-cycle persistence verified.

[SUPERSEDED HANDOFF REPORT / NOT REPRODUCED BY 2026-08-09 READBACK]
COM_RC_OVERRIDE = 1
RC_MAP_KILL_SW  = 0
COM_DISARM_MAN  = 1
BAT1_CAPACITY   = 3000

```

已冻结、未修改参数：`MAV_1_FLOW_CTRL=2` 保留 Auto-detected；`NAV_DLL_ACT=0` 保留 GCS action disabled；Offboard-loss 保留 1.0 s 后 Position；RC-loss 保留 Return。后两项真实空中行为仍必须在有效导航条件下验证。

上述交接值已由只读回读消解；本次没有修改 PX4 参数。参数值确认不等于 RC takeover、
空中 Disarm 保护、电池负载行为或带桨飞行行为已经验证。

---

## 23. QGroundControl / USB 状态

当前已经实机验证：

```text
[VERIFIED 2026-08-09]
Pixhawk -> TELEM2 -> mavlink-routerd on Jetson
        -> UDP/Wi-Fi -> Windows QGroundControl
```

验证条件：

```text
[VERIFIED]
Pixhawk USB 与 Windows 断开；QGC 仍可通过 Jetson Wi-Fi 访问飞控。
```

同一 router 进程还同时提供：

```text
[VERIFIED]
tcp:127.0.0.1:5760 -> Jetson Python/pymavlink
```

QGC 与 Jetson Python 同时访问已验证，不再直接竞争 UART。当前 Windows/QGC
地址 `192.168.3.25` 和 Jetson 地址 `192.168.3.67` 只属于本次网络观测，均不得
视为永久静态地址。

```text
[VERIFIED 2026-08-09]
/etc/mavlink-router/main.conf installed
file-based foreground startup
QGC UDP endpoint 192.168.3.25:14550
local TCP heartbeat through 127.0.0.1:5760
systemd service start and enable
boot-time automatic startup after Jetson reboot
post-reboot QGC automatic reconnection
post-reboot local PX4 heartbeat (SYS=1, COMP=1, type=2, autopilot=12)

[IMPLEMENTED / UNIT + JETSON VERIFIED 2026-08-09]
configs/flight/jetson_pixhawk6c.yaml as the single mutable deployment source
scripts/configure_mavlink_router.py read-only preview and explicit apply path
root reload_mavlink_config.sh interactive DISARMED-gated reload entry
main.conf backup / install / enable / restart / active check
failed restart backup rollback path
Jetson bash syntax and read-only preview
interactive DISARMED confirmation and real service reload
installed main.conf exactly matched the YAML render
backup created: /etc/mavlink-router/main.conf.backup-20260809-102924
service enabled + active; router owns UART; TCP 5760 listening
post-reload PX4 heartbeat (SYS=1, COMP=1, type=2, autopilot=12)
post-reload QGC automatic reconnection

[NOT VERIFIED]
127.0.0.1:14551 as the FlightController path
```

---

## 24. Jetson Wi-Fi / SSH

历史上曾观察：

```text
[OBSERVED]
5 GHz weak signal ≈ -82 dBm
NetworkManager reassociation
SSH drop
```

随后：

```text
[OBSERVED]
2.4 GHz signal ≈ -63 dBm
```

曾执行：

```bash
sudo iwconfig wlP1p1s0 power off
```

当前开发 IP 曾为：

```text
[OBSERVED]
192.168.3.67
```

但：

```text
[UNKNOWN]
该 IP 是否为长期固定地址。
```

Wi-Fi / SSH 和 TELEM2 UART 是两条独立链路。

SSH 断开本身不等于 UART 断开；Jetson 掉电、死机或控制进程退出才会直接影响伴随计算机控制流。

---

## 25. Camera 当前状态

当前：

```text
[VERIFIED]
CSI camera connected to Jetson Nano
```

当前未知：

```text
[UNKNOWN]
camera exact model
fixed resolution
fixed FPS
final capture pipeline
```

因此上层视觉代码不得自行假设固定 USB device index 或未知摄像头规格。

---

## 26. FlightController 公开 API 状态

计划公开接口：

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

完整接口集合仍属于：

```text
[DESIGN / PROPOSED CONTRACT]
```

不是：

```text
[VERIFIED IMPLEMENTATION]
```

截至 2026-08-07 的真实仓库检查确认：

```text
[VERIFIED - SOFTWARE]
ConnectionState
FlightState
VelocityCommand
Flight config schema / validation
Jetson + Pixhawk audited baseline config
F1-2 unit tests
Backend interface / normalized ACK and error types
Thread-safe FakeFlightBackend
F1-3 unit tests
Lazy-loading PymavlinkBackend
Target SYS/COMP message and ACK filtering
Normal ARM/DISARM command encoding (no Force Arm)
PX4 mode request / ACK normalization
BODY_NED velocity mapping
Telemetry / estimator / landed-state normalization
LOCAL_POSITION_NED z-down -> relative_altitude_m up-positive normalization
LOCAL_POSITION_NED north/east position and NED velocity normalization
separate horizontal_velocity_valid / vertical_velocity_valid state
independent vertical_position_valid estimator state
takeoff gate requires both altitude telemetry and valid vertical position
armed axis-specific velocity command estimator gate
clean FlightState reset on close and reconnect
Latched transport error state
F1-4 mock tests
Public FlightController construction without I/O
connect / is_connected / get_state
safe close refusal for ARMED / Offboard / airborne
public FlightControlError hierarchy
partial-connect cleanup
F1-5 unit/mock tests
public arm / disarm
normal ARM only; no Force Arm
COMMAND_ACK normalization and rejection errors
heartbeat armed-state confirmation after ACK
command/state timeout errors
disarm requires confirmed landed=True while armed
F1-6 unit/mock tests
public start_offboard / stop_offboard
zero-velocity pre-stream before OFFBOARD request
independent zero-setpoint sender maintained after entry
heartbeat offboard_active confirmation after ACK
configured exit-mode request and state confirmation
sender retained until confirmed Offboard exit
missing fallback rejection without guessing a mode
F1-7 unit/mock tests
internal OffboardSender component
configured send rate with PX4 minimum validation
immutable desired-command snapshots
thread-safe atomic desired-command updates
independent idempotent start / stop
latched synchronous and asynchronous send errors
F1-8 unit/mock tests
configured command watchdog timeout
monotonic desired-command refresh timestamp
stale non-zero desired command converted to zero
sender continuity after watchdog zeroing
last successful backend write tracked separately
failed watchdog zero not claimed as delivered
no implicit ARM / DISARM / LAND / mode action
F1-9 unit/mock tests
public body-relative set_velocity
finite-number and public error validation
connected + Offboard-active state gate
symmetric forward/right/yaw and separate up/down limits
explicit limit rejection without silent clamp
zero-only policy while application limits remain incomplete
desired-command update without direct packet send
watchdog integration for public velocity commands
F1-10 unit/mock tests
public stop()
new zero-command revision per stop request
successful backend-write confirmation before returning
sender continuity and Offboard-state preservation
no implicit DISARM / LAND / mode / connection action
explicit delivery timeout and sender-failure errors
F1-11 unit/mock tests
public takeoff(height, timeout) / land(timeout)
explicit positive finite transition timeouts
relative-altitude baseline and target confirmation
ACK plus final landed-state confirmation
normal controlled LAND without application DISARM
Offboard zero-command confirmation before LAND
PX4 auto-disarm state accepted without sending DISARM
real pymavlink takeoff blocked before unverified framing
F1-12 unit/mock tests

[NOT IMPLEMENTED]
real relative-height takeoff command mapping
```

F1-2 至 F1-12 的 FlightController Foundation 软件范围已经实现；这不等于 F2 实机集成或真实起降已经完成。

---

## 27. 对外运动语义

目标业务语义：

```text
[DESIGN]
forward > 0 : forward
right   > 0 : right
up      > 0 : up
```

PX4 NED / MAVLink frame 转换必须隐藏在 flight 层内部。

但是以下内容尚未最终冻结：

```text
[PROPOSED / UNKNOWN]
yaw_rate public unit
yaw_rate positive direction
final MAVLink velocity frame
```

因此 Coding Agent 不得仅根据旧草稿自行决定这些语义。

最终以审计后的：

```text
FLIGHT_CONTROL_API.md
```

为准。

---

## 28. Offboard Background Sender

设计目标：

```text
[DESIGN]
高层算法只更新目标指令。
FlightController 内部负责持续发送 Offboard setpoint。
```

候选频率：

```text
[PROPOSED]
10-20 Hz
```

当前已经验证过约 10 Hz setpoint 可以进入 OFFBOARD，但这不等于正式 FlightController 默认频率已经冻结。

最终默认值：

```text
[PROPOSED]
待 FLIGHT_CONTROL_API.md 审计后确定。
```

---

## 29. Command Watchdog

计划：

```text
[PROPOSED]
若上层超过约 0.5 s 没有刷新运动命令：
velocity command -> zero
yaw_rate         -> zero
```

原则：

```text
[DESIGN]
watchdog 不直接 DISARM。
```

但：

```text
0.5 s
```

当前只是软件设计候选值，不是实机已验证的安全阈值。

---

## 30. stop / land / disarm

三者必须严格区分。

### stop()

```text
[DESIGN]
velocity -> 0
yaw_rate -> 0
```

空中 `stop()` 不应直接 DISARM。

### land()

```text
[DESIGN]
请求正常受控降落。
```

优先使用 PX4 正常 Landing 行为。

### disarm()

```text
[DESIGN]
解除电机武装。
```

正式 API 应对状态进行安全约束。

不得把：

```text
stop()
land()
disarm()
```

实现成同一个动作。

---

## 31. stop_offboard() 正常退出策略

`stop_offboard()` 的公开 API 名称属于当前计划。

```text
[SELECTED SOFTWARE POLICY]
offboard.exit_mode = POSCTL
```

这只定义正常主动退出，不等于 PX4 Offboard-loss failsafe。POSCTL 请求前必须满足三维 position/velocity validity 和 Estimator freshness；否则在发送模式请求前拒绝并继续 sender。2026-08-08 只读采样确认 `ESTIMATOR_STATUS` 约 1 Hz 后，正式配置已冻结 `estimator.max_status_age_s=2.5`；无有效水平估计时仍会拒绝 POSCTL 退出。

```text
Application limits:
forward/right = 0.5 m/s
up/down       = 0.3 m/s
yaw_rate      = 0.5 rad/s
```

---

## 32. 当前明确禁止的行为

当前阶段禁止：

```text
重复堆积 UART / heartbeat demo
创建 *_v2 / *_new / *_final 测试文件
为了 API 方便重新切 MAVSDK
无理由升级 NumPy / protobuf / CUDA
Force Arm
绕过 PX4 arming check
关闭 EKF / position safety checks
Detector / Tracker / ReID 直接发送 MAVLink
Jetson 直接输出普通业务 Motor PWM
未验证 position/velocity estimate 时进行水平自主实飞
把电机台架响应写成完成实际飞行
带桨进行普通电机台架测试
自行修改 PX4 safety REVIEW REQUIRED 项
```

---

## 33. 当前完成状态

### 已验证

```text
[VERIFIED]

PX4 1.17.0 / Pixhawk 6C Mini baseline
UART physical wiring
Jetson -> Pixhawk MAVLink
Pixhawk -> Jetson MAVLink
Heartbeat
Attitude / telemetry receive
GPS device communication
Battery voltage telemetry
Normal ARM
Normal DISARM
OFFBOARD entry
OFFBOARD + ARM
4-motor bench response
RC / SBUS input
Magnetometer current selection
IMU current selection
Commander preflight check
CSI camera physically connected
```

### 已观察但未充分验证

```text
[OBSERVED]

Battery current reading
USB + Power Module battery-status difference
Jetson Wi-Fi instability history
Internal magnetometer cumulative error_count = 1
```

### 尚未实飞验证

```text
[NOT FLIGHT VERIFIED]

GPS outdoor 3D fix
GPS positioning accuracy
Position Hold
Horizontal velocity flight
Horizontal position flight
Autonomous takeoff
Autonomous landing
RC-loss RTL
Offboard-loss fallback
Data-link-loss behavior
Person-following flight
Obstacle-avoidance flight
```

### 软件实现状态

```text
[VERIFIED - SOFTWARE]

ConnectionState / FlightState / VelocityCommand
Flight config schema and validation
Audited Jetson/Pixhawk flight config
F1-2 unit tests
Backend interface / normalized ACK and error types
Thread-safe FakeFlightBackend with state/ACK/failure injection
Target SYS/COMP filtering in fake tests
F1-3 unit tests
Lazy-loading PymavlinkBackend
Target SYS/COMP filtering for heartbeat, telemetry and COMMAND_ACK
Normal ARM/DISARM command encoding with force parameter fixed to zero
PX4 named mode request and normalized ACK results
BODY_NED forward/right/up/yaw-rate mapping
Heartbeat freshness, telemetry and estimator-state normalization
Transport errors latched until close/reconnect
pymavlink mavserial `portdead` 静默写失败转换为 BackendConnectionError
F1-4 mock tests
Public FlightController with dependency-injected backend
connect / is_connected / get_state
safe close refusal for ARMED / Offboard / airborne
backend errors translated to public FlightControlError types
connection timeout and partial-open cleanup
F1-5 unit/mock tests
public arm / disarm
normal ARM with force parameter remaining zero
COMMAND_ACK rejection / timeout conversion
post-ACK heartbeat armed-state confirmation
link-loss failure during state confirmation
airborne/unknown-landed DISARM rejection
F1-6 unit/mock tests
public start_offboard / stop_offboard
configured pre-stream duration and independent zero-setpoint thread
real offboard_active state confirmation after mode ACK
configured fallback transition before sender shutdown
entry/exit rejection and state-timeout handling
sender failure and connection-loss reporting
F1-7 unit/mock tests
internal configurable OffboardSender
immutable desired-command snapshot under explicit lock
concurrent command replacement without partial reads
idempotent sender start / stop
synchronous and asynchronous send-failure reporting
F1-8 unit/mock tests
configured command-timeout watchdog
refresh timestamp under the sender synchronization boundary
stale non-zero command replacement with immutable zero command
sender continuity after watchdog activation
separate desired versus last-successfully-sent command state
failed zero write retained as explicit sender error
F1-9 unit/mock tests
public set_velocity(forward, right, up, yaw_rate)
body-relative immutable VelocityCommand update
strict finite-value and application-limit rejection
separate configured maximum up/down magnitudes
incomplete-limit non-zero command refusal
Offboard-state and sender-health gates
F1-10 unit/mock tests
public stop() with no parameters
desired-command revision and last-successful revision tracking
zero delivery confirmation before successful return
Offboard sender retained after stop
ARM / DISARM / LAND / mode operations excluded
delivery timeout and backend failure reporting
F1-11 unit/mock tests
public takeoff(height, timeout) / land(timeout)
relative takeoff baseline and target-height state gate
normal LAND ACK and landed=True confirmation
Offboard sender shutdown only after LAND exits Offboard
no application DISARM during land
real takeoff transport blocked pending relative-height command framing verification
F1-12 unit/mock tests

[NOT IMPLEMENTED]

real relative-height takeoff command mapping
MissionManager actual repository implementation
Person-following controller actual implementation
Obstacle-avoidance controller actual implementation
```

`pymavlink` 仅作为 `flight` optional dependency；导入 Person 或构造 `FlightController` 不会加载它或连接设备。F1-12 仅使用 Fake / mock backend，未连接真实设备，也未发送真实起飞、降落、Offboard 或运动指令。正式应用层限值已冻结为首轮保守值，但尚未带桨实飞验证。

---

## 34. 下一开发目标

当前阶段：

```text
[IN PROGRESS]
Phase F3 — Position / Velocity Estimation

[DEFERRED BY USER]
F2 remains 11/12; armed RC stick override is retained as incomplete.

[HARDWARE VALIDATION PAUSED]
Outdoor GPS is currently unavailable; F3 real horizontal-estimator validation remains incomplete.
```

2026-08-08 已验证：

```text
1. 正式 FlightController 连接真实 Jetson + Pixhawk
2. telemetry / FlightState 正常
3. 正常 ARM / DISARM（无 Force Arm）
4. 未解锁零速度 Offboard enter / exit
5. 20 Hz sender continuity
6. 约 2.4 s 高频遥测积压下 heartbeat 仍健康；4 次 drain 最大 0.149 s
7. Offboard 状态普通 close 明确拒绝，随后安全返回 STABILIZED
8. COM_RC_OVERRIDE=3、COM_DISARM_MAN=0、RC_MAP_KILL_SW=6 重新读取确认
9. 6C-MINI 静置约 15 分钟自动关机及接收机 failsafe 通道值已实测确认
10. 四桨拆除、4S 动力供电下，CH6 高位使正常 ARM 后启动的四电机立即全部停止；PX4 Flight Termination 与 `armed=False` 已确认
11. PC Flight Unit/Fake/Mock：140 passed、134 subtests passed
12. Jetson Flight Unit/Fake/Mock：140 passed
13. Person 回归：64 passed、40 subtests passed
14. 人为阻止 pymavlink 导入时，Person 核心模块正常导入，未加载 Flight/pymavlink
15. CH5 物理模式开关映射：低位约 999 -> STABILIZED，高位约 1999 -> RTL
16. 四桨拆除、armed=False、零速度 Offboard 中，CH5 切到高位后约 4.0 s 退出 Offboard 并进入 RTL；程序停止 sender、确认未解锁并关闭，CH5 回低位后恢复 STABILIZED
17. 四桨拆除、armed=False、零速度 Offboard 中关闭 Jetson 进程持有的 UART 句柄后，sender 明确上报 OffboardSenderError <- BackendConnectionError，公开控制接口上报 FlightControlError，后端状态转为 ERROR
18. 故障探针重新连接时 PX4 仍为 OFFBOARD；程序在确认 armed=False 后请求并确认 STABILIZED，最终 armed=False、landed=True、offboard=False
19. 四桨拆除、armed=False、健康 UART 链路下，以 0.05 m/s 前向期望验证 command watchdog：首次非零发送在更新后 0.019 s，0.523 s 自动归零；归零前连续 10 次非零发送，归零后 sender 继续发送至少 3 次零 setpoint
20. watchdog 后 sender、heartbeat 与控制状态保持健康；程序正常退出 Offboard，最终 armed=False、landed=True、STABILIZED
21. F3 只读实机采样确认 LOCAL_POSITION_NED 高度连续可用、vertical_position_valid=True；水平 position/velocity validity 仍为 false
22. F3 只读采样全程 armed=False、landed=True、未切换模式、未修改参数
23. F3 10 s / 92 样本只读诊断确认：水平 position/velocity validity 始终为 false；原始本地位置/速度数值虽存在，但未被误判为可用估计
24. ARMED 非零平移命令已增加按轴 estimator validity 门禁；DISARMED 台架、零命令、stop 与纯 yaw-rate 路径保持可用
25. PymavlinkBackend 关闭与重连会清空旧 FlightState；GPS、estimator validity、本地位置/速度、ARM/Offboard 和高度不得跨连接复用
26. ESTIMATOR_STATUS 使用独立 estimator_timestamp；一般 heartbeat/遥测更新不会伪装成新的 estimator 状态
27. ARMED 平移命令同时要求对应轴 validity 与 estimator freshness；缺少、过期或未配置 freshness 阈值时明确拒绝
28. 只读实测 29 个 ESTIMATOR_STATUS：周期中位数约 0.9998 s、最大约 1.0024 s；正式配置冻结 estimator.max_status_age_s=2.5 s
29. 只读确认 SYS_AUTOSTART=4019、CA_ROTOR_COUNT=4、PWM MAIN 1–4 分别映射 Motor 1–4，并读取四个逻辑电机的位置与期望旋向
30. 用户确认 Motor order 和四个电机实际旋向此前均已完成验证，不再重复 Motor 2–4 台架测试
31. 用户确认机架朝向，以及四个桨叶 CW/CCW 与对应电机位置的实物匹配已经完成验证；本轮保持四桨拆除
32. 正常 stop_offboard 策略选择 POSCTL；请求前新增三维 position/velocity validity 与 Estimator freshness 安全门，条件不足时不发送模式请求且 sender 保持运行
33. 正式应用层限值冻结为 forward/right 0.5 m/s、up/down 0.3 m/s、yaw_rate 0.5 rad/s；后续完整回归计入第 37 项
34. FlightState 新增 battery_current_a、battery_timestamp 与独立 freshness；remaining 百分比保持直接采用 PX4 结果
35. MAV_1_FLOW_CTRL=2 保留 Auto-detected、NAV_DLL_ACT=0 保留 GCS action disabled；均未写 PX4 参数
36. Offboard-loss 策略保留 1.0 s 后 Position，RC-loss 策略保留 Return；真实飞行行为继续标记 NOT FLIGHT VERIFIED
37. 本轮 PC Flight 140 passed、134 subtests passed；Jetson Flight 140 passed
38. 正式 FlightController 只读验证 battery_current_a 与 battery_timestamp；全程 armed=False、未切模式、未发运动命令、未改参数
39. 纯电压策略切换前的只读诊断确认当时 PX4 0% 来自 current_consumed=3265 mAh 超过 BAT1_CAPACITY=3000 mAh；随后用完整断电复测区分并确认是单次上电积分饱和
40. 完整断电重启后 30 s 只读复测确认 remaining 恢复 77-78%、charge_state=OK、current_consumed 从 8 正常增至 14 mAh；旧 0% 根因确认为单次长时间上电积分饱和
41. 用户冻结纯电压电量策略；BAT1_CAPACITY 3000→-1、BAT1_R_INTERNAL -1→0 已在 SYS/COMP 1/1、armed=false 条件下写入并读回
42. 修改后 12 s / 60 样本为 15.604-15.779 V、remaining 70-71%、charge_state=OK、fault=0；current_consumed=576 mAh 不再决定百分比
43. 完整断开 4S 至少 10 s 后参数仍为 BAT1_CAPACITY=-1、BAT1_R_INTERNAL=0；30 s / 151 SYS_STATUS / 15 BATTERY_STATUS 验证 remaining 65-66%、current_consumed 49→54 mAh、charge_state=OK、fault=0
```

2026-08-08 已观察但未完成验收：

```text
1. 拆桨、4S 供电、armed=False 的零速度 Offboard 中，CH1 约 1501 -> 1999，未触发 RC stick override
2. 探针随后主动返回 STABILIZED 并安全关闭；全程未 ARM、未发送非零 setpoint
3. 该结果不能外推为 COM_RC_OVERRIDE=3 在已解锁状态失效
4. 6C-MINI 已更换干电池并恢复有效 RC 输入；CH6 低位约 999
5. 拆桨、4S 供电下正常 ARM 成功，但已解锁速度型 Offboard 状态确认超时；程序随后停止 sender、正常 DISARM 并关闭连接
6. 只读诊断确认 GPS fix_type=0、0 颗卫星，ESTIMATOR_STATUS flags=165，不包含有效水平位置或水平速度；没有绕过 PX4 检查
7. COM_DISARM_MAN=0 只约束 MC 手动推力模式中的空中手动 Disarm；地面拆桨手势不能验证该空中行为
8. CH5 模式开关退出 Offboard 仅在未解锁拆桨状态验证，不能外推为空中 RTL 或带桨接管已验证
9. Traffic package / tests 当前不存在，不能声称 Traffic 回归通过
10. 未解锁台架中断 Offboard stream 约 3 s 后仍观察到 OFFBOARD；该结果不能外推为空中 Offboard-loss 行为，也不构成 Position fallback 已验证
11. 拆桨、STABILIZED、armed=false、landed=true、CH6=999 时，Motor 1 的 1 s 低输出 Actuator Test 获得 ACK=ACCEPTED 并自动结束；本轮未记录新的物理位置/旋向观察，采用用户此前已经完成的验证结论
12. 本次 POSCTL/限值修改后尝试重跑 Person 时，当前 E:\\anaconda3 环境缺少既有可选依赖 lap 与 trackeval，51 项已运行测试中未出现断言失败，但有 2 个测试模块在导入阶段报依赖错误；未安装或升级视觉依赖，保留修改前 64 passed、40 subtests 的回归记录
```

GPS / 有效水平估计合并批次（当前暂停，后续一次推进）：

```text
1. COM_RC_OVERRIDE=3 的 RC takeover 行为；当前被无效水平 position/velocity estimate 阻止
2. COM_DISARM_MAN=0 的空中保护只保留为后续飞行准入项，不以地面拆桨测试伪验证
3. CH5 RC mode takeover 的已解锁/空中行为；未解锁拆桨路径已验证
4. F3 有效水平 estimator 的真实验证；用户当前无法提供室外 GPS，且没有 Optical Flow / VIO / External Vision
5. estimator validity/stability、静置/低速行为、目标控制模式接受情况
6. HOME / Return 前提、RC-loss / Offboard-loss 在有效导航条件下的真实行为
7. relative-height takeoff command framing 与后续 F4 基础飞行验收
```

电池估算策略已完成；保留到安全飞行阶段的验收：

```text
1. 12% / 5% / 3% 阈值的带载行为仍需在安全飞行阶段观察；这不再阻塞当前电量百分比配置
2. 独立电流表校准仅为功耗/续航精度可选项，不再阻塞电量百分比
3. 用户已确认每节电压正常；外观、内阻和放电曲线没有仪器证据，不作为当前软件阶段阻塞项
```

尚不能冻结或实飞验收的安全策略：

```text
1. autonomous low-battery action（依赖纯电压阈值的带载验证；Return 路径还依赖 GPS/HOME）
2. PX4 Offboard-loss / RC-loss 真实飞行行为（策略已选，行为依赖有效导航条件）
```

---

## 35. 当前验收边界

没有有效水平 position / velocity estimate 时：

```text
可以：
- 写 FlightController API
- 写 MAVLink backend
- 写状态机
- 写坐标转换
- 写 mock / unit test
- 验证安全的消息发送逻辑

不可以：
- 宣称水平自主飞行已验证
- 通过关闭安全检查强行飞
```

---

## 36. 给 Coding Agent 的最终判断

当前项目基线：

```text
[VERIFIED]
底层 UART + MAVLink + PX4 + ESC + Motor 已经打通。
```

当前首要任务不是重新证明：

```text
“Jetson 能不能控制 Pixhawk”
```

而是：

```text
“在完成文档审计后，
搜索真实仓库并把已有底层能力工程化为
稳定、可复用、安全的 FlightController。”
```

若代码、实机或本文档互相冲突：

1. 先报告冲突。
2. 读取真实代码/硬件状态。
3. 不从旧文档猜结论。
4. 不通过降低 PX4 安全要求让测试通过。
5. 更新对应事实文档。

---

# 审计结论

`CURRENT_STATUS.md` 当前修订版明确区分：

```text
已经实机验证
曾经观察到
软件设计计划
安全待决项
尚未实飞验证
仓库实现状态未知
```

它不再把计划中的 `FlightController` sender/watchdog/API 参数误写成已经完成的实机事实。
