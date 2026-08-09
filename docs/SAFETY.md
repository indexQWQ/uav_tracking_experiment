# SAFETY.md

> 状态：**AUDITED**  
> 审计日期：2026-08-09  
> 平台：Jetson Nano + Pixhawk 6C Mini + PX4 1.17.0
>
> 标签：
> - `[VERIFIED]`：当前实机/配置已确认
> - `[OBSERVED]`：实际观察到，但未完成系统性验证
> - `[DESIGN]`：已经确定的安全设计
> - `[DESIGN TARGET]`：已经决定，但尚未在实机修改/验证
> - `[REVIEW REQUIRED]`：进入相应飞行阶段前必须最终决定
> - `[UNKNOWN]`：当前未知
> - `[NOT FLIGHT VERIFIED]`：尚未完成真实飞行验证
>
> **本文件经过安全审计，但不表示全部安全配置已经落地。** 当前仍有 `[DESIGN TARGET]` 和 `[REVIEW REQUIRED]` 项，在完成实机配置和验证前不得进入带桨 Autonomous / Offboard 飞行。
>
> **当前值冲突已只读消解：** 2026-08-09 通过 router TCP 链路重新读取，确认
> `COM_RC_OVERRIDE=3`、`COM_DISARM_MAN=0`、`RC_MAP_KILL_SW=6`、
> `BAT1_CAPACITY=-1`。本次未写入任何 PX4 参数；参数值确认不代表相关空中行为已验证。

---

## 1. 总体原则

控制责任必须保持：

```text
Vision / Mission
      |
      | high-level intent
      v
FlightController
      |
      | MAVLink command / setpoint
      v
PX4
      |
      | stabilization / control allocation / failsafe
      v
ESC / Motor
```

禁止：

```text
Vision -> Motor PWM
Python -> bypass PX4 safety
```

安全优先级：

```text
Human safety
    > Aircraft safety
    > PX4 failsafe / estimator integrity
    > Mission success
    > Tracking continuity
    > Performance / convenience
```

---

## 2. 禁止绕过 PX4 安全检查

正常 ARM 必须使用 PX4 正常 Arming 流程。

禁止把 Force Arm 用作：默认实现、自动重试、ARM 失败快捷修复、实机兜底。

如果 ARM 被拒绝：读取原因 -> 定位真实问题 -> 解决 -> 重新验证。

不得为了测试通过关闭或弱化：

```text
EKF / position checks
GPS-related checks
sensor consistency checks
accelerometer / magnetometer checks
arming checks
failsafe checks
```

---

## 3. 禁止业务层直接控制电机 PWM

业务代码、视觉代码和 Mission 不得提供普通业务接口：

```python
set_motor_pwm(...)
set_motor_output(...)
motor1 = ...
motor2 = ...
```

正式控制链必须经过 FlightController 和 PX4。

---

## 4. 螺旋桨规则

任何地面电机测试：

```text
四个螺旋桨必须全部拆除
```

包括：ARM + motor、OFFBOARD + ARM、推力响应、ESC 响应、电机方向、RC Kill Switch 验证、RC 紧急接管验证。

以下理由均不能作为带桨台架测试依据：

```text
“只转一下”
“推力很低”
“只有一秒”
“只是验证代码”
```

螺旋桨状态未知时，不得建议或执行电机响应测试。

---

## 5. 动力电源与推力测试

必须区分：

```text
Pixhawk powered
ESC / Motor propulsion powered
```

仅 USB 给 Pixhawk 供电时，PX4/MAVLink 可能正常，但 ESC/Motor 主动力可能不存在。因此电机不转时不得直接提高推力。

台架测试必须：拆桨、低推力、短时长、人工观察、明确停止条件、人工终止路径可用。

禁止无人看守、无限循环、自动持续升推力、低推力无响应后直接跳高推力。

---

## 6. ARM / STOP / OFFBOARD EXIT / LAND / DISARM / KILL 必须分离

```text
arm()
    允许动力系统进入可输出状态
    不等于自动起飞

stop()
    运动意图/速度目标归零
    不 DISARM、不 LAND、不退出 Offboard

stop_offboard()
    主动、有计划退出 Offboard 生命周期
    不等于 stop/land/disarm/kill

land()
    请求 PX4 正常受控着陆
    不得实现为 thrust=0

disarm()
    正常解除武装
    普通业务流程只在确认安全地面/已着陆后使用

RC Kill
    最后手段，立即停止 motor output
    飞行中使用可能导致飞机直接坠落
```

---

## 7. Offboard 连续控制

PX4 1.17 Offboard 的官方基线：

```text
proof-of-life / setpoint rate > 2 Hz
进入 Offboard 前持续发送 > 1 s
```

具体 sender rate、pre-stream、command timeout 以 `FLIGHT_CONTROL_API.md` 和 flight config 为准。

禁止将 Offboard sender 绑定到 YOLO FPS，也禁止只发送一次 setpoint 后等待。

---

## 8. Command Watchdog

Watchdog 处理的是：Mission/视觉停止刷新 command，但 FlightController 和 MAVLink 链路仍正常。

此时：

```text
desired velocity -> 0
desired yaw_rate -> 0
sender continues
```

Watchdog 不执行 DISARM、Kill，也不关闭 PX4 failsafe。

2026-08-08 在四桨拆除、`armed=False`、健康 UART 链路下，以 0.05 m/s 前向期望验证：首次非零 setpoint 在更新后 0.019 s 送入 backend，配置 timeout 为 0.5 s，更新后 0.523 s 首次自动发送零 setpoint；归零前连续发送 10 次非零 setpoint，归零后 sender 继续发送至少 3 次零 setpoint，heartbeat/control state 保持健康。该结果只验证应用层 watchdog 的发送行为，不验证带桨飞行的停止距离、姿态响应或制动效果。

---

## 9. 链路失效与 Watchdog 必须分开

Watchdog 归零只有在 MAVLink 链路仍能发送时才有意义。

如果发生：

```text
UART write failure
MAVLink link lost
sender failed
heartbeat/control link stale
```

必须：

```text
connection/control state -> ERROR
不得声称 stop() 已送达
不得声称无人机已经停止
向 Mission / caller 暴露明确 FlightControlError
保留必要诊断
不得通过 Python 绕过 PX4 failsafe
```

最终飞机行为取决于已经配置并验证的 PX4 failsafe。尚未验证时必须写 `[NOT FLIGHT VERIFIED]`，不得猜测。

当前 router 架构还必须区分：

```text
FlightController -> local TCP -> mavlink-routerd
mavlink-routerd  -> TELEM2 UART -> PX4
mavlink-routerd  -> UDP/Wi-Fi -> QGroundControl
```

FlightController TCP、router 进程、UART 或 Jetson 任一关键环节失效，都可能使
Offboard stream 到不了 PX4。此时不得声称 watchdog zero 已送达；QGC Wi-Fi 断开本身
则不等于 FlightController 本地 TCP 或 UART 已断开。router 的 systemd 自启、Jetson
重启后服务恢复、QGC 自动重连与本地 PX4 heartbeat 已于 2026-08-09 验证；这只证明
通信部署恢复，不证明 Offboard-loss 或其他空中 failsafe 行为。

2026-08-08 在四桨拆除、`armed=False`、零速度 Offboard 条件下，关闭 Jetson 进程持有的 UART 句柄后，真实 pymavlink 把串口写异常静默转换为 `portdead=True`。PymavlinkBackend 已增加显式检测，实测 sender 上报 `OffboardSenderError <- BackendConnectionError`，公开控制接口上报 `FlightControlError`，connection state 转为 `ERROR`；不得把这类故障误报成 `stop()` 已送达。

同次未解锁台架测试在断流约 3 s 后重新连接仍观察到 OFFBOARD，随后在确认 `armed=False` 后主动请求并确认 STABILIZED。该现象只记录未解锁台架事实，不验证、也不能预测已解锁/空中 Offboard-loss fallback。

---

## 10. Offboard-loss Failsafe

2026-08-09 当前回读（与 2026-08-08 回读一致）：

```text
[VERIFIED PARAMETER / SELECTED POLICY]
COM_OF_LOSS_T  = 1.0 s
COM_OBL_RC_ACT = 0   # Position
```

即当前配置意图为：

```text
Offboard stream lost
 -> wait 1.0 s
 -> Position
```

但当前：

```text
[VERIFIED]
GPS fix = 0
No Optical Flow
No VIO
No External Vision Position
```

因此：

```text
[NOT FLIGHT VERIFIED]
当前 Offboard-loss -> Position 的真实飞行安全性

[SELECTED, NOT FLIGHT VERIFIED]
最终策略保留 Position；真实行为并入有效导航条件下的 GPS 批次
```

不得把当前 Position fallback 写成“已验证安全”。

---

## 11. stop_offboard() fallback

正常主动退出 Offboard 与意外 Offboard loss 是两类事件。

`stop_offboard()` 的最终 fallback：

```text
[SELECTED SOFTWARE POLICY]
POSCTL
```

该策略只适用于正常主动退出，不等于已经确定 PX4 Offboard-loss failsafe。由于 POSCTL 依赖位置控制，FlightController 在请求前必须确认水平/垂直 position/velocity validity 均有效，且独立 `ESTIMATOR_STATUS` 未超过配置的 freshness 阈值。条件不满足时必须拒绝退出请求并继续 sender，不能静默切到 Stabilized、Land 或 Return。

安全退出顺序：

```text
sender remains active
 -> request configured fallback
 -> confirm transition
 -> stop Offboard sender
```

模式切换失败时不得先停止 sender。

---

## 12. RC 人工接管

当前系统保留 RC：

```text
[VERIFIED]
COM_RC_IN_MODE = 3
```

不得为了“全自主”自动取消 RC 人工接管能力。

---

## 13. COM_RC_OVERRIDE

2026-08-09 当前回读（与 2026-08-08 回读一致）：

```text
[CURRENT PARAMETER READBACK VERIFIED 2026-08-09]
COM_RC_OVERRIDE = 3
COM_RC_STICK_OV = 30
```

参数已于 2026-08-08 读取确认，并于 2026-08-09 再次只读确认。它启用 Auto 与 Offboard stick override，但当前尚未完成拆桨 RC stick takeover 行为验证。

2026-08-08 的拆桨、`armed=False`、零速度 Offboard 测试中，CH1 从约 1501 移动到 1999，未触发 Offboard 退出；程序随后主动返回 STABILIZED。该未解锁结果不得外推为“已解锁接管无效”，也不得为了完成测试而跳过 CH6、拆桨或人工授权条件。

同日验证 CH5 低位约 999 对应 STABILIZED、高位约 1999 对应 RTL。拆桨、`armed=False`、零速度 Offboard 中，CH5 高位在约 4.0 s 内使 PX4 退出 Offboard 并进入 RTL；CH5 回低位后恢复 STABILIZED。该结果验证物理 RC 模式通道链路，但不验证已解锁/空中 RTL 导航安全。

但是 PX4 RC override 会走 Position 类人工接管路径，而当前没有可靠水平位置估计。因此：

```text
COM_RC_OVERRIDE = 3
```

只代表“已经决定启用 Offboard stick takeover”，不代表当前 Position takeover 已经实飞安全。

带桨 Offboard 前必须：

```text
设置 COM_RC_OVERRIDE=3
拆桨验证 stick takeover
获得适合目标模式的有效估计
再做低风险接管实飞验证
```

---

## 14. COM_DISARM_MAN

2026-08-09 当前回读（与 2026-08-08 回读一致）：

```text
[CURRENT PARAMETER READBACK VERIFIED 2026-08-09]
COM_DISARM_MAN = 0
```

参数已于 2026-08-08 重新读取确认。目的：降低人工接管到 Stabilized/Acro 等模式时误触空中 DISARM 的风险。PX4 v1.17 将其定义为 MC 手动推力模式中的空中手动 Disarm 开关；地面拆桨状态不能验证这一空中保护，且不得通过伪造 airborne 或关闭 landed 检查来强行验证。

官方语义来源：<https://docs.px4.io/v1.17/en/advanced_config/prearm_arm_disarm>

真正需要极端紧急停电机时由独立 RC Kill Switch 负责。

---

## 15. RC Kill Switch

2026-08-09 当前回读（与 2026-08-08 回读一致）：

```text
[CURRENT PARAMETER READBACK VERIFIED 2026-08-09]
RC_MAP_KILL_SW = 6
```

Microzone 6C-MINI 的 CH6 已映射为独立 RC Kill Switch。已观察 CH6 低位约 999、高位约 1999。2026-08-08 在四桨全部拆除、4S 动力供电条件下完成电机级验证：正常 ARM 后四电机启动，CH6 高位使四电机立即全部停止，PX4 进入 Flight Termination 并确认 `armed=False`；CH6 回低位后恢复 STABILIZED / Standby。

因此：

```text
[SAFETY REQUIREMENT]
任何带桨 Autonomous / Offboard 实飞前，
必须配置实体 RC Kill Switch，
并在四桨全部拆除的条件下完成验证。
```

Kill 链路不得依赖 Jetson、Wi-Fi、SSH、QGroundControl 或 Mission code。

具体物理开关和 RC channel：

```text
[VERIFIED]
6C-MINI CH6 高位 -> RC Kill / Flight Termination
CH6 低位 -> Kill 未触发
```

该映射及拆桨电机级停止响应已验证；CH6 仍只作为极端紧急手段。

---

## 16. RC 安全链

预期人工安全链：

```text
第一层：RC stick override / mode takeover
       -> 尽量恢复人工可控飞行

第二层：正常 recovery / Land
       -> 受控结束飞行

最后一层：RC Kill
       -> 立即停止电机
       -> 接受坠落风险
```

Kill 不是首选恢复手段。

---

## 17. RC Loss Failsafe

当前：

```text
[VERIFIED PARAMETER / SELECTED POLICY]
COM_RC_LOSS_T  = 0.5 s
COM_FAIL_ACT_T = 5.0 s
NAV_RCL_ACT    = 2      # Return
COM_RCL_EXCEPT = 0
```

当前最终 RC-loss action 是 Return。

Return 依赖有效位置/Home/导航条件，而当前 GPS 无 Fix 且没有其他水平定位来源。

因此：

```text
[NOT FLIGHT VERIFIED]
RC Loss -> Return 的当前真实飞行安全性

[SELECTED, NOT FLIGHT VERIFIED]
最终策略保留 Return；真实行为并入 HOME/导航有效的 GPS 批次
```

---

## 18. RC Loss / Offboard Loss / GCS Data Link Loss 必须分开

它们不是同一种故障：

```text
RC Loss
Offboard Loss
GCS Data Link Loss
```

可能出现 RC 正常但 Jetson 丢失，也可能 Jetson 正常但 RC 丢失，还可能同时丢失。

安全测试必须分别验证。

---

## 19. GCS Data Link Loss

当前：

```text
[VERIFIED PARAMETER / SELECTED POLICY]
NAV_DLL_ACT = 0
```

即当前 GCS/telemetry Data Link Loss action disabled。

这不等于 Offboard 没有失联保护，因为 Jetson Offboard stream loss 有独立的 `COM_OF_LOSS_T / COM_OBL_RC_ACT`。

当前项目正式控制链不依赖 QGroundControl 始终在线，因此暂不自动把 `NAV_DLL_ACT=0` 判为错误。

项目正式控制链不要求 QGroundControl 持续在线，因此保留该值；这项选择不改变独立的 Offboard-loss 与 RC-loss 保护。

---

## 20. SSH 断线不是 Flight Link 断线

```text
PC -> Jetson
```

与：

```text
Jetson -> Pixhawk
```

是不同链路。

SSH disconnect 不一定意味着 UART/Offboard 断线；但 Jetson power loss、reboot、FlightController crash 或 UART failure 会影响控制。

“SSH 还连着”不能当作飞行安全条件。

---

## 21. 当前定位限制

当前：

```text
[VERIFIED]
GPS fix = 0
No Optical Flow
No VIO
No External Vision Position
```

所以当前不得把以下能力标成飞行可用：

```text
Horizontal Velocity Flight
Horizontal Position Flight
Position Hold
Autonomous Hover
Autonomous Follow
Autonomous Takeoff
Autonomous Landing
```

API 可以实现，但不能据此宣称真实自主飞行安全。

---

## 22. 实现、测试与实飞必须分级

报告必须区分：

```text
IMPLEMENTED
UNIT TESTED
MOCK TESTED
COMMUNICATION VERIFIED
BENCH VERIFIED
FLIGHT VERIFIED
```

不得把“代码写完”写成“飞行验证完成”。

---

## 23. takeoff() 安全门槛

真实起飞前至少确认：

```text
Estimator suitable for requested mode
Flight mode valid
Battery acceptable
RC takeover available
Kill Switch configured/verified
Failsafe reviewed
Motor order/direction correct
Propeller direction correct
Frame orientation correct
Suitable flight area
```

当前：

```text
[NOT FLIGHT VERIFIED]
Autonomous takeoff
```

---

## 24. land() 安全门槛

`land()` 必须请求 PX4 正常受控降落，不得用 `thrust=0` 代替。

着陆状态无法可靠确认时，不得自动 DISARM。

当前：

```text
[NOT FLIGHT VERIFIED]
Autonomous landing
```

---

## 25. 电池安全

当前电池：

```text
[VERIFIED]
4S 3300mAh LiPo
```

电池安全不能只依赖软件 `remaining %`，尤其当前电流测量精度尚未完整校准。

出现明显不合理电压、telemetry 无效、异常发热、鼓包、物理损伤时，应停止高风险测试。

---

## 26. 当前 Battery Failsafe

当前：

```text
[VERIFIED]
BAT_LOW_THR     = 0.12
BAT_CRIT_THR    = 0.05
BAT_EMERGEN_THR = 0.03
COM_LOW_BAT_ACT = 0
```

当前配置重点是电池状态告警，不是已经验证的自动 Return/Land。

FlightController 直接采用 PX4 `SYS_STATUS.battery_remaining`，不在应用层自行计算百分比；同时归一化电压、电流并维护独立 `battery_timestamp`。2026-08-08 用户选择由 PX4 按纯电压估算电量：`BAT1_CAPACITY=-1`、`BAT1_R_INTERNAL=0`、`BAT1_V_EMPTY=3.60`、`BAT1_V_CHARGED=4.05`、4S。电流继续显示但不参与百分比；应用层不得依据未校准电流自行增加自动低电动作。

纯电压估算关闭了电流积分和基于电流的负载压降补偿。其优点是长时间上电累计 mAh 不会再次把合理电压直接耗尽为 0%；代价是大油门瞬时压降可能使百分比和 12%/5%/3% 告警提前触发。参数已经过写入读回和完整断电至少 10 s 后的持久化验证；空中带载行为仍未完成。

因此：

```text
[REVIEW REQUIRED]
最终 Autonomous Flight Battery Failsafe
```

不得写“低电自动返航/降落已经完成”。

---

## 27. Battery Telemetry 异常

历史上曾出现明显错误值，例如 `65.53V`、`remaining=-1`。当前有效配置以 `PX4_CONFIG.md` 为准。

如果再次出现不可能数据：停止高风险测试，先检查参数、Power Module、telemetry source 和 USB 条件。

2026-08-08 在约 `15.8 V` 下，PX4 曾报告 `battery_remaining=0%`、`current_consumed=3265 mAh`（当时配置容量 3000 mAh）和 `charge_state=Emergency`。这不是 Python 重算错误，而是当次 PX4 容量积分状态。完整断电重启后，remaining 恢复 77-78%、charge state 恢复 OK、累计量从 8 mAh 正常增长；因此旧 0% 已确认为长时间上电会话积分饱和。现已切换为纯电压电量，`current_consumed` 不再决定百分比；如果电压合理但 remaining 或 charge state 再次异常，仍必须停止高风险操作并核对参数、单节电压和带载压降。

当前系统曾观察：USB + Pixhawk 条件下 battery telemetry 可能出现异常，而 USB disconnected + Jetson TELEM2 时更符合外部测量。

```text
[OBSERVED]
```

这是系统特定观察，不是通用 PX4 结论。

---

## 28. 传感器异常与室内 GPS

重新出现以下状态时必须停止升级测试风险：

```text
Compass uncalibrated
High Accelerometer Bias
No valid estimator
Sensor inconsistent
```

不得通过提高阈值、关闭检查或 Force Arm 掩盖问题。

室内 GPS 无 Fix 是可能情况，但不能因此自动关闭 GPS/EKF 保护。未来室内自主飞行需要额外定位来源，例如 Optical Flow + range source、VIO 或 External Vision；具体方案当前 `[UNKNOWN]`。

FlightController 的应用层 estimator 门禁不能替代 PX4 检查，但必须提供额外保护：ARMED 状态下，forward/right 非零命令要求有效水平速度估计，up 非零命令要求有效垂直速度估计。零命令与 `stop()` 不得被 estimator invalid 阻止；DISARMED 拆桨台架仍允许经过限值验证的非零 setpoint。禁止通过该台架例外向已解锁状态发送无效估计下的平移命令。

Validity 为真仍不足以证明数据是当前的。ARMED 平移必须使用独立 `estimator_timestamp` 检查 `ESTIMATOR_STATUS` freshness；不得用 heartbeat 或其他遥测更新时间续期 estimator 状态。2026-08-08 只读硬件采样得到约 1 Hz（29 样本，中位周期约 0.9998 s、最大约 1.0024 s），因此正式配置选择 `estimator.max_status_age_s=2.5`。该阈值容纳正常抖动，并在连续漏掉约两次以上状态更新后拒绝 ARMED 平移；它不能替代对应轴 validity 或 PX4 自身检查。

Estimator validity 不得跨 MAVLink 连接复用。关闭或开始新连接时，FlightState 必须清空旧的 GPS、位置/速度 validity、本地运动、高度、ARM 和模式缓存；否则重连窗口可能把历史有效状态误当成当前有效状态。

---

## 29. Motor / Propeller / Frame 验证

任何首次带桨飞行前必须确认：

```text
Motor order
Motor rotation direction
Propeller CW/CCW matching
Frame orientation
```

当前：

```text
[VERIFIED]
四电机可以在拆桨台架响应

[VERIFIED - USER CONFIRMED]
Motor order
Motor rotation direction
Propeller CW/CCW matching
Frame orientation
```

电机顺序、旋向、桨叶 CW/CCW 匹配和机架朝向均由用户确认此前已经完成实物验证；2026-08-08 不再重复逐电机测试。正式带桨飞行仍受 estimator、failsafe、电池、飞行场地等其他准入门限制。

---

## 30. 实机操作授权

默认开发方式：unit / fake backend / mock backend。

除非用户对当前任务明确要求实机测试，否则 Agent 不得自动：

```text
连接真实飞控做动作测试
ARM / DISARM
进入 Offboard
发送真实运动命令
起飞 / 降落
修改 PX4 safety parameter
驱动电机
```

普通“实现 FlightController”不构成实机运动授权。

---

## 31. 自动测试边界

普通 pytest / unit / CI / import test 不得：

```text
自动连接真实 Pixhawk
ARM
启动电机
进入真实 Offboard
发送运动 setpoint
修改 PX4 参数
```

硬件测试必须显式运行。

---

## 32. 实机命令必须有限

任何真实控制脚本必须有：明确开始条件、有限时长、明确停止条件、operator interrupt handling、异常清理路径。

禁止无 timeout / interrupt / stop condition 的无限控制循环。

异常处理也不得无条件执行 airborne DISARM。

---

## 33. 输入安全与应用层限制

FlightController 必须拒绝：

```text
NaN
inf
None
错误类型
超过应用层安全限制的速度/角速度
```

当前策略：

```text
[DESIGN]
reject + explicit error
```

应用层 `max_forward / max_right / max_up / max_down / max_yaw_rate` 具体值：

```text
[SELECTED SOFTWARE POLICY]
max_forward_m_s    = 0.5
max_right_m_s      = 0.5
max_up_m_s         = 0.3
max_down_m_s       = 0.3
max_yaw_rate_rad_s = 0.5
```

这些值用于首轮保守 FlightController 测试，不修改 PX4 controller 最大值；不得直接使用 PX4 controller 最大值作为自主任务允许值。

---

## 34. Mission / Person / Obstacle / Traffic 安全边界

Mission 可以决定 move / stop / land / search，但不能 Force Arm、disable failsafe、写 PX4 safety 参数、set Motor PWM 或直接控制 RC Kill。

未来 Person Following 必须处理 target lost、target jump、wrong ReID、camera drop、low FPS、position invalid、control link error、obstacle。目标观测不可靠时默认停止新的主动追踪运动，不得无限沿用最后一次速度。

Obstacle Avoidance 当前 `[PROPOSED]`，最终 sensor/algorithm `[UNKNOWN]`。未来启用时原则为 `Obstacle safety > target chasing`，但 Obstacle Detector 仍不直接发 MAVLink。

Traffic 当前保持独立分析任务，不直接决定 ARM/takeoff/velocity/land。

---

## 35. 第一次带桨飞行顺序

不得第一次带桨就进入 Person Following、Obstacle Avoidance 或 Autonomous Mission。

推荐：

```text
manual/basic stabilization validation
 -> low-risk takeoff
 -> basic hover
 -> basic landing
 -> RC emergency takeover validation
 -> controlled Offboard validation
 -> higher-level autonomy
```

每一级单独验收。

---

## 36. Autonomous / Offboard 带桨准入门槛

任何带桨 Autonomous / Offboard 飞行前至少完成：

```text
[ ] valid position/velocity estimate for intended mode

[ ] COM_RC_OVERRIDE target applied and verified
    target = 3

[x] COM_DISARM_MAN target applied and re-read
    target = 0

[ ] COM_DISARM_MAN airborne protection covered by an approved flight-test plan
    not verifiable by a landed prop-off bench test

[x] physical RC Kill Switch mapped
[x] RC Kill Switch prop-off bench verified

[x] RC mode-switch takeover path verified while prop-off and disarmed
[ ] RC takeover behavior verified while armed/airborne under an approved flight-test plan

[ ] Offboard-loss fallback reviewed
[ ] RC-loss action reviewed under valid navigation conditions
[ ] battery failsafe strategy reviewed

[x] Motor order verified (user confirmed)
[x] Motor direction verified (user confirmed)
[x] Propeller direction/matching verified (user confirmed)
[x] Frame orientation verified (user confirmed)

[ ] battery healthy
[ ] telemetry credible
[ ] suitable open area
[ ] operator prepared
```

关键项未完成时，不得把带桨 Autonomous / Offboard 作为默认下一步测试。

---

## 37. 安全参数快照

### RC / Manual

```text
[CURRENT PARAMETER READBACK VERIFIED 2026-08-09]
COM_RC_IN_MODE  = 3
COM_RC_OVERRIDE = 3
COM_RC_STICK_OV = 30
COM_DISARM_MAN  = 0
RC_MAP_KILL_SW  = 6
```

尚待：

```text
[GPS-BATCH / NOT FLIGHT VERIFIED]
Armed RC stick takeover behavior

[NOT BENCH-VERIFIABLE]
COM_DISARM_MAN airborne-only behavior
```

```text
[HISTORICAL VERIFIED PROP-OFF / CURRENT MAPPING RECHECK REQUIRED]
CH6 Kill motor-level response
```

### Offboard Loss

```text
[VERIFIED CURRENT]
COM_OF_LOSS_T  = 1.0
COM_OBL_RC_ACT = 0  # Position
```

```text
[NOT FLIGHT VERIFIED]
Current Position fallback without valid horizontal estimator

[SELECTED POLICY]
Retain Position; real-flight behavior still pending valid navigation
```

### RC Loss

```text
[VERIFIED CURRENT]
COM_RC_LOSS_T  = 0.5
COM_FAIL_ACT_T = 5.0
NAV_RCL_ACT    = 2  # Return
COM_RCL_EXCEPT = 0
```

```text
[NOT FLIGHT VERIFIED]
Return under current no-fix positioning state

[SELECTED POLICY]
Retain Return; real-flight behavior still pending valid HOME/navigation
```

### GCS Data Link Loss

```text
[VERIFIED CURRENT]
NAV_DLL_ACT = 0
```

```text
Current GCS datalink action intentionally disabled because GCS is not part of
the required control chain. Separate Offboard-loss and RC-loss protection remain.
```

### Battery

```text
[VERIFIED CURRENT]
BAT_LOW_THR     = 0.12
BAT_CRIT_THR    = 0.05
BAT_EMERGEN_THR = 0.03
COM_LOW_BAT_ACT = 0
```

```text
[REVIEW REQUIRED]
Final autonomous-flight battery action
```

---

## 38. 当前测试层级

定义：

```text
LEVEL 0 — Code Only
LEVEL 1 — Mock / Fake
LEVEL 2 — Pixhawk Communication
LEVEL 3 — Prop-off Bench Motor Test
LEVEL 4 — Basic Prop-on Flight
LEVEL 5 — Autonomous Mission
```

当前审计能够确认：

```text
LEVEL 0
    [UNKNOWN]
    本轮没有重新检查真实仓库代码/测试覆盖

LEVEL 1
    [UNKNOWN]
    本轮没有重新检查正式 Mock/Fake test suite

LEVEL 2
    [VERIFIED]
    Jetson <-> Pixhawk MAVLink
    normal ARM / DISARM
    Offboard transition

LEVEL 3
    [VERIFIED]
    props removed
    flight battery connected
    Offboard + ARM
    four motors responded

LEVEL 4
    [NOT FLIGHT VERIFIED]

LEVEL 5
    [NOT FLIGHT VERIFIED]
```

Level 3 已完成不表示可以跳过 Level 4。

---

## 39. 当前不得宣称的能力

不得写：

```text
无人机已经自主飞行验证
水平 velocity control 已实飞验证
Position hold 已实飞验证
自动起飞/降落已实飞验证
人物跟随已实飞验证
避障已实飞验证
RC-loss Return 已验证安全
Offboard-loss Position 已验证安全
低电自动返航/降落已经配置完成
```

当前准确描述：

```text
Jetson -> mavlink-router -> PX4 控制链已验证。
无线 QGC 与本地 pymavlink TCP 客户端同时访问已验证。
OFFBOARD + ARM 已验证。
Jetson -> PX4 -> ESC -> Motor 已在四桨拆除台架验证响应。
FlightController 正在工程化，尚未完成带桨 Autonomous / Offboard 实飞验收。
```

---

## 40. 参数变更落地规则

以下三个参数曾在 2026-08-08 写入并重新读取确认，并于 2026-08-09 通过 router TCP
链路再次只读回读：

```text
COM_RC_OVERRIDE = 3
COM_DISARM_MAN  = 0
RC_MAP_KILL_SW  = 6
```

这些当前值已重新确认，但参数值确认不能替代 RC takeover、空中 Disarm 保护或
Kill Switch 行为验收。本次未修改 PX4 参数。

真正修改时必须：

```text
1. 读取当前参数确认原值
2. 修改一个安全参数
3. 重新读取确认新值
4. 四桨拆除
5. 验证对应 RC 行为
6. 更新 PX4_CONFIG.md / CURRENT_STATUS.md
```

RC Kill Switch 同理：先确认物理遥控通道，再配置，再拆桨验证；不得猜测通道。

---

## 41. 官方依据

PX4 v1.17：

```text
Offboard Mode
https://docs.px4.io/v1.17/en/flight_modes/offboard

Offboard Control
https://docs.px4.io/v1.17/en/ros/offboard_control

Safety / Failsafe
https://docs.px4.io/v1.17/en/config/safety

Arm / Disarm
https://docs.px4.io/v1.17/en/advanced_config/prearm_arm_disarm

Flight Mode / Kill Switch
https://docs.px4.io/v1.17/en/config/flight_mode
```

涉及参数语义时必须以当前固件版本官方资料重新核验。

---

# 审计结论

本轮已完成：

```text
1. 增加实体 RC Kill Switch 作为带桨 Autonomous/Offboard 准入硬要求。

2. 2026-08-09 已再次只读确认两个安全参数目标：
   COM_RC_OVERRIDE = 3
   COM_DISARM_MAN  = 0

3. RC_MAP_KILL_SW 当前值已再次只读确认为 6；CH6 拆桨带电电机级 Kill 响应仍属于
   2026-08-08 历史行为验证，不外推为当前带桨飞行验收。

4. 分离 Command Watchdog / Offboard Loss / RC Loss / GCS Data Link Loss。

5. 明确链路已断时 zero command 无法保证送达，不能报告 stop success。

6. Offboard-loss 策略冻结为 1.0 s 后 Position；保持 NOT FLIGHT VERIFIED。

7. RC-loss 策略冻结为 Return；保持 NOT FLIGHT VERIFIED。

8. GCS 不属于必要控制链，冻结保留 NAV_DLL_ACT=0；不等于 Offboard 无保护。

9. 当前 Battery failsafe 尚不是最终 Autonomous Flight 策略。

10. 修正测试等级：Level 2/3 有实机证据；Level 0/1 需仓库验证；Level 4/5 尚未实飞。

11. 建立带桨 Autonomous / Offboard 准入 checklist。

12. 只读实测 ESTIMATOR_STATUS 约 1 Hz，冻结应用层 freshness 为 2.5 s。

13. 电池状态增加电流与独立 freshness；remaining 百分比仍直接采用 PX4 结果。
```
