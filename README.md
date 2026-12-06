# 万和热水器 Home Assistant 集成 (v1.0.9)

## v1.0.9 变更：快捷温度改为按钮，且只在开机时生效

原来「温度设置38度」「温度设置42度」是两个 switch 实体，现在改成 **按钮（button）**：

- 按下按钮时先判断热水器状态：**加热（打开）状态**才把温度设成 38℃ / 42℃；**关闭状态啥也不做**，只在日志里记一条「热水器已关闭，忽略…」；
- 状态判断只看 UDP 报文里的开关状态（以及 MQTT 开关状态主题的回显），UDP 报文解析、状态刷新、传感器上报逻辑都没改；
- 按钮是一次性动作，不再有开关的 ON/OFF 状态，也就没有"两个开关互斥"这套逻辑了；`switch.py` 已删除，并会清掉旧的 MQTT 开关发现配置，避免 HA 里残留两个用不了的开关实体；
- 实体 unique_id 改为 `wh_button_38` / `wh_button_42`（旧的 `wh138` / `wh142` 开关实体升级后会变成不可用，手动删掉即可）。

## v1.0.8 变更：集成元数据修正（为通过 HACS 校验）

`manifest.json` 里的 `documentation`、`issue_tracker` 改指向本仓库，`codeowners` 补上 `@hunl1986`，版本号升到 1.0.8；功能代码与 v1.0.7 完全一致，已装 v1.0.7 的不用急着升级。

## v1.0.6 起：云接口参数与指令改为三步填写（v1.0.7 去掉预填）

`USER_ID`、`DEVICE_ID`、`NAMESPACE`，以及打开、关闭、30~48 度每条指令的 `messageId` / `timestamp` / `signature`，都不再写死在代码里，改为添加集成时由用户填写。MQTT 连接验证成功后才会进入这三步：

| 步骤 | 内容 | 输入框 |
|------|------|--------|
| 第 1/3 步 | USER_ID、DEVICE_ID、NAMESPACE + 打开热水器、关闭热水器 | 3 个 + 6 个 |
| 第 2/3 步 | 30~39℃（10 条指令） | 30 个 |
| 第 3/3 步 | 40~48℃（9 条指令） | 27 个，提交后完成添加 |

- 每个输入框的显示名是「表单名称 + 字段名」：`设备USER_ID` / `设备DEVICE_ID` / `设备NAMESPACE`，`打开热水器messageId` / `关闭热水器 signature`，温度同理（如 `42度messageId`、`42度 signature`）；
- **v1.0.7 起所有框都是空白的**：表单不再预填，`vanward_payload.py` 里也不再保存任何默认指令，值需要按抓包（手机 App / Siri 触发一次）拿到的内容手工填写；
- 每步提交时只校验本步：格式不对会当场点名（messageId 形如 `15B1E85C-1DA0-4973-8FFB-7BB30AFA1D85`、timestamp 必须是纯数字、signature 必须是 32 位十六进制），出错时保留已填内容；
- 保存位置：配置条目 data 里的 `user_id` / `device_id` / `namespace` / `commands`，其中 `commands` 是 `{指令: {message_id, timestamp, signature}}`；缺字段的指令不会下发，日志会提示；
- 旧配置（v1.0.2 及更早）会自动升级为 v2，但没有云接口参数，开关与调温都不会下发，需要删除集成后按向导重新填写。

> 注：README 里早前记录的 v1.0.3~v1.0.5（多行文本指令表、Cookie 字段、选项里改签名）在本目录的代码中并不存在，本版按新要求把向导重写为上面这三步。如果还需要「配置 → 选项」修改入口或 Cookie 字段，说一声可以再加。

## v1.0.2 变更：控制指令改为万和云 HTTP 接口

打开/关闭热水器、调节温度不再通过 MQTT 下发，而是按 `flows.json` 中的请求头和请求数据，以 HTTP POST 发送到：

```
https://rubyapi.vanward.com/api/v1/public-device-service/voiceControl
```

- **请求头**：`appId`、`timestamp`、`signature`、`Content-Type`、`Accept`、`Accept-Encoding`、`Accept-Language`、`User-Agent`、`Connection`，与 flows.json 中对应 function 节点一致。`Host`、`Content-Length` 由 HTTP 客户端按实际请求补全，数值与文件里声明的相同（433 / 400 / 401）。flows.json 里 38℃/48℃ 两条指令带的 `Cookie`（acw_tc 追踪 cookie）从 v1.0.6 起不再发送。
- **请求数据**：`order=<URL 编码的 JSON>&uid=<userId>`，其中 `messageId`、`timestamp`、`signature` 由用户在添加集成时填写，`name`（TurnOn / TurnOff / SetTemperature）、`namespace`、`payLoadVersion`、`userId`、`deviceId`、`value`、`from` 的拼法与 flows.json 一致。
- v1.0.7 起 `vanward_payload.py` 不再保存任何默认指令，全部靠用户填写；HA 面板的温度范围 30~48℃ 全覆盖，某温度三项没填完整就不会下发。
- **没有改动的部分**：UDP 7799 端口监听、报文解析、MQTT 状态上报、实体状态刷新逻辑（`udp_listener.py`、`mqtt_client.py` 的收发逻辑）保持一致。

相关文件：

| 文件 | 作用 |
|------|------|
| `const.py` | 常量：DOMAIN、UDP 端口、MQTT 状态主题、配置项 key |
| `vanward_payload.py` | 指令集 `VanwardCommandSet`：拼 body / headers、判断哪些指令与温度可用（不含任何默认值） |
| `vanward_cloud.py` | HTTP 发送客户端，用用户填写的指令集发送，线程安全地调度请求并记录返回结果 |
| `config_flow.py` | MQTT 一屏 + 云接口参数三步（1/3 账号与开关、2/3 30~39℃、3/3 40~48℃） |

## 修复说明（v1.0.1）

此版本修复了v1.0.0中MQTT连接失败的关键问题：

### 已修复的问题：
1. ✅ **连接测试阻塞事件循环**：之前验证连接时直接在HA主线程中运行阻塞循环，导致MQTT on_connect回调永远无法执行，必然连接超时
2. ✅ **paho-mqtt 2.x API不兼容**：paho-mqtt 2.0版本更改了客户端初始化API，旧代码会直接抛出异常；现在同时兼容1.x和2.x版本
3. ✅ **空密码处理问题**：用户名存在但密码为空时不再错误传递空字符串
4. ✅ **移除错误依赖**：删除了不必要的官方MQTT集成依赖，不需要先安装mosquitto集成
5. ✅ **错误信息显示**：连接失败时现在会显示具体错误原因（密码错误/连接被拒绝/无法解析地址等），而不是只显示"无法连接服务器"
6. ✅ **自动重连**：增加了断线自动重连机制
7. ✅ **中文错误提示**：MQTT返回码会翻译成中文错误信息，方便排查问题

---

## 支持功能

完全基于您提供的Node-RED JSON流程实现：

- 🎛️ **气候实体**：开关热水器、调节温度（30°C - 48°C）
- 📊 **9个状态传感器**：
  - 开关状态
  - 设定温度
  - 进水温度
  - 当前出水温度
  - 巡航状态（自动解析巡航模式：标准巡航/±1℃巡航/±2℃巡航/增压巡航/厨宝洗巡航/ECO巡航/微焰巡航/四季自适巡航/零冷水巡航/AI智适应巡航/点动巡航/单管巡航/预约巡航/水伺服巡航）
  - 实时产水量（升）
  - 总耗水量（立方米）
  - 实时耗气量（立方米）
  - 总耗气量（立方米）
- 🔘 **快捷按钮**：`温度设置38度` / `温度设置42度`，热水器加热中按下即设为该温度；关机状态按下无效
- 📡 **自动发现**：MQTT自动发现，所有实体自动注册到Home Assistant

## 集成图标

图标取自 `wanhe.jpg`（万和品牌图），已裁成正方形并转成 PNG：

| 文件 | 尺寸 | 用途 |
|------|------|------|
| `brand/icon.png` | 256×256 | 集成卡片、设备页图标（HA 2023.7+ 读取本地品牌图） |
| `brand/logo.png` | 512×512 | 集成详情页 Logo |
| `icon.png` | 256×256 | 老版本 HA 的兼容位置 |

换图标只需覆盖同名文件，重启 Home Assistant 后浏览器按 Ctrl+F5 清缓存即可生效。

## 通过 HACS 安装（自定义存储库）

本仓库按 HACS 自定义存储库规范组织好了：根目录有 `hacs.json`，集成代码在 `custom_components/vanward_water_heater`，每个版本都打了对应的 release tag（当前 `v1.0.9`）。

1. 打开 HACS → 左侧选「集成」→ 右上角三点菜单 → 「自定义存储库」
2. 仓库地址填 `https://github.com/hunl1986/vanward_water_heater`，类别选「集成（Integration）」，点添加
3. 在 HACS → 集成 里搜索「万和热水器」，点下载
4. 重启 Home Assistant，再按下面「添加集成」的步骤填 MQTT 与三步云接口参数

`paho-mqtt` 依赖由 Home Assistant 启动时按 `manifest.json` 自动安装，一般不需要手动 pip。

## 安装方法（手动）

1. **删除旧版本**：如果你之前安装过v1.0.0版本，请先删除custom_components/vanward_water_heater文件夹
2. **复制文件**：将本压缩包中 `custom_components/vanward_water_heater` 整个文件夹复制到Home Assistant配置目录的 `custom_components` 文件夹下
3. **安装依赖**：
   - 如果HA没有自动安装依赖，请在HA的ssh/终端中执行：
     ```bash
     pip install "paho-mqtt>=1.6.1,<3.0"
     ```
   - Home Assistant OS/Supervised用户可以在 "设置 > 加载项 > SSH & Web Terminal" 中执行：
     ```bash
     pip install "paho-mqtt>=1.6.1,<3.0"
     ```
4. **重启Home Assistant**
5. **添加集成**：进入 "设置 > 设备与服务 > 添加集成"，搜索 **"万和热水器"**
6. **配置MQTT**：在弹窗中输入你的MQTT服务器信息：
   - MQTT服务器IP地址：填写你的MQTT broker地址（例如192.168.1.100）
   - MQTT端口：默认1883，如果你的MQTT用了其他端口请修改
   - 用户名/密码：如果你的MQTT服务器开启了认证，请填写；匿名访问留空即可
7. **填写云指令**：MQTT 连接验证成功后自动进入云接口参数表单，分三步填完（1. USER_ID/DEVICE_ID/NAMESPACE + 打开/关闭 → 2. 30~39 度 → 3. 40~48 度，见上文 v1.0.6 说明），第 3 步提交即完成添加

## 工作原理

1. **状态获取**：集成启动后自动监听UDP 7799端口，接收万和热水器在局域网内广播的状态数据包，和原Node-RED流程完全一致
2. **控制发送**：当你在Home Assistant中开关热水器或调节温度时，集成直接把 flows.json 里对应的请求头和请求数据（TurnOn / TurnOff / SetTemperature）以 HTTP POST 发到万和云 voiceControl 接口，不再依赖 MQTT 转发
3. **MQTT用途**：MQTT 现在只承担状态通道（UDP 报文解析后发布状态主题，实体据此刷新），主题定义与原 Node-RED 导出的 JSON 完全兼容

## MQTT主题列表

v1.0.2 起这些主题只用于状态同步，不再承载控制指令：

| 主题 | 方向 | 说明 |
|------|------|------|
| homeassistant/climate/wanghe/set | 状态回传 | 由UDP报文解析后发布设定温度（如"42"） |
| homeassistant/climate/wanghe_heat/set | 状态回传 | 由UDP报文解析后发布开关状态，"off"关机/"heat"开机 |
| homeassistant/switch/wanghe_switch_38/set | 已废弃 | v1.0.9 起不再使用（快捷温度改为按钮），启动时会清空 retained 消息 |
| homeassistant/switch/wanghe_switch_42/set | 已废弃 | 同上 |
| homeassistant/sensor/wanghe_sensor_*/state | 设备→HA | 各传感器状态上报 |

## 故障排查

如果连接失败，请查看具体错误提示：
- **无法解析主机地址**：IP地址填写错误，请检查MQTT服务器的IP
- **连接被拒绝**：IP正确但端口不对，或者MQTT服务器没有运行，或者防火墙阻止了连接
- **连接超时**：网络不通，请检查HA和MQTT服务器是否在同一局域网，能否互相ping通
- **用户名或密码错误**：MQTT认证失败，请检查用户名密码
- **未授权**：MQTT服务器开启了ACL，当前用户没有连接权限
- **云指令发送失败**：日志中会出现 `云指令发送失败: SetTemperature(40), HTTP ...` 和接口返回内容。若提示签名/时间戳类错误，用手机 App 或 Siri 触发一次同样操作抓包，拿到新的 `messageId` / `timestamp` / `signature` 后，删除集成并按向导重新填写
- **某温度提示"没有可用的指令"**：说明该温度的三个字段没填完整，重新添加集成时把对应的 `messageId` / `timestamp` / `signature` 补上即可

查看详细日志排查：在HA中进入 "设置 > 系统 > 日志"，搜索 `vanward_water_heater` 可以看到详细的连接日志。

## 注意事项

- 热水器必须和Home Assistant在同一个局域网，UDP广播无法跨网段
- 如果你的Node-RED之前已经在监听7799端口，请停止Node-RED的UDP监听，否则两个程序无法同时监听同一个端口
- 如果需要同时运行Node-RED，你可以修改集成使用HA内置MQTT，由Node-RED负责UDP监听和状态转发，主题是完全兼容的
