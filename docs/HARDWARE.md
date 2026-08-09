# HARDWARE.md

> 审计状态：**AUDITED**
>
> 审计日期：2026-08-09  
> 项目平台：**Jetson Nano + Pixhawk 6C Mini + PX4**
>
> 本文档只维护当前已经确认的物理硬件、物理连接、供电关系、设备用途和已知硬件限制。
>
> 状态标签：
>
> - `[VERIFIED]`：当前实机已确认。
> - `[OBSERVED]`：实际观察到，但尚不足以证明长期固定成立。
> - `[DESIGN]`：项目已经确定的硬件/系统设计原则。
> - `[PROPOSED]`：尚未最终定型的方案。
> - `[UNKNOWN]`：当前未知，禁止猜测。
>
> PX4 参数不在本文档作为主要维护位置，统一参考 `PX4_CONFIG.md`。

---

## 1. 核心硬件

当前核心平台：

```text
[VERIFIED] Companion Computer : Jetson Nano
[VERIFIED] Flight Controller  : Pixhawk 6C Mini
[VERIFIED] Autopilot          : PX4
[VERIFIED] Battery            : 4S 3300mAh LiPo
[VERIFIED] Main FC link       : Jetson UART <-> Pixhawk TELEM2
[VERIFIED] Camera interface   : CSI
```

Jetson 负责：

```text
[DESIGN]
Camera input
Vision inference
Person Search / Tracking / ReID
Traffic Analysis
Mission decision
FlightController
pymavlink
```

Pixhawk / PX4 负责：

```text
[DESIGN]
sensor fusion
attitude stabilization
velocity / position control
control allocation
motor output
failsafe
arming checks
```

---

## 2. Jetson Nano

当前伴随计算机：

```text
[VERIFIED]
Jetson Nano
```

物理飞控通信接口：

```text
[VERIFIED]
UART device = /dev/ttyTHS1
Baud rate   = 921600
```

该 UART 当前目标所有者是 Jetson 上的 `mavlink-routerd`。FlightController 的软件接入
使用 `tcp:127.0.0.1:5760`，不改变本节物理接线事实。

当前使用的 J41 引脚：

```text
[VERIFIED]
Pin 6  = GND
Pin 8  = TX
Pin 10 = RX
```

硬件原则：

```text
[DESIGN]
TX / RX 必须交叉连接。
Jetson 与 Pixhawk 必须共地。
不得通过 Pixhawk TELEM2 5V 给 Jetson 供电。
```

---

## 3. Jetson 当前供电状态

当前调试阶段：

```text
[VERIFIED]
Jetson Nano 使用外部适配器 / 实验室电源供电。
```

因此当前只能确认：

```text
Jetson 与 Pixhawk 电源相互独立。
```

不能写成：

```text
“最终机载 Jetson 供电方案已经完成验证”
```

当前：

```text
[UNKNOWN]
最终机载 Jetson 供电方案尚未完成实机验证。
```

未来如果使用 4S 主电池给 Jetson 供电，应经过独立的合适降压/稳压方案，而不是使用 TELEM2 5V。

---

## 4. Pixhawk 6C Mini

当前飞控：

```text
[VERIFIED]
Pixhawk 6C Mini
```

当前正式使用的伴随计算机通信端口：

```text
[VERIFIED]
TELEM2
```

TELEM2 当前用途：

```text
[VERIFIED]
MAVLink onboard link
921600 baud
```

Pixhawk 当前运行 PX4。

具体固件版本和 PX4 参数统一参考：

```text
PX4_CONFIG.md
```

---

## 5. Jetson <-> Pixhawk TELEM2 接线

当前已经验证可用的接线：

```text
[VERIFIED]

Pixhawk TELEM2 Pin 2 TX
        |
        +----> Jetson J41 Pin 10 RX

Pixhawk TELEM2 Pin 3 RX
        |
        <---- Jetson J41 Pin 8 TX

Pixhawk TELEM2 Pin 6 GND
        |
        <----> Jetson J41 Pin 6 GND
```

TELEM2 其他引脚：

```text
[VERIFIED]
Pin 1  5V  : 未连接 Jetson
Pin 4  CTS : 未连接
Pin 5  RTS : 未连接
```

完整表：

| Pixhawk TELEM2 | 功能 | Jetson Nano | 当前状态 |
|---|---|---|---|
| Pin 1 | 5V | 不连接 | `[VERIFIED]` 未连接 |
| Pin 2 | TX | J41 Pin 10 RX | `[VERIFIED]` 已连接 |
| Pin 3 | RX | J41 Pin 8 TX | `[VERIFIED]` 已连接 |
| Pin 4 | CTS | 不连接 | `[VERIFIED]` 未连接 |
| Pin 5 | RTS | 不连接 | `[VERIFIED]` 未连接 |
| Pin 6 | GND | J41 Pin 6 GND | `[VERIFIED]` 已连接 |

注意：

```text
MAV_1_FLOW_CTRL
```

属于 PX4 参数。当前策略已在 `PX4_CONFIG.md` 冻结为保留 `2（Auto-detected）`；三线 UART 已验证正常，未修改参数。

---

## 6. UART 原则

正确连接必须满足：

```text
TX -> RX
RX <- TX
GND <-> GND
```

禁止：

```text
TX -> TX
RX -> RX
```

USB 和 TELEM2 是两条不同通信路径。

即使同时使用 USB，也不能因此取消 Jetson 与 Pixhawk UART 的公共地连接。

---

## 7. 飞行电池

当前主动力电池：

```text
[VERIFIED]
Model           : AG3300304X605
Cell topology   : 4S1P
Nominal voltage : 14.8 V
Charge limit    : 16.8 V
Rated capacity  : 3300 mAh
Rated energy    : 48.84 Wh
Discharge label : 30C
```

物理电池特性：

```text
4 cells in series
nominal voltage ≈ 14.8V
full charge     ≈ 16.8V
```

PX4 当前电量估算和电压校准参数统一维护于：

```text
PX4_CONFIG.md
```

当前 PX4 已按用户选择使用纯电压电量估算，`BAT1_CAPACITY=-1` 不改变电池铭牌容量 `3300 mAh`；具体参数、修改记录和验证状态以 `PX4_CONFIG.md` 为准。

---

## 8. 动力供电拓扑

当前真实飞行动力拓扑：

```text
[VERIFIED]

4S 3300mAh LiPo
        |
        v
   Power Distribution Board / PDB
        |
        +----------------------+
        |                      |
        v                      v
     4 x ESC              Power Module
        |                      |
        v                      v
    4 x Motor            Pixhawk POWER
```

因此：

```text
[VERIFIED]
四个 ESC 的动力电源由 PDB 分配。
Power Module 不是四个 ESC 的串联主供电中转节点。
```

Power Module 这一支主要负责：

```text
[VERIFIED]
Pixhawk 供电
电池电压测量
电流测量链路
```

---

## 9. Power Module

当前：

```text
[VERIFIED]
Power Module -> Pixhawk POWER
```

电池电压通道已经完成实机校准。

当前已验证：

```text
[VERIFIED]
Power Module-only + Jetson TELEM2 场景下，
PX4 可以正确读取电池总电压。
```

电流可读取，但精度尚未独立标定。

详细电池参数参考：

```text
PX4_CONFIG.md
```

---

## 10. USB 与 Power Module

当前实机曾观察到：

```text
[OBSERVED]
USB + Power Module
```

与：

```text
Power Module only
```

场景下，电池 `connected` / power-valid 等状态表现不完全相同。

因此：

```text
[DESIGN]
不把 USB 调试状态直接等同于真实飞行供电状态。
```

真实飞行供电相关验证以：

```text
Power Module powering Pixhawk
USB disconnected
Jetson <-> Pixhawk TELEM2
```

场景为主要参考。

不得把当前观察推广成：

```text
“Pixhawk 只要接 USB，电池信息就一定错误”
```

---

## 11. ESC 与电机

当前四个 ESC / 四个电机已经完成台架响应验证。

已验证链路：

```text
[VERIFIED]

Jetson
  |
  v
pymavlink
  |
  v
MAVLink / UART
  |
  v
PX4
  |
  v
ESC
  |
  v
4 Motors
```

连接飞行电池后：

```text
[VERIFIED]
四个电机均能够响应 Jetson 发出的 Offboard 台架测试命令。
```

2026-08-08 从 PX4 只读确认：

```text
SYS_AUTOSTART = 4019  (X500 V2 / Quad-X)
CA_ROTOR_COUNT = 4

PWM MAIN 1 -> Motor 1
PWM MAIN 2 -> Motor 2
PWM MAIN 3 -> Motor 3
PWM MAIN 4 -> Motor 4

Motor 1 = front-right, CCW
Motor 2 = rear-left,  CCW
Motor 3 = front-left,  CW
Motor 4 = rear-right, CW
```

其中位置来自 `CA_ROTORn_PX/PY`，旋向来自 `CA_ROTORn_KM`，物理顺序和实际旋向由用户确认此前已经验证。本轮仅对 Motor 1 发出一次 1 s、低输出、未解锁 Actuator Test，PX4 返回 `ACK=ACCEPTED` 并自动结束；用户随后要求不再重复 Motor 2–4 测试。

同日用户确认已经完成机架朝向，以及四个桨叶 CW/CCW 与对应电机位置的实物匹配检查。该结论记录为用户实物验证；本轮没有安装螺旋桨，也没有用带桨电机动作重复验证。

这证明的是：

```text
底层控制链路和动力输出链路可工作
```

不等于：

```text
无人机已经完成真实飞行验证
```

---

## 12. 螺旋桨安全状态

所有台架电机测试必须：

```text
REMOVE ALL PROPELLERS
```

即：

```text
四个桨全部拆除
```

禁止因为：

```text
“推力很低”
“只转一秒”
“只是测试 ARM”
```

就在台架测试中保留螺旋桨。

这是硬件安全规则，不得由 Coding Agent 弱化。

---

## 13. GPS

当前系统安装有 GPS。

PX4 当前已经识别该 GPS 设备：

```text
[VERIFIED]
protocol         = UBX
runtime port     = /dev/ttyS0
runtime baudrate = 38400
publication rate = 5 Hz
```

注意：

```text
runtime baudrate = 38400
```

是运行时状态。

PX4 串口参数实际为 Auto，具体参数参考 `PX4_CONFIG.md`。

当前定位状态：

```text
[VERIFIED]
fix_type        = 0
satellites_used = 0
```

因此：

```text
[VERIFIED]
GPS 硬件通信正常。
```

但：

```text
[UNKNOWN]
室外 3D Fix 尚未验证。
[UNKNOWN]
最终安装状态下的实际定位精度尚未验证。
```

禁止写成：

```text
“GPS 定位已经正常”
```

---

## 14. 当前水平定位来源

当前没有已经确认可用的：

```text
[VERIFIED - NOT PRESENT]
Optical Flow
VIO
External Vision Position
```

同时当前 GPS 尚无有效 Fix。

因此目前：

```text
[UNKNOWN / NOT FLIGHT VERIFIED]
Horizontal Velocity Offboard
Horizontal Position Offboard
Position Hold
Indoor autonomous position flight
```

这属于当前硬件/定位条件限制，不允许通过关闭 EKF 或降低检查来绕过。

---

## 15. 磁力计

当前系统检测到两个磁力计实例。

### 外置磁力计

```text
[VERIFIED]
device_id = 73225
```

物理状态：

```text
[VERIFIED]
位于 GPS / Compass 模块
模块箭头朝机头正前方
```

当前 PX4 选中该磁力计作为主用磁力计。

### 内置磁力计

```text
[VERIFIED]
device_id = 396321
```

当前 PX4 配置中该磁力计优先级为 0，因此：

```text
[VERIFIED]
当前不作为正常磁力计融合来源。
```

它仍然能够发布原始 `sensor_mag` 数据。

具体优先级、旋转和校准参数统一参考：

```text
PX4_CONFIG.md
```

---

## 16. IMU

当前系统有两套 IMU 数据源。

当前 PX4 主用：

```text
[VERIFIED]
Accelerometer = 4259850
Gyroscope     = 4325386
```

另一套：

```text
[VERIFIED]
Accelerometer = 2490378
Gyroscope     = 2490378
```

当前两套加速度计和陀螺仪：

```text
[VERIFIED]
error_count = 0
无 clipping
```

调试历史中曾出现：

```text
[OBSERVED - HISTORICAL]
High Accelerometer Bias
```

经过重新校准、水平静置和重启后：

```text
[VERIFIED - CURRENT]
commander check -> Preflight check: OK
```

因此当前没有证据支持把 IMU 标记为硬件故障。

---

## 17. 遥控器 / 接收机

当前系统存在实体遥控器和接收机。

当前 RC 链路：

```text
[VERIFIED]
SBUS
18 channels
rc_lost     = false
rc_failsafe = false
```

主控制通道：

```text
[VERIFIED]
CH1 = Roll
CH2 = Pitch
CH3 = Throttle
CH4 = Yaw
CH5 = Flight Mode
```

当前项目：

```text
[DESIGN]
保留 RC 作为人工控制和紧急接管链路。
```

Coding Agent 不得为了“纯自主飞行”自行禁用 RC 输入。

具体 RC failsafe 与模式参数统一参考：

```text
PX4_CONFIG.md
```

---

## 18. QGroundControl 连接方式

当前已经验证的无线 QGroundControl 路径：

```text
[VERIFIED 2026-08-09]
Windows / QGroundControl
    <- UDP / Wi-Fi ->
mavlink-routerd on Jetson
    <- TELEM2 UART ->
Pixhawk
```

验证时 Pixhawk USB 与 Windows 已断开。

同时已经验证：

```text
[VERIFIED]
Jetson Python/pymavlink -> tcp:127.0.0.1:5760 -> mavlink-routerd
QGC 与 Jetson Python 可同时访问飞控
/etc/mavlink-router/main.conf 文件配置前台启动
systemd enabled / boot startup
重启后 QGC 自动恢复与本地 PX4 heartbeat
```

当前 QGC 地址 `192.168.3.25` 只是一轮实测地址，不得写成永久硬件事实。

---

## 19. Jetson Wi-Fi

Jetson 使用无线网络进行 SSH 远程开发。

接口曾确认：

```text
[OBSERVED]
wlP1p1s0
```

历史上曾观察：

```text
5 GHz
Signal level ≈ -82 dBm
SSH / NetworkManager 重连
```

之后曾切换到：

```text
2.4 GHz
Signal level ≈ -63 dBm
```

并临时执行：

```bash
sudo iwconfig wlP1p1s0 power off
```

关闭 Wi-Fi Power Management。

这些属于开发网络状态，不属于飞控 UART 链路。

必须区分：

```text
Wi-Fi / SSH
```

与：

```text
TELEM2 UART / MAVLink
```

两者不是同一通信链路。

---

## 20. Jetson 网络地址

开发期间：

```text
[OBSERVED]
Jetson 曾使用 IP 192.168.3.67
```

该地址曾用于：

```text
ping
SSH
远程开发
```

当前没有足够事实把它写成永久静态地址。

因此：

```text
[UNKNOWN]
192.168.3.67 是否长期固定。
```

Coding Agent 不得把该 IP 写死到正式无人机系统架构中。

---

## 21. 摄像头

当前 Jetson Nano：

```text
[VERIFIED]
已经连接 CSI 摄像头。
```

当前已知：

```text
Camera interface = CSI
```

当前未知：

```text
[UNKNOWN]
Camera model
固定分辨率
固定 FPS
最终 device / pipeline 配置
```

因此 Coding Agent 可以知道：

```text
存在 CSI Camera
```

但不得自行假设具体型号、分辨率和 FPS。

---

## 22. Jetson 视觉计算职责

Jetson 未来负责：

```text
[DESIGN]
Camera input
YOLO inference
Person tracking
Independent ReID
Traffic analysis
Mission decision
FlightController
```

Person Search 和 Traffic Analysis 是两个独立任务流。

允许：

```text
独立启动
独立模型
独立性能评估
```

不要求为了“统一”同时加载所有视觉模型。

---

## 23. Motor / ESC 控制边界

Jetson 不直接控制：

```text
Motor PWM
ESC protocol
motor mixing
```

正确职责：

```text
Jetson
   -> flight intent
FlightController
   -> MAVLink setpoint
PX4
   -> control allocation
ESC
   -> Motor
```

Coding Agent 不得把：

```python
set_motor_pwm(...)
```

设计成正常业务 FlightController API。

特殊底层测试如果未来确实需要，必须作为明确隔离的测试工具，并遵守拆桨规则。

---

## 24. 硬件事实与 PX4 配置分离

本文档主要维护：

```text
物理硬件
物理接线
供电拓扑
设备用途
当前已知硬件条件
```

以下内容统一由：

```text
PX4_CONFIG.md
```

维护：

```text
MAV_*
SER_*
BAT1_*
CAL_*
COM_*
MPC_*
NAV_*
RC_MAP_*
```

本文档可以引用结论，但不应重复维护两套独立参数真值。

---

## 25. 硬件事实与软件环境分离

以下内容属于：

```text
ENVIRONMENT.md
```

而不是本文档：

```text
pymavlink version
protobuf version
Python environment
PyTorch
CUDA
NumPy
MediaPipe
TensorFlow
```

---

## 26. 当前硬件验证状态

当前可以确认：

```text
[VERIFIED] Jetson Nano 正常运行
[VERIFIED] Pixhawk 6C Mini 正常运行

[VERIFIED] TELEM2 UART 双向通信
[VERIFIED] Jetson 与 Pixhawk 共地
[VERIFIED] CTS / RTS 当前未连接

[VERIFIED] 4S 3300mAh LiPo
[VERIFIED] PDB -> 4 ESC 动力分配拓扑
[VERIFIED] PDB -> Power Module -> Pixhawk POWER
[VERIFIED] 电池电压遥测

[VERIFIED] GPS 设备被 PX4 识别
[VERIFIED] 外置磁力计在线且当前主用
[VERIFIED] 内置磁力计在线但当前禁用为融合来源
[VERIFIED] 两套 IMU 当前在线
[VERIFIED] 当前 preflight check = OK

[VERIFIED] RC / SBUS 输入
[VERIFIED] ARM / DISARM
[VERIFIED] OFFBOARD
[VERIFIED] 四 ESC / 四电机响应

[VERIFIED] CSI 摄像头已连接
```

当前不能确认：

```text
[UNKNOWN] GPS outdoor 3D fix
[UNKNOWN] GPS real positioning accuracy

[NOT PRESENT] Optical Flow
[NOT PRESENT] VIO
[NOT PRESENT] External Vision Position

[UNKNOWN] horizontal autonomous flight
[UNKNOWN] autonomous takeoff / landing

[UNKNOWN] final onboard Jetson power solution
[UNKNOWN] CSI camera exact model
[UNKNOWN] camera fixed resolution / FPS
```

---

## 27. Coding Agent 硬件规则

Coding Agent 在涉及硬件时必须：

1. 先阅读本文档。
2. 不自行修改接线定义。
3. 不自行假设不存在的传感器。
4. 不把 USB 链路与 TELEM2 链路混为一谈。
5. 不把开发机 IP 写死进正式系统。
6. 不通过 TELEM2 5V 给 Jetson 供电。
7. 不生成直接 Motor PWM 的普通业务 API。
8. 不在未知螺旋桨状态下建议电机台架测试。
9. 不把“GPS 被识别”写成“GPS 已有有效定位”。
10. 不把“电机台架响应”写成“无人机已经完成实飞”。
11. 不把当前外部适配器供电写成“最终机载 Jetson 供电已完成”。
12. 不把 Power Module 画成四个 ESC 的串联动力中转节点。
13. 不把 CSI 摄像头自行具体化成未知型号。

---

## 28. 最终硬件关系图

```text
                         +----------------------+
                         |     Jetson Nano      |
                         |----------------------|
                         | CSI Camera           |
                         | Vision / AI          |
                         | Mission Decision     |
                         | FlightController     |
                         | pymavlink TCP client |
                         +----------+-----------+
                                    |
                           TCP 127.0.0.1:5760
                                    |
                                    v
                         +----------------------+
                         |   mavlink-routerd    |---- UDP/Wi-Fi ----> QGC
                         +----------+-----------+
                                    |
                           UART / MAVLink
                           /dev/ttyTHS1 @ 921600
                           TX / RX / GND
                                    |
                                    v
                         +----------------------+
                         |  Pixhawk 6C Mini     |
                         |        PX4           |
                         +----------+-----------+
                                    |
                          ESC control outputs
                                    |
                                    v
                               4 x ESC
                                    |
                                    v
                               4 x Motor


4S 3300mAh LiPo
        |
        v
+---------------------+
| Power Distribution  |
| Board / PDB         |
+----------+----------+
           |
           +---------------------> 4 x ESC
           |
           +-----> Power Module
                        |
                        v
                  Pixhawk POWER


Jetson current debug power:
External adapter / laboratory power supply

Jetson final onboard power:
[UNKNOWN]
```

核心原则：

```text
Jetson computes.
Pixhawk flies.
PDB distributes propulsion power.
Power Module powers/measures the Pixhawk battery branch.
UART carries Jetson <-> Pixhawk commands and telemetry.
```

---

# 审计结果

**HARDWARE.md：硬件事实审计完成。**

当前版本已经修正：

```text
Jetson 当前供电状态
动力供电拓扑
CSI Camera 状态
主/备用磁力计状态
主/备用 IMU 状态
GPS “通信正常”与“定位正常”的区别
开发 IP 的不确定性
```

本文件可以作为后续 Coding Agent 的硬件基线。
