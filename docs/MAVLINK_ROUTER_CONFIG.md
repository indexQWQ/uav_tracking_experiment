# MAVLINK_ROUTER_CONFIG.md

> 状态：**ACTIVE / SINGLE SOURCE CONFIGURATION**
>
> 适用范围：Jetson Nano + mavlink-routerd + Pixhawk TELEM2 + Windows QGroundControl

本文档说明网络或串口参数变化后，如何只修改一个 YAML 文件并自动重新配置
`mavlink-routerd`。它不授权 ARM、Offboard、运动命令、电机测试或 PX4 参数修改。

---

## 1. 唯一配置入口

只修改：

```text
configs/flight/jetson_pixhawk6c.yaml
```

不要把以下文件作为日常修改入口：

```text
/etc/mavlink-router/main.conf
configs/mavlink-router/main.conf.example
```

`/etc/mavlink-router/main.conf` 由应用脚本生成；仓库中的 `main.conf.example` 只是参考快照。

---

## 2. 可变参数

```yaml
connection:
  device: tcp:127.0.0.1:5760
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
```

字段含义：

| 字段 | 什么时候修改 | 自动影响 |
|---|---|---|
| `connection.device` | 本地 router TCP 端口变化 | FlightController endpoint 与生成的 `TcpServerPort` |
| `connection.baud` | Pixhawk TELEM UART 波特率变化 | 生成的 UART `Baud`；TCP backend 本身忽略 baud |
| `connection.system_id` | PX4 MAVLink System ID 变化 | FlightController 目标系统 |
| `connection.component_id` | PX4 MAVLink Component ID 变化 | FlightController 目标组件 |
| `router.uart_device` | Jetson UART 设备名变化 | 生成的 UART `Device` |
| `router.qgroundcontrol_address` | Windows/QGC IPv4 变化 | 生成的 QGC UDP `Address` |
| `router.qgroundcontrol_port` | QGC 监听端口变化 | 生成的 QGC UDP `Port` |
| `router.flow_control` | 硬件流控方案经过确认后变化 | 生成的 `FlowControl` |
| `deployment.ssh_address` | Jetson Wi-Fi/LAN IPv4 变化 | 预览输出的 Windows SSH 目标 |
| `deployment.ssh_user` | Jetson 登录账号变化 | 预览输出的 Windows SSH 用户 |

安全校验会拒绝：

- 非本机 loopback TCP Flight endpoint；
- 无效 TCP/UDP 端口；
- 非 `/dev/...` UART；
- 无效、loopback 或 multicast QGC IPv4；
- 字符串形式的伪布尔值，例如 `"false"`。

---

## 3. IP 地址变化时改什么

Windows/QGC 地址变化时，在 Windows 执行：

```powershell
ipconfig
```

找到当前无线网卡的 IPv4 地址，然后只修改：

```yaml
router:
  qgroundcontrol_address: 新的_Windows_IPv4
```

Jetson 自身的 Wi-Fi IP 不写入 FlightController endpoint。FlightController 与 router 位于
同一台 Jetson，始终通过 `127.0.0.1` 通信。Jetson LAN IP 变化时只修改：

```yaml
deployment:
  ssh_address: 新的_Jetson_IPv4
```

它会更新配置中记录的外部 SSH 目标，但不会改变 router 或 FlightController 的本地链路。

---

## 4. 只读校验和预览

在 Jetson 的项目根目录运行：

```bash
/usr/bin/python3 scripts/configure_mavlink_router.py
```

该命令只会：

- 读取并严格校验 YAML；
- 输出 `# SSH_TARGET=jetson@当前_Jetson_IP`；
- 输出即将生成的 `main.conf`；
- 最后打印 `CHECK_OK`。

它不会写文件、调用 sudo、重启服务或连接 Pixhawk。

---

## 5. 自动应用

应用前必须确认：

```text
Pixhawk DISARMED
没有 FlightController 正在执行任务
允许 QGC / MAVLink 链路短暂中断
```

然后在 Jetson 项目根目录运行一个命令：

```bash
/usr/bin/python3 scripts/configure_mavlink_router.py --apply --confirm-disarmed
```

也可以使用项目根目录的交互式快捷脚本：

```bash
bash reload_mavlink_config.sh
```

快捷脚本会先执行只读预览，随后要求人工输入精确的 `DISARMED`，才会调用上述应用命令；
输入其他内容或非交互运行都会安全取消。不要用文件监视器或定时任务自动调用该脚本。

脚本会依次：

1. 校验 YAML 并生成临时配置；
2. 请求本机 sudo 授权；
3. 将现有配置备份为
   `/etc/mavlink-router/main.conf.backup-YYYYMMDD-HHMMSS`；
4. 安装新的 `/etc/mavlink-router/main.conf`；
5. 确保 `mavlink-router.service` 已 enable；
6. restart 服务；
7. 用 systemd 检查服务为 active。

不会发送 `PARAM_SET`、ARM、DISARM、Offboard 或运动命令。restart 会暂时中断通信，
因此 `--confirm-disarmed` 是强制参数，不能省略。

如果安装后服务启动失败且旧配置存在，脚本会尝试恢复备份并重新启动旧配置；如果连回滚也失败，
错误信息会明确报告，不能把配置应用视为成功。

---

## 6. 应用后检查

```bash
systemctl is-enabled mavlink-router.service
systemctl is-active mavlink-router.service
pgrep -a mavlink-routerd
sudo fuser -v /dev/ttyTHS1
sudo ss -ltnup | grep ':5760'
sudo journalctl -u mavlink-router.service -n 30 --no-pager
```

预期至少包括：

```text
enabled
active
Opened UART
Opened UDP Client
Opened TCP Server
```

随后确认 QGC 恢复连接。正式 FlightController 若在配置应用前已运行，必须由上层按安全流程重新启动；
脚本不会替应用程序隐式重连，也不会声称飞行器已经停止。

---

## 7. 当前已验证基线

```text
Flight TCP      = tcp:127.0.0.1:5760
Router UART     = /dev/ttyTHS1 @ 921600
Windows/QGC UDP = 192.168.3.25:14550
PX4 target      = SYS 1 / COMP 1
Jetson SSH      = jetson@192.168.3.67
Router service  = enabled + boot verified
```

其中 Windows/QGC 和 Jetson 的 LAN 地址属于网络观测值，不是永久硬件事实。
自动应用脚本已完成 PC fake/unit 验证，并于 2026-08-09 在 Jetson 完成首次安全验收：

```text
BASH syntax                         = OK
read-only preview                   = OK
interactive DISARMED gate           = OK
installed config == YAML render     = YES
backup                              = created
service                             = enabled + active
UART owner / TCP 5760               = restored
PX4 heartbeat after reload          = SYS 1 / COMP 1 / type 2 / autopilot 12
QGC automatic reconnection          = YES
```

该结果验证当前基线下的配置重载链路；以后 IP、端口、UART 或 baud 发生实际变化时，仍必须
保持 DISARMED、先预览再应用，并重新确认服务、heartbeat 与 QGC，不得把一次验收视为永久保证。
