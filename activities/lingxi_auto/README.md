# 灵犀口令 · 猜口令 + 抢红包（lingxi-auto v1.0.0）

把「灵犀猜口令·抢资格」和「灵犀口令红包」合并为一个活动插件。

## 功能

- **周三 / 周五 08:05 猜口令（抢资格）**
  - 向灵犀对话发「猜口令赢先抢」→ 解析 Txt 题干 + Bubble(barType=4) 选项
  - 本地 AI（deepseek-v4-pro，`/data/lingxi_guess_llm.json` 可改）语义选答案 + 题干重合度核对
  - 答对后识别回复 `【X月X日】9:50 提前入场资格`，把口令写入发口令任务的 `saved_words[账号]`
  - 拿不准/不一致 → 页面「待手动选答」，人工点选项
- **周二 / 周四 发口令抢红包**
  - 09:00 预取；09:50:00 开始自动包：已有 saved_word 的账号直接 8 轮 × 2 秒抢先发送
  - 没写入口令的账号按官方状态等待，10:00:02 再发正常场
  - 官方新状态码 `HAVE_NEW_OUT_TIME`（仅周二/周四活动）已适配，非活动日自动收工
- **页面** `/lingxi-auto`：两个页签「抢资格（猜口令）」「领红包（发口令）」，含账号状态、题目/选项手动作答、已写入口令、最近观察/记录、执行日志、设置。

## 文件

```
lingxi_auto/
  manifest.json          活动清单（format_version=1, id=lingxi-auto, home=/lingxi-auto）
  __init__.py
  plugin.py              插件入口、Controller、Flask 路由
  guess_scheduler.py     猜口令调度器（状态文件 /data/lingxi_auto_guess.json）
  client.py              灵犀口令红包登录/聊天/活动客户端
  scheduler.py           发口令抢红包调度器（含提前场与 HAVE_NEW_OUT_TIME 适配）
  templates/lingxi_auto.html
  static/lingxi-auto.css
  static/lingxi-auto.js
```

## 路由

- 页面：`GET /lingxi-auto`
- 状态：`GET /api/lingxi-auto/status`（guess + claim 汇总）
- 猜口令：`POST /api/lingxi-auto/guess-run` `{id?}`、`POST /api/lingxi-auto/guess-answer` `{id, option}`、`POST /api/lingxi-auto/guess-settings`
- 发口令：`POST /api/lingxi-auto/kouling-run` `{id?, kind}`、`POST /api/lingxi-auto/kouling-settings`

## 使用/部署

1. 本地工作台（内置目录方式，推荐）：把 `lingxi_auto/` 放进 overrides，并在 compose 增加挂载
   ```
   - ./overrides/activities_lingxi_auto:/app/activities/lingxi_auto:ro
   ```
   然后重启容器；在「本地工具台」左侧会出现「灵犀口令·猜口令+抢红包」。
2. 注意：**不要和旧的 `lingxi-guess` / `lingxi-kouling` 同时启用**，否则会自动跑两遍。
   切换步骤：
   - 停用/移除旧的 `lingxi-guess` 挂载；
   - `lingxi-kouling` 是镜像内置目录，如需替换需用同名覆盖挂载屏蔽它（或把它的设置 disabled）；
   - 新插件首次启动后，在「抢资格」页确认设置：启用、周三/周五、08:05；「领红包」页确认 09:50:00 提交、8 轮×2s。
3. 数据：
   - 猜口令状态：`/data/lingxi_auto_guess.json`
   - 发口令/口令红包数据：平台活动存储（activity-plugin:lingxi-auto）
   - AI 网关配置：`/data/lingxi_guess_llm.json`（或项目根改写路径；不存在时仅用重合度且分差≥2 才自动作答）

## 依赖

- 宿主工作台提供：`features.checkin.client`、`features.lingxi.client`、`recharge.cmcc`、`workspace.http_transport`、`lingxi_token_provider` 扩展
- 本地/自建模型网关（可选但推荐）：OpenAI 兼容 `/chat/completions`
  配置文件 `/data/lingxi_guess_llm.json`（自行创建，示例值请替换为你自己的）：
  ```json
  {"url": "http://<你的模型网关>/v1", "apiKey": "<你的APIKey>", "model": "<模型名>"}
  ```
  没有配置时退回题干重合度，且分差≥2 才自动作答，否则转人工。


## 脱敏说明（可安全分发）

本包只包含插件源码、模板、样式与说明文档，**不包含**：
- 任何手机号、账号列表、密码、Cookie、token、key
- 运行状态数据库/`saved_words`/领取记录（状态文件在运行环境本地生成）
- 内网 IP、NAS 地址、宿主机用户名或绝对盘符路径

使用前请在目标工作台按自己的账号与网关配置运行。
