# PX4_CONFIG.md

> 审计状态：**AUDITED**
>
> 审计日期：2026-08-09  
> 目标平台：**Pixhawk 6C Mini + PX4 1.17.0 stable + Jetson Nano**
>
> 本文档只记录当前项目已经从实机读取、观察、验证或明确决定的 PX4 / MAVLink / 电池 / 传感器 / RC 配置。
>
> 状态标签：
>
> - `[VERIFIED]`：已经从当前实机读取或完成对应实机验证。
> - `[OBSERVED]`：实际观察到，但尚不足以证明普遍或长期成立。
> - `[DESIGN]`：项目明确采用的软件/系统设计。
> - `[PROPOSED]`：尚未最终决定的设计方案。
> - `[REVIEW REQUIRED]`：当前值已确认，但是否需要修改尚未最终决定。
> - `[UNKNOWN]`：目前未知或尚未完成验证，禁止猜测。
>
> **Coding Agent 不得把 `[OBSERVED]`、`[PROPOSED]`、`[REVIEW REQUIRED]` 或 `[UNKNOWN]` 自动改写成 `[VERIFIED]`。**

---

## 1. 配置原则

本文档遵循：

```text
READ before WRITE
```

涉及 PX4 参数时必须：

1. 先读取当前值。
2. 确认参数语义。
3. 说明修改原因和影响。
4. 只修改必要参数。
5. 修改后重新读取确认。
6. 完成对应回归测试。
7. 同步更新本文档。

禁止：

```text
猜参数
批量覆盖参数
为了测试通过关闭安全检查
Force Arm
禁用 EKF
静默修改 failsafe
静默修改传感器校准
```

如果实机值与本文档冲突：

```text
实机当前值优先
```

先报告冲突，再决定是否修改飞控或更新本文档。

---

## 2. PX4 固件与硬件平台

当前实机：

```text
[VERIFIED] PX4 version : Release 1.17.0
[VERIFIED] PX4 branch  : stable
[VERIFIED] PX4 git hash: d6f12ad1c4f70ad3230afd7d86e971421e02fef4

[VERIFIED] HW arch     : PX4_FMU_V6C
[VERIFIED] HW type     : V6C002001

[VERIFIED] OS          : NuttX
[VERIFIED] OS version  : 11.0.0
```

除非重新刷写固件，否则 Coding Agent 不应假设 PX4 版本发生变化。

---

## 3. Jetson ↔ Pixhawk 物理通信

当前使用：

```text
Jetson Nano
    ↕ UART
Pixhawk 6C Mini TELEM2
```

实际接线：

```text
[VERIFIED]
Pixhawk TELEM2 Pin 2 TX  -> Jetson J41 Pin 10 RX
Pixhawk TELEM2 Pin 3 RX  <- Jetson J41 Pin 8 TX
Pixhawk TELEM2 Pin 6 GND -> Jetson J41 Pin 6 GND
```

未连接：

```text
[VERIFIED]
TELEM2 Pin 1 5V  -> NOT CONNECTED
TELEM2 Pin 4 CTS -> NOT CONNECTED
TELEM2 Pin 5 RTS -> NOT CONNECTED
```

Jetson 端：

```text
[VERIFIED]
device = /dev/ttyTHS1
baud   = 921600
```

2026-08-09 的软件所有权调整不改变上述 PX4 参数或接线：

```text
[VERIFIED ROUTING PATH]
mavlink-routerd owns /dev/ttyTHS1 @ 921600
FlightController uses tcp:127.0.0.1:5760
QGroundControl uses a configured UDP/Wi-Fi endpoint
```

无线 QGC 与本地 Python 同时访问真实 PX4 heartbeat 已验证；2026-08-09 已安装
`/etc/mavlink-router/main.conf`，完成文件配置前台启动、systemd 启动/enable，并验证
Jetson 重启后 QGC 自动恢复和本地 Python 再次收到 SYS/COMP `1/1` 的 PX4 heartbeat。

Jetson 不通过 TELEM2 5V 给 Pixhawk 供电。

---

## 4. MAVLink / TELEM2 参数

当前实机参数：

```text
[VERIFIED] MAV_1_CONFIG   = 102
[VERIFIED] MAV_1_MODE     = 2
[VERIFIED] MAV_1_RATE     = 0
[VERIFIED] MAV_1_FORWARD  = 0
[VERIFIED] SER_TEL2_BAUD  = 921600
```

当前运行时：

```text
[VERIFIED]
PX4 serial device = /dev/ttyS3
baud              = 921600
mode              = Onboard
forwarding        = Off
MAVLink version   = 2
```

`MAV_1_RATE = 0` 当前不是“关闭发送”。

运行时曾观察：

```text
[OBSERVED]
tx rate max = 46080 B/s
```

---

## 5. MAVLink Flow Control

当前：

```text
[VERIFIED] MAV_1_FLOW_CTRL = 2
```

当前物理接线：

```text
[VERIFIED]
CTS 未接
RTS 未接
```

运行时曾观察：

```text
[OBSERVED]
mavlink status -> flow control: ON
```

当前链路能够正常进行双向通信。

PX4 1.17 将 `2` 定义为自动检测，并说明只有自动检测失败时才需要强制开/关。当前三线 UART 已通过双向通信、20 Hz sender、积压恢复和链路故障上报验证，没有自动检测失败证据，因此策略冻结为：

```text
[SELECTED / NO PARAMETER CHANGE]
保留 MAV_1_FLOW_CTRL = 2（Auto-detected）
```

未来若出现可复现的 CTS/RTS 误检测或发送阻塞，再单独审查 `0（Force off）`；不得仅因 CTS/RTS 未接就无证据修改。

---

## 6. MAVLink 主飞控身份

当前：

```text
[VERIFIED] MAV_SYS_ID  = 1
[VERIFIED] MAV_COMP_ID = 1
```

FlightController 在判断：

```text
ARM 状态
飞行模式
Heartbeat 健康
```

时，应确认消息来自目标主飞控。

---

## 7. pymavlink 与模式识别

当前正式 MAVLink Python backend：

```text
[VERIFIED] pymavlink 2.4.49
```

MAVSDK 不作为当前项目飞控 backend。

历史环境中 MAVSDK 曾引入 protobuf 依赖冲突，因此禁止在没有明确任务和环境隔离方案时重新引入。

当前已经验证：

```text
[VERIFIED] PX4 main_mode = 6 -> OFFBOARD
```

曾观察 `pymavlink`：

```python
mavutil.mode_string_v10()
```

对 PX4 OFFBOARD 返回：

```text
UNKNOWN
```

因此：

```text
[DESIGN]
正式 FlightController 不得只依赖 mode_string_v10()
字符串判断 PX4 OFFBOARD。
```

应解析 PX4 `custom_mode` / main mode。

---

## 8. ARM / DISARM

当前已经实机验证：

```text
[VERIFIED] Jetson -> Pixhawk normal ARM    -> success
[VERIFIED] Jetson -> Pixhawk normal DISARM -> success
```

没有使用：

```text
Force Arm
```

正式代码：

```text
[DESIGN]
MAVLink command ACK 只能表示命令处理结果，
ARM/DISARM 最终状态必须继续通过飞控状态确认。
```

---

## 9. OFFBOARD 基础能力

当前已经实机验证：

```text
[VERIFIED]
Jetson 通过 pymavlink 连续发送 setpoint，
PX4 可以进入 OFFBOARD。
```

已验证：

```text
[VERIFIED]
OFFBOARD + ARM
```

曾使用约：

```text
[OBSERVED]
10 Hz setpoint stream
```

成功保持 OFFBOARD。

正式 FlightController 后台发送频率属于软件设计：

```text
[PROPOSED]
10-20 Hz
```

最终值以 `FLIGHT_CONTROL_API.md` 为准。

---

## 10. 电机链路验证

台架测试条件：

```text
[VERIFIED]
四个螺旋桨已拆除。
飞行电池通过 Power Module 接入。
```

已经验证：

```text
[VERIFIED]
Jetson
 -> pymavlink
 -> UART
 -> PX4
 -> ESC
 -> 4 motors
```

在低推力台架测试中四个电机均能响应。

历史上曾出现电机不转：

```text
[VERIFIED - HISTORICAL]
当时飞行电池未连接，ESC 没有主动力电源。
```

不得把该现象写成：

```text
“因为 thrust < MPC_THR_MIN 所以电机不转”
```

该因果关系未专项验证。

---

## 11. RC 输入

当前：

```text
[VERIFIED] COM_RC_IN_MODE = 3
```

项目保留实体遥控器作为人工控制/接管手段。

当前 RC 接收链路已实机验证：

```text
[VERIFIED]
input_source  = SBUS
channel_count = 18
rc_lost       = false
rc_failsafe   = false
```

一次观测：

```text
[OBSERVED]
RSSI = 45
frame_drop_count = 0
```

---

## 12. RC 主通道映射

当前：

```text
[VERIFIED]
CH1 = Roll
CH2 = Pitch
CH3 = Throttle
CH4 = Yaw
```

飞行模式通道：

```text
[VERIFIED] RC_MAP_FLTMODE = 5
```

因此 CH5 作为飞行模式选择通道。

---

## 13. RC 飞行模式槽位

当前：

```text
[VERIFIED]
COM_FLTMODE1 = 8
COM_FLTMODE2 = -1
COM_FLTMODE3 = -1
COM_FLTMODE4 = 2
COM_FLTMODE5 = -1
COM_FLTMODE6 = 5
```

当前有效槽位：

```text
Slot 1 -> Stabilized
Slot 4 -> Position
Slot 6 -> Return
```

独立 Offboard RC 开关：

```text
[VERIFIED] RC_MAP_OFFB_SW = 0
```

即当前没有专门的 Offboard RC 开关。

---

## 14. RC Loss Failsafe

当前：

```text
[VERIFIED] COM_RC_LOSS_T  = 0.5 s
[VERIFIED] COM_FAIL_ACT_T = 5.0 s
[VERIFIED] NAV_RCL_ACT    = 2
[VERIFIED] COM_RCL_EXCEPT = 0
```

配置层面：

```text
[VERIFIED]
RC loss 最终配置动作 = Return
```

且 Offboard 当前没有被排除在 RC-loss failsafe 之外。

但是：

```text
[UNKNOWN]
真实飞行 RC-loss -> RTL 行为尚未验证。
```

当前 GPS 尚无 3D Fix，因此不能写：

```text
“RC 丢失已经验证可以安全返航”
```

---

## 15. Offboard Loss Failsafe

当前：

```text
[VERIFIED] COM_OF_LOSS_T  = 1.0 s
[VERIFIED] COM_OBL_RC_ACT = 0
```

当前配置的 Offboard-loss fallback 为 Position。

```text
[SELECTED POLICY / NO PARAMETER CHANGE]
保留 1.0 s 后尝试 Position。
```

但：

```text
[UNKNOWN]
真实飞行中的 Offboard-loss 行为尚未验证。
```

当前没有可靠水平位置源，因此禁止把“参数配置存在”写成“掉线后一定安全定点悬停”。

2026-08-08 四桨拆除、`armed=False`、零速度 Offboard 的 UART 句柄关闭注入中，停止 setpoint stream 约 3 s 后重新连接仍观察到 OFFBOARD；探针随后在确认未解锁后请求并确认 STABILIZED。该未解锁台架结果不等于已验证或否定已解锁/空中 `COM_OF_LOSS_T / COM_OBL_RC_ACT` 行为。

---

## 16. RC Override

当前：

```text
[VERIFIED 2026-08-08] COM_RC_OVERRIDE = 3
[VERIFIED] COM_RC_STICK_OV = 30.0
```

当前：

```text
Auto stick override     = enabled
Offboard stick override = enabled
```

参数已重新读取确认，但对应 RC stick takeover 尚未完成拆桨行为验证；当前无可靠水平位置估计，也不得据此宣称 Position takeover 已具备带桨实飞条件。

2026-08-08 拆桨、4S 供电、`armed=False` 的零速度 Offboard 测试中，右摇杆 CH1 从约 1501 移动到 1999（最大偏差 498），PX4 未退出 Offboard。探针随后主动返回 STABILIZED 并安全关闭。该结果只证明“未解锁状态未触发 override”，不能证明 `COM_RC_OVERRIDE=3` 在已解锁状态失效。

同日确认 CH5 物理模式开关低位约 999 对应 STABILIZED，高位约 1999 对应 RTL。在四桨拆除、`armed=False`、零速度 Offboard 中，CH5 切到高位后约 4.0 s 使 PX4 从 Offboard 进入 RTL；正式控制器随后停止 sender、确认未解锁并关闭，CH5 回低位后恢复 STABILIZED。

```text
[VERIFIED PROP-OFF / DISARMED]
Physical RC mode switch can exit Offboard.

[NOT FLIGHT VERIFIED]
Armed/airborne RTL takeover and navigation behavior.
```

```text
[GPS-BATCH / NOT FLIGHT VERIFIED]
已解锁 RC stick takeover 需要有效水平估计，当前并入 GPS/HOME 后续批次。
```

---

## 17. Arm / Disarm RC 设置

当前：

```text
[VERIFIED] RC_MAP_ARM_SW   = 0
[VERIFIED] MAN_ARM_GESTURE = 1
```

即：

```text
没有专用 Arm/Disarm RC 开关。
允许 RC 摇杆 Arm/Disarm gesture。
```

另外：

```text
[VERIFIED 2026-08-08] COM_DISARM_MAN = 0
```

参数已重新读取确认；降低手动推力模式中误触空中 Disarm 的风险。PX4 v1.17 官方定义明确限定为 MC 手动推力模式中的“空中”手动 Disarm；落地后的正常解除武装不等价于该保护。

```text
[NOT BENCH-VERIFIABLE]
地面拆桨测试不能制造“空中”状态，因此不能验证 COM_DISARM_MAN=0 的核心保护语义。
后续仅在正式带桨飞行准入/测试方案中审查，不通过关闭 landed 检查或伪造 airborne 状态验证。
```

官方语义来源：<https://docs.px4.io/v1.17/en/advanced_config/prearm_arm_disarm>

---

## 18. Kill Switch

当前：

```text
[VERIFIED 2026-08-08] RC_MAP_KILL_SW = 6
```

即 Microzone 6C-MINI 的 CH6 已映射为独立 RC Kill Switch。已观察 CH6 低位约 999、高位约 1999。2026-08-08 在四桨全部拆除、4S 动力供电条件下验证：正常 ARM 后四电机启动，CH6 拨至高位后四电机立即全部停止，PX4 进入 Flight Termination 并确认 `armed=False`；CH6 回低位后恢复 STABILIZED / Standby。

```text
[VERIFIED PROP-OFF BEHAVIOR]
CH6 motor-level Kill response
```

若未来配置：

```text
必须拆桨
-> 配置
-> 验证开关方向
-> 验证误触风险
-> 再考虑飞行测试
```

---

## 19. 自动 Disarm

当前：

```text
[VERIFIED] COM_DISARM_LAND  = 2.0 s
[VERIFIED] COM_DISARM_PRFLT = 10.0 s
```

因此：

```text
落地被 PX4 判定后约 2 s 自动 Disarm。

Arm 后如果约 10 s 内没有起飞，
PX4 可以自动重新 Disarm。
```

FlightController 不得假设：

```text
arm() 成功后会永久保持 Armed。
```

---

## 20. Arming 相关参数

当前：

```text
[VERIFIED] COM_ARMABLE    = 1
[VERIFIED] COM_ARM_WO_GPS = 1
```

当前固件执行：

```text
param show COM_ARM_ON_BOOT
```

未返回该参数；`param show COM_ARM*` 中也未包含它。

因此：

```text
[VERIFIED]
当前 PX4 1.17.0 实机参数集中未发现 COM_ARM_ON_BOOT。
```

`COM_ARM_WO_GPS = 1` 不等于：

```text
“无 GPS 也能安全执行 Position / RTL / 自主水平飞行”
```

---

## 21. 电池硬件

飞行电池：

```text
[VERIFIED]
4S 3300 mAh LiPo
```

供电：

```text
Battery
 -> Power Module
 -> Pixhawk POWER
```

当前：

```text
[VERIFIED] BAT1_SOURCE = 0
```

---

## 22. 电池参数

当前：

```text
[VERIFIED] BAT1_V_CHANNEL = 8
[VERIFIED] BAT1_V_DIV     = 18.0
[VERIFIED] BAT1_V_CHARGED = 4.05
[VERIFIED] BAT1_V_EMPTY   = 3.60
[VERIFIED] BAT1_CAPACITY  = -1
[VERIFIED] BAT1_R_INTERNAL = 0
[VERIFIED] BAT1_A_PER_V   = 36.3675
[VERIFIED] BAT1_I_CHANNEL = -1
[VERIFIED] BAT1_N_CELLS   = 4
```

电池铭牌容量：

```text
[VERIFIED] 3300 mAh
```

电池铭牌同时给出：型号 `AG3300304X605`、`4S1P`、额定电压 `14.8 V`、充电限制电压 `16.8 V`、额定能量 `48.84 Wh`、放电倍率 `30C`。这些铭牌值不替代 Power Module 电压校准。

参数语义补充：`BAT1_V_CHARGED=4.05` 与 `BAT1_V_EMPTY=3.60` 是 PX4 剩余电量估算使用的单节、带载电压端点，不是充电器所说的 4.20 V 开路满电上限或绝对放电极限。`BAT1_I_CHANNEL=-1` 表示使用飞控板默认电流 ADC 通道，不表示关闭电流测量。

2026-08-08 用户明确选择“不使用电流，以电压为电量，每节最低阈值为 3.6 V”，并逐项授权以下修改：

```text
[VERIFIED WRITE + READBACK]
BAT1_CAPACITY   : 3000 -> -1
BAT1_R_INTERNAL:   -1 -> 0
target         : SYS/COMP 1/1
armed          : false
```

`BAT1_CAPACITY=-1` 使剩余电量估算不再使用容量/电流积分；`BAT1_R_INTERNAL=0` 关闭基于电流的负载压降补偿。因此电流遥测和 `current_consumed` 仍可用于诊断，但不再决定 `battery_remaining`；未校准的电流不得用于高精度功耗或续航估算，基于容量的剩余时间也不再可用。

在当前端点下，线性电压映射的近似阈值为：

```text
remaining   per-cell voltage   4S pack voltage
100%        4.050 V            16.200 V
12%         3.654 V            14.616 V
 5%         3.623 V            14.490 V
 3%         3.614 V            14.454 V
 0%         3.600 V            14.400 V
```

这些是 PX4 电压估算端点对应关系，不是充电器开路电压表，也不能替代带载实飞观察。关闭负载补偿后，大电流造成的瞬时压降可能使百分比和告警提前下降。

---

## 23. 电池电压校准

历史问题：

```text
BAT1_V_CHANNEL 设置不正确
-> MAVLink 曾出现约 65.53 V 异常值
```

后续 ADC 检查确认：

```text
[VERIFIED]
battery voltage ADC channel = 8
```

设置：

```text
BAT1_V_CHANNEL = 8
BAT1_V_DIV     = 18.0
```

后：

```text
[VERIFIED]
PX4 电池总电压与外部电池检测器读数一致。
```

Power Module-only + Jetson TELEM2 场景曾读取：

```text
[VERIFIED]
voltage_battery = 15.363 V
```

并由外部检测器交叉确认。

因此：

```text
[VERIFIED]
Battery voltage telemetry = PASS
```

---

## 24. 电流测量

Power Module-only + Jetson 场景曾读取：

```text
[OBSERVED]
current_battery ≈ 0.76 A
```

其他观测也出现过约 0.8 A。

但是：

```text
[UNKNOWN]
BAT1_A_PER_V = 36.3675 的实际电流测量精度
尚未通过独立电流表校准。
```

因此：

```text
电压测量：已验证
电流测量：可读，但精度未验证
```

不得使用当前电流数据作为高精度功耗/续航计算依据。

2026-08-08 正式 FlightController 做了 5 s 只读复测：10 个样本电压 `15.768-15.813 V`、电流 `0.66-0.99 A`，但 PX4 `battery_remaining` 全部为 `0%`。进一步读取 `BATTERY_STATUS` 得到：

```text
[OBSERVED / NOT TRUSTED AS PHYSICAL SOC]
current_consumed = 3265 mAh
BAT1_CAPACITY    = 3000 mAh
battery_remaining = 0%
charge_state       = 4 (Emergency)
fault_bitmask      = 0
```

这证明 Python 没有把百分比算错：PX4 的容量积分已经超过配置容量，因而报告 0%。但当时的证据不能区分“本次长时间持续供电累计到 3265 mAh”和“未校准电流导致积分过快”；该次只读诊断未修改任何电池参数。

随后按安全流程将 Pixhawk/ESC 完整断电约 10 s，并在 USB 断开、Jetson 独立供电条件下重新连接 4S。重启后 30 s 只读采样得到：

```text
[VERIFIED AFTER FULL POWER CYCLE]
15 BATTERY_STATUS samples
voltage          = 15.759-15.783 V
current          = 0.71-0.78 A
current_consumed = 8 -> 14 mAh over 28 s
battery_remaining = 77-78%
charge_state      = 1 (OK)
fault_bitmask     = 0
```

因此此前 0% 已确认来自同一次长时间上电会话的容量积分饱和；完整断电后累计量和百分比恢复。28 s 内增加约 6 mAh，对应平均约 0.77 A，与当前遥测电流内部一致，但这仍不是独立仪表校准，不能据此宣布 `BAT1_A_PER_V` 绝对精度已验证。

改为纯电压策略并读回参数后，未重启条件下完成 12 s 只读观察：

```text
[VERIFIED IMMEDIATE RUNTIME OBSERVATION]
60 SYS_STATUS samples
voltage           = 15.604-15.779 V
current           = 0.40-0.98 A (diagnostic only; uncalibrated)
current_consumed  = 576 mAh at final BATTERY_STATUS
battery_remaining = 70-71%
charge_state      = 1 (OK)
fault_bitmask     = 0
armed             = false
```

随后用户将 4S 完整断开至少 10 s 并重新上电。重启后的参数读回和 30 s 只读采样得到：

```text
[VERIFIED AFTER VOLTAGE-ONLY POLICY POWER CYCLE]
target                  = SYS/COMP 1/1
armed                   = false throughout
BAT1_CAPACITY           = -1
BAT1_R_INTERNAL         = 0
BAT1_V_EMPTY            = 3.60
BAT1_V_CHARGED          = 4.05
151 SYS_STATUS samples
15 BATTERY_STATUS samples
voltage                 = 15.459-15.716 V
current                 = 0.28-1.15 A (diagnostic only; uncalibrated)
current_consumed        = 49 -> 54 mAh
battery_remaining       = 65-66%
charge_state            = 1 (OK)
fault_bitmask           = 0
time_remaining          = 0 s / unavailable under capacity-disabled policy
```

两项修改已通过完整断电后的持久化验证。`current_consumed` 仍会作为诊断量增长，但不再决定剩余百分比；纯电压电量策略的配置与重启验收完成。12%/5%/3% 在真实带载飞行中的触发行为及自动低电动作仍属于后续安全飞行验收。

---

## 25. Power Module-only 与 USB 调试状态

真实飞行供电参考场景：

```text
USB disconnected
Power Module powering Pixhawk
Jetson <-> Pixhawk TELEM2
```

该场景下：

```text
[VERIFIED]
MAVLink heartbeat 正常
battery voltage 正常
battery current 有数据
battery remaining 有数据
```

当前实机曾观察：

```text
[OBSERVED]
USB + Power Module 同时连接时，
battery_status / connected / power-valid 等状态
可能与 Power Module-only 场景表现不同。
```

这不能推广成：

```text
“Pixhawk 接 USB 时电池信息一定错误”
```

当前新增结论同样不能推广成“15.8 V 就等于某个固定百分比”；在容量积分、电流校准和带载电压模型完成验证前，必须同时保留原始电压、PX4 百分比及其可信度状态。

---

## 26. Battery Failsafe

当前：

```text
[VERIFIED] BAT_LOW_THR     = 0.12
[VERIFIED] BAT_CRIT_THR    = 0.05
[VERIFIED] BAT_EMERGEN_THR = 0.03
[VERIFIED] COM_LOW_BAT_ACT = 0
```

当前阈值：

```text
Low       = 12%
Critical  = 5%
Emergency = 3%
```

当前没有配置基于这些电量等级的自动 Return / Land 动作。

因此：

```text
[REVIEW REQUIRED]
1. 12% / 5% / 3% 是否适合当前 4S 3300mAh 实机。
2. 是否需要启用低电量自动 Return / Land。
```

尚未通过真实飞行放电曲线验证。

应用层现已直接暴露 PX4 `SYS_STATUS` 的电压、电流和 `battery_remaining`，并为电池消息维护独立时间戳/新鲜度。FlightController 不按电压自行重算百分比；电压电量策略由 PX4 参数实现。该软件补全与参数修改不等于阈值带载验证或自动低电动作已经完成。

---

## 27. Data Link Loss

当前：

```text
[VERIFIED] NAV_DLL_ACT = 0
```

当前 Data Link Loss 自动动作未启用。

注意：

```text
Data Link Loss != Offboard Loss
```

当前 Offboard-loss 另有：

```text
COM_OF_LOSS_T  = 1.0
COM_OBL_RC_ACT = 0
```

当前正式控制链为 Jetson Offboard + 独立 RC，QGroundControl 不要求持续在线；Offboard stream loss 与 RC loss 已有各自独立策略。因此：

```text
[SELECTED POLICY / NO PARAMETER CHANGE]
保留 NAV_DLL_ACT = 0。
```

这表示不为 GCS 断链叠加另一项自动动作，不表示关闭 Offboard-loss 或 RC-loss 保护。

---

## 28. 推力参数

当前：

```text
[VERIFIED] MPC_THR_MIN   = 0.12
[VERIFIED] MPC_THR_HOVER = 0.50
[VERIFIED] MPC_THR_MAX   = 1.00
```

其中：

```text
MPC_THR_HOVER = 0.50
```

仅代表当前 PX4 参数值。

```text
[UNKNOWN]
当前整机真实悬停推力尚未实飞校准。
```

---

## 29. PX4 速度限制

当前：

```text
[VERIFIED]
MPC_XY_VEL_MAX    = 12.0 m/s
MPC_Z_VEL_MAX_UP  = 3.0 m/s
MPC_Z_VEL_MAX_DN  = 1.5 m/s
```

这些是当前 PX4 控制器限制参数，不是项目上层算法的推荐速度。

正式软件还应存在更保守的：

```text
[DESIGN]
FlightController software safety limits
```

具体数值在 `FLIGHT_CONTROL_API.md` 中确定。

---

## 30. PX4 角速度限制

当前：

```text
[VERIFIED]
MC_ROLLRATE_MAX  = 220 deg/s
MC_PITCHRATE_MAX = 220 deg/s
MC_YAWRATE_MAX   = 200 deg/s
```

这些是 PX4 当前限制参数，不应直接作为自主任务推荐角速度。

---

## 31. Magnetometer

当前存在两个 `sensor_mag` 实例。

### 外置磁力计

```text
[VERIFIED]
device_id       = 73225
CAL_MAG0_ID     = 73225
CAL_MAG0_PRIO   = 75
CAL_MAG0_ROT    = 0
error_count     = 0
```

物理安装：

```text
[VERIFIED]
GPS / Compass 模块箭头朝机头正前方。
```

当前 PX4：

```text
[VERIFIED]
vehicle_magnetometer.device_id = 73225
```

因此当前实际选中外置磁力计 `73225`。

### 内置磁力计

```text
[VERIFIED]
device_id       = 396321
CAL_MAG1_ID     = 396321
CAL_MAG1_PRIO   = 0
CAL_MAG1_ROT    = -1
```

当前：

```text
[VERIFIED]
priority = 0
```

因此该磁力计当前被禁用为正常融合来源。

它仍然发布 raw `sensor_mag` 数据。

曾观察：

```text
[OBSERVED]
error_count = 1
```

当前仍在线。

---

## 32. Accelerometer

当前有两个 `sensor_accel` 实例：

```text
[VERIFIED]
Accel 0 device_id = 4259850
Accel 1 device_id = 2490378
```

对应：

```text
[VERIFIED]
CAL_ACC0_ID = 4259850
CAL_ACC1_ID = 2490378
CAL_ACC2_ID = 0
CAL_ACC3_ID = 0
```

当前两只：

```text
[VERIFIED]
error_count = 0
clip_counter = [0, 0, 0]
```

静止放平时曾观察：

```text
[OBSERVED]
X/Y 接近 0
Z 约 -10 m/s²
```

---

## 33. Gyroscope

当前：

```text
[VERIFIED]
Gyro 0 device_id = 4325386
Gyro 1 device_id = 2490378
```

对应：

```text
[VERIFIED]
CAL_GYRO0_ID = 4325386
CAL_GYRO1_ID = 2490378
CAL_GYRO2_ID = 0
CAL_GYRO3_ID = 0
```

当前两只：

```text
[VERIFIED]
error_count = 0
clip_counter = [0, 0, 0]
```

静止时：

```text
[OBSERVED]
角速度均接近 0。
```

---

## 34. 当前主 IMU

当前 `sensor_selection`：

```text
[VERIFIED]
accel_device_id = 4259850
gyro_device_id  = 4325386
```

因此：

```text
[VERIFIED]
当前主 Accelerometer = 4259850
当前主 Gyroscope     = 4325386
```

该组合对应 `vehicle_imu` instance 0。

---

## 35. IMU Preflight 状态

历史上曾出现：

```text
[OBSERVED - HISTORICAL]
High Accelerometer Bias
```

之后进行了校准、水平静置和重启。

当前实机：

```text
[VERIFIED]
commander check
-> Preflight check: OK
```

禁止为了避免未来 Bias 报错而预先放宽 IMU / EKF 安全阈值。

---

## 36. GPS 配置

当前：

```text
[VERIFIED]
GPS_1_CONFIG   = 201
GPS_1_PROTOCOL = 1
SER_GPS1_BAUD  = 0
GPS_1_GNSS     = 0
```

实际运行：

```text
[VERIFIED]
Main GPS
protocol         = UBX
runtime port     = /dev/ttyS0
runtime baudrate = 38400
position rate    = 5.00 Hz
velocity rate    = 5.00 Hz
publication rate = 5.00 Hz
```

必须区分：

```text
SER_GPS1_BAUD = 0      # 参数为 Auto
runtime baud  = 38400  # 当前实际运行波特率
```

---

## 37. GPS 当前定位状态

当前：

```text
[VERIFIED]
fix_type        = 0
satellites_used = 0
vel_ned_valid   = false
```

因此：

```text
[VERIFIED]
GPS 模块通信正常。
```

但：

```text
[UNKNOWN]
室外 3D GNSS Fix 尚未验证。
[UNKNOWN]
真实定位精度尚未验证。
```

只能写：

```text
“GPS 驱动/模块通信正常，当前无有效定位。”
```

---

## 38. Estimator 当前限制

当前没有已经验证的：

```text
Optical Flow
VIO
External Vision
```

同时 GPS：

```text
fix_type = 0
```

因此当前没有已经验证的可靠水平位置/速度来源。

所以：

```text
[UNKNOWN / NOT FLIGHT VERIFIED]
horizontal velocity control
horizontal position control
position hold
autonomous horizontal navigation
person-following flight
```

不得通过 Force Arm、关闭 EKF 或降低 position checks 来绕过。

---

## 39. 当前配置安全审查清单

以下不是“参数错误”，而是已经确认的待决安全设计项：

```text
[SELECTED] MAV_1_FLOW_CTRL = 2
保留 PX4 Auto-detected；当前链路无自动检测失败证据。

[VERIFIED PARAMETER] COM_RC_OVERRIDE = 3
[GPS-BATCH / NOT FLIGHT VERIFIED] 已解锁 stick takeover 行为。

[VERIFIED PARAMETER] RC_MAP_KILL_SW = 6
[VERIFIED PROP-OFF] CH6 电机级 Kill 响应。

[VERIFIED PARAMETER] COM_DISARM_MAN = 0
[NOT BENCH-VERIFIABLE] 该参数约束空中手动 Disarm，地面拆桨测试不构成行为验证。

[REVIEW REQUIRED] COM_LOW_BAT_ACT = 0
当前低电量只配置 Warning，不自动 Return/Land。

[REVIEW REQUIRED] BAT thresholds = 12% / 5% / 3%
需要结合真实电池和飞行放电曲线决定。

[SELECTED] NAV_DLL_ACT = 0
正式控制链不依赖 GCS 持续在线；Offboard/RC loss 分别处理。
```

未单独确认前，Coding Agent 禁止修改仍为 `[REVIEW REQUIRED]` 的电池参数。

---

## 40. 当前明确未验证的能力

```text
[UNKNOWN / NOT FLIGHT VERIFIED]

GPS outdoor 3D fix
GPS positioning accuracy

horizontal velocity flight
horizontal position flight
Position hold

real hover thrust

autonomous takeoff
autonomous landing

RC-loss real-flight RTL
Offboard-loss real-flight behavior
Data-link-loss real-flight behavior

current sensor accuracy
real battery endurance

person-following flight
obstacle-avoidance flight
```

---

## 41. FlightController 与 PX4 参数边界

FlightController 应：

```text
适配当前 PX4
```

而不是：

```text
为了代码方便重配置 PX4
```

普通 Python 启动代码不得自动写入：

```text
battery calibration
sensor calibration
EKF safety
arming checks
flight tuning
failsafe actions
RC safety parameters
```

软件层可以管理：

```text
Jetson router TCP endpoint
router-owned serial device / baud deployment config
heartbeat timeout
Offboard sender rate
command watchdog
software velocity limits
software yaw-rate limits
```

### 41.1 当前值冲突已只读消解

2026-08-09 最新交接记录报告：

```text
COM_RC_OVERRIDE = 1
COM_DISARM_MAN  = 1
RC_MAP_KILL_SW  = 0
BAT1_CAPACITY   = 3000
```

2026-08-09 通过 `tcp:127.0.0.1:5760 -> mavlink-routerd -> /dev/ttyTHS1`
重新发送只读 `PARAM_REQUEST_READ`，实机返回：

```text
COM_RC_OVERRIDE = 3
COM_DISARM_MAN  = 0
RC_MAP_KILL_SW  = 6
BAT1_CAPACITY   = -1
```

`COM_RC_OVERRIDE` 与 `RC_MAP_KILL_SW` 的 `PARAM_VALUE.param_type=6`
（MAV_PARAM_TYPE_UINT32），原始 float 载荷 `4.2039e-45` 与 `8.40779e-45` 按
MAVLink bytewise encoding 分别解码为整数 `3` 与 `6`。本次未发送 `PARAM_SET`，未修改参数。
交接记录中的 `1 / 1 / 0 / 3000` 未在本次回读中复现，保留为已被当前实机证据取代的历史冲突来源。

---

## 42. 当前关键参数速查

本节以 2026-08-08 完整快照为基础；41.1 所列 RC 与 `BAT1_CAPACITY` 已于
2026-08-09 重新只读确认。参数确认不等于相关空中行为或 failsafe 行为已经验证。

```text
# Firmware
PX4_VERSION       = 1.17.0 stable
PX4_HW            = PX4_FMU_V6C

# MAVLink / UART
MAV_SYS_ID         = 1
MAV_COMP_ID        = 1
MAV_1_CONFIG       = 102
MAV_1_MODE         = 2
MAV_1_RATE         = 0
MAV_1_FORWARD      = 0
MAV_1_FLOW_CTRL    = 2       # SELECTED: RETAIN AUTO-DETECTED
SER_TEL2_BAUD      = 921600

# RC
COM_RC_IN_MODE     = 3
RC_MAP_FLTMODE     = 5
RC_MAP_OFFB_SW     = 0
RC_MAP_ARM_SW      = 0
RC_MAP_KILL_SW     = 6       # PARAM + PROP-OFF MOTOR-LEVEL VERIFIED
MAN_ARM_GESTURE    = 1
COM_RC_OVERRIDE    = 3       # PARAM VERIFIED; TAKEOVER TEST PENDING
COM_RC_STICK_OV    = 30.0

# RC failsafe
COM_RC_LOSS_T      = 0.5
COM_FAIL_ACT_T     = 5.0
NAV_RCL_ACT        = 2
COM_RCL_EXCEPT     = 0

# Offboard / data link failsafe
COM_OF_LOSS_T      = 1.0
COM_OBL_RC_ACT     = 0
NAV_DLL_ACT        = 0       # SELECTED: GCS LINK NOT REQUIRED CONTROL CHAIN

# Disarm
COM_DISARM_MAN     = 0       # PARAM VERIFIED; AIRBORNE-ONLY BEHAVIOR NOT BENCH-VERIFIABLE
COM_DISARM_LAND    = 2.0
COM_DISARM_PRFLT   = 10.0

# Arming
COM_ARMABLE        = 1
COM_ARM_WO_GPS     = 1

# Battery
BAT1_SOURCE        = 0
BAT1_V_CHANNEL     = 8
BAT1_V_DIV         = 18.0
BAT1_V_CHARGED     = 4.05
BAT1_V_EMPTY       = 3.60
BAT1_CAPACITY      = -1      # VOLTAGE-ONLY SOC; CURRENT INTEGRATION DISABLED
BAT1_R_INTERNAL    = 0       # CURRENT-BASED LOAD COMPENSATION DISABLED
BAT1_A_PER_V       = 36.3675
BAT1_I_CHANNEL     = -1
BAT1_N_CELLS       = 4

# Battery failsafe
BAT_LOW_THR        = 0.12
BAT_CRIT_THR       = 0.05
BAT_EMERGEN_THR    = 0.03
COM_LOW_BAT_ACT    = 0       # REVIEW REQUIRED

# Multicopter thrust
MPC_THR_MIN        = 0.12
MPC_THR_HOVER      = 0.50
MPC_THR_MAX        = 1.00

# Airframe / motor allocation (read-only verified 2026-08-08)
SYS_AUTOSTART       = 4019
CA_AIRFRAME         = 0
CA_ROTOR_COUNT      = 4
COM_MOT_TEST_EN     = 1
PWM_MAIN_FUNC1      = 101
PWM_MAIN_FUNC2      = 102
PWM_MAIN_FUNC3      = 103
PWM_MAIN_FUNC4      = 104

# Velocity limits
MPC_XY_VEL_MAX     = 12.0
MPC_Z_VEL_MAX_UP   = 3.0
MPC_Z_VEL_MAX_DN   = 1.5

# Rate limits
MC_ROLLRATE_MAX    = 220
MC_PITCHRATE_MAX   = 220
MC_YAWRATE_MAX     = 200

# Magnetometers
CAL_MAG0_ID        = 73225
CAL_MAG0_PRIO      = 75
CAL_MAG0_ROT       = 0

CAL_MAG1_ID        = 396321
CAL_MAG1_PRIO      = 0
CAL_MAG1_ROT       = -1

# Accelerometers
CAL_ACC0_ID        = 4259850
CAL_ACC1_ID        = 2490378

# Gyroscopes
CAL_GYRO0_ID       = 4325386
CAL_GYRO1_ID       = 2490378

# GPS
GPS_1_CONFIG       = 201
GPS_1_PROTOCOL     = 1
SER_GPS1_BAUD      = 0
GPS_1_GNSS         = 0
```

---

## 43. 当前审计结论

```text
PX4 / UART / MAVLink baseline      [VERIFIED]
Jetson <-> Pixhawk communication   [VERIFIED]
Normal ARM / DISARM                [VERIFIED]
OFFBOARD entry                     [VERIFIED]
OFFBOARD + ARM                     [VERIFIED]
4-motor response                   [VERIFIED]

Battery voltage telemetry          [VERIFIED]
Battery current accuracy           [UNKNOWN]

Magnetometer configuration         [VERIFIED]
Accel / Gyro current status        [VERIFIED]
Commander preflight check          [VERIFIED]

GPS hardware communication         [VERIFIED]
GPS outdoor positioning            [UNKNOWN]

RC input / SBUS                     [VERIFIED]
RC channel mapping                 [VERIFIED]
RC-loss parameter configuration    [VERIFIED]
RC-loss real-flight behavior       [UNKNOWN]

Offboard-loss configuration        [VERIFIED]
Offboard-loss real-flight behavior [UNKNOWN]

Horizontal autonomous flight       [UNKNOWN]
Autonomous takeoff / landing       [UNKNOWN]

Safety configuration               [PARTIAL: BATTERY ACTION/THRESHOLDS PENDING]
```

---

## 44. Coding Agent 最终约束

Coding Agent 可以基于当前配置实现：

```text
connection lifecycle
heartbeat/state monitoring
arm/disarm
Offboard lifecycle
background setpoint sender
command watchdog
software velocity limiting
stop()
FlightController abstraction
mock/unit tests
```

Coding Agent 不得自行：

```text
改变 PX4 failsafe
改变电池校准
改变传感器校准
改变 GPS/EKF 安全要求
Force Arm
关闭 preflight checks
修改 REVIEW REQUIRED 参数
声称未实飞项目已经验证
```

当软件实现需要某个本文档未记录的 PX4 参数时：

```text
停止猜测
-> 请求读取实机参数
-> 审计
-> 再继续实现
```

---

# 审计结果

**PX4_CONFIG.md：实机参数审计完成。**

当前版本可以作为后续开发的 PX4 配置基线，但所有 `[REVIEW REQUIRED]` 项仍需在进入真实飞行安全测试前单独决策。
