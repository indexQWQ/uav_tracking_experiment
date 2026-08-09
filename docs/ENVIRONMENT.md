# ENVIRONMENT.md

> 审计状态：**AUDITED**
>
> 审计日期：2026-08-09  
> 当前阶段：**Flight Control Foundation**
>
> 本文档记录项目当前已确认的软件运行环境、依赖边界、已知冲突和环境维护规则。
>
> 状态标签：
>
> - `[VERIFIED]`：已通过当前真实环境命令输出确认。
> - `[OBSERVED]`：实际观察到，但不代表项目正式依赖。
> - `[DESIGN]`：项目已经确定的环境或依赖边界。
> - `[PROPOSED]`：建议方案，尚未最终实施。
> - `[UNKNOWN]`：当前未知，禁止猜测。
> - `[REVIEW REQUIRED]`：需要后续专门决定或验证。
>
> 核心原则：
>
> ```text
> 不要为了“把环境变绿”而破坏已经能工作的系统。
> ```

---

## 1. 环境总览

当前项目至少包含两个主要运行环境：

```text
PC / Windows
    |
    +-- 数据集处理
    +-- YOLO / Tracker / ReID 实验
    +-- Person Tracking Benchmark
    +-- 模型训练与评估

Jetson Nano / Linux
    |
    +-- 实机视觉运行
    +-- MissionManager
    +-- FlightController
    +-- pymavlink
    +-- Pixhawk / PX4 通信
```

二者：

```text
[DESIGN]
不是同一个 Python 环境
不是同一个依赖集合
不是同一个硬件平台
```

Coding Agent 不得假设：

```text
“PC 能安装，所以 Jetson 也能直接安装”
```

也不得：

```text
“Jetson 某个包装不上，所以把所有包升级到最新版”
```

---

## 2. PC / Windows 开发环境

当前人物 Tracking / ReID Benchmark 曾使用：

```text
[OBSERVED]
E:\anaconda3\envs\torchreid\python.exe
```

该环境主要用于：

```text
person_search
tracking benchmark
ReID experiments
dataset / evaluation
model training
```

如果真实仓库当前脚本仍明确依赖该解释器：

```text
[DESIGN]
优先保持兼容。
```

但 Coding Agent 在执行任何 PC 测试前仍应先检查：

```text
脚本是否存在
测试目标是否存在
当前解释器路径是否仍有效
```

不得根据旧文档伪造不存在的：

```text
scripts
entrypoints
pytest targets
```

---

## 3. Jetson Nano 基础环境

当前实机：

```text
[VERIFIED]
Device  = Jetson Nano
OS      = Linux
Python  = 3.10.12
Python executable = /usr/bin/python3
```

当前 Python 用户包主要安装位置：

```text
[VERIFIED]
/home/jetson/.local/lib/python3.10/site-packages
```

当前正式飞控开发运行环境使用：

```text
/usr/bin/python3
+
user-site packages
```

因此 Coding Agent 不得无理由：

```text
切换另一套 Python
创建新的默认解释器
使用 sudo pip 覆盖系统包
```

---

## 4. 当前飞控 Python 依赖

当前正式 MAVLink Python 依赖：

```text
[VERIFIED]
pymavlink = 2.4.49
```

安装位置：

```text
[VERIFIED]
/home/jetson/.local/lib/python3.10/site-packages
```

当前飞控栈：

```text
Python 3.10.12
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
/dev/ttyTHS1 @ 921600
  |
  v
Pixhawk 6C Mini / PX4
```

其中裸 pymavlink local TCP heartbeat 已实机验证，仓库默认配置和 mock 测试已迁移；
正式 FlightController 使用新配置的真实硬件只读集成仍未执行。

正式 FlightController：

```text
[DESIGN]
继续基于 pymavlink。
```

当前仓库 packaging：

```text
[VERIFIED - SOFTWARE]
pyproject.toml optional dependency:
flight = ["pymavlink==2.4.49"]
```

该 extra 不会成为 Person / Traffic 的强制依赖。当前 Windows 开发环境未安装 `pymavlink`，F1-4 通过延迟导入和 mock module 完成测试；这不改变 Jetson 上已经验证的 `pymavlink 2.4.49` 安装。

---

## 5. MAVSDK 状态

历史上曾安装：

```text
[OBSERVED - HISTORICAL]
mavsdk = 3.17.2
```

该安装曾引入 protobuf 兼容冲突。

随后：

```text
[VERIFIED]
MAVSDK 已卸载。
```

当前项目：

```text
[DESIGN]
不使用 MAVSDK 作为正式飞控 backend。
```

Coding Agent 不得因为：

```text
“MAVSDK API 更高级”
“示例更多”
“更方便”
```

而自行：

```bash
pip install mavsdk
```

或把 FlightController 从 pymavlink 改成 MAVSDK。

如果未来重新评估 MAVSDK：

1. 必须由用户明确提出。
2. 先分析依赖冲突。
3. 优先隔离环境。
4. 不破坏当前 Jetson 主环境。

---

## 6. protobuf 当前状态

当前：

```text
[VERIFIED]
protobuf = 4.25.3
```

安装位置：

```text
[VERIFIED]
/home/jetson/.local/lib/python3.10/site-packages
```

该版本是恢复 MAVSDK 冲突后的当前工作状态之一。

因此 Coding Agent 不得无提示：

```text
升级 protobuf
降级 protobuf
卸载 protobuf
```

任何变更都必须先说明：

```text
谁依赖它
为什么当前版本不满足
是否影响 TensorFlow
是否影响 MediaPipe
是否可以通过隔离环境解决
```

---

## 7. NumPy / Numba 当前状态

当前真实版本：

```text
[VERIFIED]
numpy = 1.23.5
numba = 0.61.2
```

当前 `pip check` 明确报告：

```text
[VERIFIED]
numba 0.61.2 requires numpy >=1.24,<2.3
but current numpy = 1.23.5
```

因此当前存在：

```text
[VERIFIED]
Numba / NumPy dependency mismatch
```

但当前没有证据证明该冲突正在阻塞 FlightController。

所以：

```text
[DESIGN]
不要为了让 pip check 全绿就直接升级 NumPy。
```

如果未来某个真实任务被 NumPy/Numba 冲突阻塞：

1. 先复现问题。
2. 确认哪个模块需要 Numba。
3. 检查 CUDA / TensorRT / PyTorch / OpenCV 兼容性。
4. 优先考虑隔离环境。
5. 再决定是否修改主环境。

---

## 8. PyNaCl 当前状态

当前 `pip check` 还报告：

```text
[VERIFIED]
PyNaCl 1.5.0 is not supported on this platform
```

因此这不是单纯历史记录，而是当前环境实际存在的问题。

当前：

```text
[UNKNOWN]
该问题是否影响任何当前正在使用的项目功能。
```

在没有实际功能受影响前：

```text
[DESIGN]
不要仅为了消除 pip check 输出而随意重装系统依赖。
```

---

## 9. 当前完整 pip check 结论

当前已确认至少存在：

```text
[VERIFIED]

1. numba 0.61.2
   requires numpy >=1.24,<2.3
   current numpy = 1.23.5

2. PyNaCl 1.5.0
   is not supported on this platform
```

因此：

```text
pip check != clean
```

但：

```text
[VERIFIED]
当前 pymavlink + PX4 飞控通信链仍可正常工作。
```

所以不能因为 `pip check` 非全绿就认定整个 Jetson 环境不可用。

---

## 10. 未重新审计的视觉依赖

当前没有足够最新命令输出确认以下版本：

```text
[UNKNOWN]
PyTorch exact version
torchvision exact version
CUDA exact version
TensorRT exact version
OpenCV exact version
Ultralytics exact version
MediaPipe exact version
TensorFlow exact version
```

因此本文档不再写：

```text
“当前完整 vision stack 已全部验证正常”
```

当前只能确认：

```text
[VERIFIED]
pymavlink + PX4 communication stack works.
```

对于视觉栈：

```text
[UNKNOWN]
Full Jetson vision dependency compatibility
has not been completely re-audited.
```

只有当具体视觉任务需要时，再读取对应真实版本。

---

## 11. Jetson UART

当前：

```text
[VERIFIED]
device = /dev/ttyTHS1
baud   = 921600
```

已完成：

```text
Heartbeat       PASS
Telemetry       PASS
MAVLink command PASS
ARM             PASS
DISARM          PASS
OFFBOARD        PASS
Motor response  PASS
```

所以如果新的 FlightController 实现无法通信：

```text
[DESIGN]
优先检查新代码回归、串口竞争和生命周期问题，
而不是第一反应就重配 Linux UART。
```

---

## 12. ttyTHS1 权限

当前：

```text
[VERIFIED]
Jetson 用户具备 /dev/ttyTHS1 正常访问能力。
```

用户已加入：

```text
dialout
```

正式运行原则：

```text
[DESIGN]
尽量使用普通用户运行 FlightController。
```

不要默认使用：

```bash
sudo python3 ...
```

作为长期解决方案。

---

## 13. nvgetty

当前：

```text
[VERIFIED]
nvgetty 未占用 /dev/ttyTHS1
```

因此普通通信故障时，不应重复：

```text
disable nvgetty
```

如果未来出现串口占用，应先实际检查：

```bash
fuser /dev/ttyTHS1
```

或等效命令。

---

## 14. 串口独占原则

正式 FlightController 应假设：

```text
[DESIGN]
同一时刻只有 mavlink-routerd 拥有 /dev/ttyTHS1。
FlightController 通过 tcp:127.0.0.1:5760 访问 router。
```

禁止：

```text
手动 mavlink-routerd
+
systemd mavlink-routerd
+
任何 direct-UART test/FlightController
```

同时竞争同一个串口。

遇到：

```text
heartbeat timeout
serial open error
unexpected packet loss
```

应优先检查是否有多个进程抢占 UART。

---

## 15. Jetson 网络状态

当前会话环境显示：

```text
[VERIFIED - CURRENT SESSION]
IP_Address_1 = 192.168.3.67
IP_Address_2 = 172.17.0.1
```

`192.168.3.67` 当前确实是 Jetson 的可见网络地址之一。

但：

```text
[UNKNOWN]
192.168.3.67 是否长期固定。
```

因此 Coding Agent 不得把：

```text
192.168.3.67
```

写死成永久系统配置。

`172.17.0.1`：

```text
[OBSERVED]
是当前系统存在的另一网络地址。
```

仅凭地址本身不作为项目正式通信接口。

---

## 16. Jetson Wi-Fi / SSH

Jetson 当前通过 Wi-Fi + SSH 进行远程开发。

曾观察：

```text
[OBSERVED]
interface = wlP1p1s0

5 GHz
Signal ≈ -82 dBm
NetworkManager reassociation
SSH drop
```

之后曾：

```bash
sudo iwconfig wlP1p1s0 power off
```

并观察：

```text
2.4 GHz
Signal ≈ -63 dBm
```

通信条件改善。

但 Wi-Fi 状态不属于 MAVLink UART 本身。

---

## 17. Wi-Fi Power Management

曾执行：

```bash
sudo iwconfig wlP1p1s0 power off
```

并确认当前会话中：

```text
[OBSERVED]
Power Management = off
```

但：

```text
[UNKNOWN]
是否已经配置为重启后永久保持关闭。
```

不得把一次临时命令写成永久系统配置完成。

---

## 18. SSH 与飞控链路的边界

必须区分：

```text
PC
 |
 Wi-Fi / SSH
 |
Jetson
```

与：

```text
Jetson
 |
 UART / MAVLink
 |
Pixhawk
```

SSH 断开：

```text
!= Jetson <-> Pixhawk UART 必然断开
```

真正会影响 FlightController 的包括：

```text
Jetson 掉电
Jetson 系统崩溃
FlightController 进程退出
UART 失效
```

因此安全设计依赖：

```text
FlightController internal watchdog
+
PX4 Offboard-loss failsafe
```

而不是 SSH 是否在线。

---

## 19. QGroundControl

当前无线 QGroundControl 路径：

```text
[VERIFIED 2026-08-09]
PC / QGroundControl <- UDP/Wi-Fi -> mavlink-routerd on Jetson
                                      |
                                      v
                              TELEM2 / Pixhawk
```

该验证在 Pixhawk USB 与 Windows 断开的条件下完成。

当前 router 运行环境：

```text
[VERIFIED]
/usr/bin/mavlink-routerd
mavlink-router version v4-16-g2362c62
manual CLI routing
/etc/mavlink-router/main.conf installed
file-based foreground startup
systemd service start / enable / boot startup
post-reboot QGC reconnection and local PX4 heartbeat
TCP server 0.0.0.0/[::]:5760
local pymavlink client tcp:127.0.0.1:5760
```

FlightController 不依赖 QGC 在线；二者是 router 的独立 endpoint。QGC 当前观测地址
`192.168.3.25` 保存在 `configs/flight/jetson_pixhawk6c.yaml` 的 `router` 部署段，不参与
Python 飞行控制策略。`scripts/configure_mavlink_router.py` 可从同一 YAML 预览或显式应用
router 配置。2026-08-09 自动应用路径已通过 PC fake/unit 测试，并在 Jetson 上通过
`reload_mavlink_config.sh` 完成首次 DISARMED 安全重载验收：安装配置与 YAML 渲染一致，
服务保持 enabled/active，UART/TCP 恢复，真实 PX4 heartbeat 与 QGC 自动重连均通过。
Jetson 当前 SSH 目标 `jetson@192.168.3.67` 保存在同一 YAML 的 `deployment` 段；它只用于
外部连接提示，不写入 `main.conf`，Jetson IP 变化不影响本地 `127.0.0.1` Flight 链路。

---

## 20. ROS / ROS2 当前状态

Jetson 当前登录环境显示：

```text
[VERIFIED - CURRENT ENVIRONMENT]
ROS_DOMAIN_ID = 99
```

但：

```text
ROS_DISTRO  = empty
ROS_VERSION = empty
```

因此目前只能得出：

```text
[OBSERVED]
系统环境中存在 ROS_DOMAIN_ID 环境变量配置。
```

不能据此证明：

```text
ROS 已安装
ROS2 正在运行
当前无人机项目依赖 ROS / ROS2
```

当前：

```text
[UNKNOWN]
ROS / ROS2 是否被其他系统组件使用。
```

项目规则：

```text
[DESIGN]
除非真实仓库和运行环境明确证明项目已依赖 ROS/ROS2，
Coding Agent 不得自行把 FlightController 改造成 ROS node。
```

不得仅凭：

```text
ROS_DOMAIN_ID=99
```

添加：

```text
rclpy
ROS messages
ROS node architecture
```

---

## 21. Docker 当前状态

当前网络中存在：

```text
[OBSERVED]
172.17.0.1
```

该地址常见于本机桥接网络环境，但本文档不据此直接断言：

```text
Docker 当前就是项目正式部署方式。
```

当前：

```text
[UNKNOWN]
项目是否实际通过 Docker 部署。
```

因此 Coding Agent 不得自行：

```text
要求容器化
重写 Dockerfile
修改 NVIDIA container runtime
```

除非真实项目已有对应要求。

---

## 22. Python 包安装原则

Jetson 上禁止默认执行：

```bash
pip install -U ...
pip install --upgrade ...
sudo pip install ...
```

尤其不要一次性：

```bash
pip install -U numpy protobuf torch torchvision opencv ...
```

正确流程：

```text
1. 明确当前任务缺什么
2. 读取真实现有版本
3. 检查兼容关系
4. 评估影响范围
5. 优先最小修改
6. 必要时隔离环境
7. 再验证
```

---

## 23. Requirements 管理

当前仓库使用：

```text
requirements.txt
pyproject.toml
```

当前区分：

```text
requirements.txt
    Person benchmark / vision runtime

pyproject.toml [project.optional-dependencies].flight
    pymavlink==2.4.49

pyproject.toml [project.optional-dependencies].dev
    pytest
```

当前没有创建 `requirements-jetson.txt` 或 `requirements-dev.txt`；不得把不存在的文件写成已实现。

依赖管理继续明确区分：

```text
PC dev / benchmark
Jetson runtime
shared lightweight dependencies
```

不应为了方便强迫：

```text
PC == Jetson dependency set
```

---

## 24. 视觉环境与飞控环境隔离

FlightController 应保持：

```text
[DESIGN]
lightweight
```

正常情况下只需要：

```text
Python stdlib
pymavlink
project lightweight utilities
```

不应强依赖：

```text
torch
torchvision
ultralytics
opencv
torchreid
mediapipe
tensorflow
```

视觉模块可以依赖这些库，但 flight 模块不应该因为视觉栈变化而一起失效。

---

## 25. flight import 约束

正常情况下：

```text
src/uav_tracking/flight/
```

不应出现：

```python
import torch
import ultralytics
import cv2
import torchreid
import mediapipe
import tensorflow
```

除非有明确架构理由并经过确认。

飞控与视觉之间应通过：

```text
plain dataclasses
command interfaces
state interfaces
```

交互。

---

## 26. 日志依赖

FlightController 优先使用：

```python
logging
```

不要仅为了日志引入复杂第三方框架。

目标：

```text
simple
stable
debuggable
```

---

## 27. 并发实现原则

FlightController 可能需要：

```text
receiver worker
offboard sender worker
main application thread
```

第一版优先使用：

```text
[DESIGN]
Python threading
Lock
Event
```

等标准库能力。

不要因为有后台任务就自动引入：

```text
asyncio framework
Celery
ROS2 executor
Redis
message broker
```

除非真实需求需要。

---

## 28. 数据库

FlightController 当前不需要数据库作为核心依赖。

不得为了：

```text
telemetry logging
task status
```

自动引入：

```text
PostgreSQL
MySQL
MongoDB
Redis
```

如果后续确有持久化需求，再单独设计。

---

## 29. 当前版本基线

当前已确认：

```text
[VERIFIED]

Python     = 3.10.12
python3    = /usr/bin/python3

pymavlink  = 2.4.49
protobuf   = 4.25.3
numpy      = 1.23.5
numba      = 0.61.2
PyNaCl     = 1.5.0
```

用户级包路径：

```text
/home/jetson/.local/lib/python3.10/site-packages
```

历史：

```text
[OBSERVED - HISTORICAL]
mavsdk = 3.17.2
```

已卸载。

---

## 30. 尚未确认的版本

当前不自行猜测：

```text
[UNKNOWN]

PyTorch
torchvision
CUDA
TensorRT
OpenCV
Ultralytics
MediaPipe
TensorFlow
llvmlite
```

只有当具体任务需要时再读取真实版本。

---

## 31. 环境信息读取规则

需要环境事实时，按任务需要使用最小命令：

```bash
python3 --version
which python3
python3 -m pip show <package>
python3 -m pip check
```

必要时再使用：

```bash
python3 -m pip freeze
uname -a
```

不需要每个任务都跑完整环境清单。

---

## 32. 环境变更前检查

如果任务必须修改依赖，Coding Agent 必须先报告：

```text
Current:
package = version

Requested change:
old -> new

Reason:
...

Affected packages:
...

Alternative without touching main environment:
...
```

高影响修改必须先得到确认。

---

## 33. 推荐隔离策略

如果某个新功能与当前环境严重冲突：

```text
[PROPOSED]
独立 virtualenv
独立 conda env（若平台合理）
独立容器（确有必要时）
```

优先级高于：

```text
直接破坏当前主环境
```

---

## 34. FlightController 环境目标

第一版 FlightController：

```text
[DESIGN]
minimal dependencies
```

建议依赖：

```text
Python stdlib
pymavlink
project config / type utilities
```

这样可以独立测试：

```text
connection
state
offboard sender
watchdog
command validation
```

---

## 35. 测试环境区分

### PC Unit Test

适合：

```text
types
coordinate conversion
watchdog
state logic
mock backend
```

### Jetson Unit Test

适合：

```text
Jetson-specific config
serial handling
runtime integration
```

### Jetson + Pixhawk Integration

适合：

```text
heartbeat
telemetry
ARM / DISARM
OFFBOARD
```

### Bench Hardware Test

适合：

```text
motor response
```

并必须：

```text
REMOVE ALL PROPELLERS
```

### Flight Test

必须等：

```text
position / velocity estimation
safety configuration
flight environment
```

满足要求后单独进行。

---

## 36. 当前环境不阻塞的开发内容

当前即使：

```text
GPS fix = 0
```

仍然可以开发：

```text
FlightController class
MAVLink backend
connection lifecycle
state cache
ARM / DISARM API
Offboard lifecycle
background sender
watchdog
velocity command abstraction
mock / unit tests
```

缺 GPS 只意味着：

```text
[NOT FLIGHT VERIFIED]
horizontal velocity flight
```

暂时不能真实飞行验收。

---

## 37. Coding Agent 禁止行为

环境相关任务中禁止：

```text
无理由升级全部 pip 包
无理由升级 NumPy
无理由修改 protobuf
重新安装 MAVSDK
把 pymavlink 换成 MAVSDK
强制 PC / Jetson 共用相同 requirements
默认 sudo pip
把 Windows 路径写进 Jetson runtime
把 /dev/ttyTHS1 写进 person/traffic 模块
把大型视觉依赖引入 flight
仅为了 pip check 全绿而重构整个环境
仅因为 ROS_DOMAIN_ID 存在就引入 ROS2
仅因为 172.17.0.1 存在就强制 Docker 化
```

---

## 38. 当前环境基线总结

```text
PC:
  Windows

  Person / ReID benchmark environment:
    E:\anaconda3\envs\torchreid\python.exe
    [OBSERVED - verify against actual repository when needed]


Jetson:
  Device:
    Jetson Nano

  OS:
    Linux

  Python:
    3.10.12
    /usr/bin/python3

  User site:
    /home/jetson/.local/lib/python3.10/site-packages

  Flight backend:
    pymavlink 2.4.49

  MAVLink router:
    /usr/bin/mavlink-routerd
    v4-16-g2362c62
    manual route VERIFIED
    main.conf FILE-BASED FOREGROUND STARTUP VERIFIED
    systemd ENABLED / BOOT STARTUP VERIFIED

  FlightController endpoint:
    tcp:127.0.0.1:5760

  protobuf:
    4.25.3

  NumPy:
    1.23.5

  Numba:
    0.61.2
    CURRENT DEPENDENCY MISMATCH WITH NUMPY

  PyNaCl:
    1.5.0
    pip check reports unsupported platform

  UART:
    /dev/ttyTHS1 @ 921600
    owner = mavlink-routerd

  Flight Controller:
    Pixhawk 6C Mini
    PX4 via TELEM2

  MAVSDK:
    not used
    historical 3.17.2 installation removed

  ROS environment:
    ROS_DOMAIN_ID = 99
    ROS_DISTRO = empty
    ROS_VERSION = empty
    project ROS usage = UNKNOWN

  Current network addresses observed:
    192.168.3.67
    172.17.0.1
```

核心原则：

```text
PC trains and benchmarks.
Jetson runs aircraft-side software.

FlightController stays lightweight.
pymavlink remains the current MAVLink backend.

Do not upgrade a working embedded environment
without a concrete, reproducible reason.
```

---

# 审计结论

`ENVIRONMENT.md` 已完成环境事实审计。

本次新增或修正的关键事实：

```text
Python 3.10.12
/usr/bin/python3

pymavlink 2.4.49
protobuf 4.25.3
numpy 1.23.5
numba 0.61.2

当前 NumPy / Numba mismatch 仍真实存在
PyNaCl platform warning 仍真实存在

ROS_DOMAIN_ID = 99
但 ROS_DISTRO / ROS_VERSION 为空
因此不能据此判定项目使用 ROS/ROS2

192.168.3.67 是当前会话真实地址之一
但是否永久固定仍未知

完整 Jetson 视觉依赖栈尚未重新审计
```

该版本可作为 Coding Agent 当前软件环境基线。
