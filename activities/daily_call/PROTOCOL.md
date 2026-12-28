# APP打电话领话费

2026-12-11 依据 `call.saz`（真机 iOS + 中国移动 App 12.5.8）整理为活动包。不使用注入、代理或浏览器业务执行。

## 鉴权（统一走账号管理保活）

- 活动包**不自建登录、不存密码、不存号码**。取用「账号管理」里该账号已保活的 APP 登录态
  （`credentials(login_id)` 的 Cookie + profile），按 `qwhdsso/appTokenLogin` 用它换活动 jwt：
  活动页 → `qwhdsso/login` 给出的 `appTokenLogin?sid=` → 换 jwt → 活动接口。
- 换到的令牌按账号存入 `credential_cache`（scope `daily-call`）复用，不重复换票；
  接口 401 时用同一份保活凭据再换一次。跳转（最多 4 跳）与超时（5–15 秒）都收紧，不拖住调度。
- 凭据缺失/失效 → `APP_LOGIN_REQUIRED`，界面提示回账号管理重连；账号切换 → 本次操作终止，不用旧凭据继续。

## 页面接口

活动页 baseURL `https://wx.10086.cn/hlwyxhdhub/api/nativeRetain/`，请求头
`Content-Type: application/json;charset=UTF-8` 与 `login-check: 1`，Referer 指向活动页。

| 接口 | 用途 |
|---|---|
| `userInfo` | `homeBtnStatus / todayStr / joinStatus / fiveDays[]`，整月一次给全 |
| `actJoinConfirm` | 参与活动确认（`joinStatus != 1` 时提交） |
| `getNativeInfo` | 对账检查 `todayCallFinish / callFinish / callStartTime`（GET） |
| APP `52024`（`biz-orange/DN/call/cson/appinfo/lastCall`） | APP 网关 `client.app.coc.10086.cn` 上报拨号时间，请求体 `{"cellNum": "<phone>"}` |

## 已核对的行为

- 日历：`num` 即当月第几天；未打卡格 `dayStr / finishStatus / rewardStatus` 均为 `null`，但 `desc` 已确定，
  所以**奖品名称打卡前就能显示**。阶梯档由 `num` 钉死（第 3/8/14/23 天），其余为 0.2 元日常券。
- 打卡链路（2026-12-14 逆向 iOS/Android 12.5.9 客户端并实测确认）：
  1. `userInfo` 查状态，未参与时提交 `actJoinConfirm`；
  2. 通过 APP 网关调用 `52024` `/biz-orange/DN/call/cson/appinfo/lastCall`（`{"cellNum": phone}`）记录使用 APP 拨号器的时间；
  3. 调活动页 `GET getNativeInfo` 与轮询 `POST userInfo` 对账，服务端完成结算后当日格变为 `finishStatus=1` 并按格发券。
- 若短时间轮询窗口内尚未完成对账，`dial_required` 仍作为非终态保留，等待下一次复查或「查询」同步。
- 今日已参与 = 当日 `finishStatus=1` 且 `rewardStatus=1`（已发奖）；`rewardStatus=3` 为已抢光。

## 界面数据来源

- 任务记录日历：当月取页面 `fiveDays`（奖品名与完成状态都按页面），历史月份取本地已落库记录；
  已获得的日期高亮，格子上标奖品名，可按月份筛选。
- 卡片位置与配色：任务记录为**独立卡片**，整块（标题 + 月份筛选 + 图例 + 日历）自成一体，
  排在「共享账号」卡片正下方、同列同宽，高度随内容增长；底色/边框/字号沿用 daily-gold 的
  面板令牌，已获得用同一色系加深（`#eaf2ff` 底 + `#c2d9f7` 边 + 深蓝字），已抢光用橙色档。
- 今日打卡：`已参与 / 未参与 / 待查询`，由当日格子与页面结算结果决定。
- 已领奖品：奖品名一行，`已获得 / 未获得` 与领取时间戳同行（纯文字，不加底色，与 daily-gold 一致），
  更早的奖品收进「历史奖励（N）」折叠行；「记录」弹窗列出逐日明细。
- 时间戳口径：页面只给状态不给秒级时间，所以**当天**记首次观测时刻；**历史天**只知道日期，
  记为该日 `00:00:00`，避免把整月的旧奖品都算成今天领的。
- 最终结果：最近一次执行的状态与原因，成功即「今日已参与」。

## 运行方式

- 自动打卡按北京时间每日开始时间、最多尝试次数、间隔执行；今日已完成即停止，已完成的当天不会重复提交。
- 页面下发的整月日历会留档，切换月份/刷新界面不丢历史。
