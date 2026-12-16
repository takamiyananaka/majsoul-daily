# 雀魂每日铜币 & 礼物自动化工具 (`majsoul-daily`)

> [!WARNING]
> **免责声明与合规告知（使用前请务必阅读）**
>
> 1. **学习研究用途**：本项目仅用于 **Python、Playwright 浏览器自动化与 OpenCV 图像模板匹配技术** 的个人学习与研究交流，严禁用于任何商业用途、批量刷号或破坏游戏公平性的行为。
> 2. **技术边界声明**：本工具仅在本地常规浏览器环境中通过纯视觉坐标模拟人类点击操作，**不包含任何客户端内存修改、网络封包篡改、协议逆向、破解加密、绕过人机验证（CAPTCHA）或对局 AI 代打功能**；仓库本身亦不包含任何游戏官方美术、音频或版权资源。
> 3. **风险自担**：任何自动化操作均可能触及游戏运营方的用户服务协议（ToS / EULA）限制。**因使用本项目导致的账号警告、封禁或其他一切损失，均由使用者本人自行承担**，项目作者不对任何使用后果负责，亦不建议在主力氪金账号上高频测试。
> 4. **隐私与安全**：请勿将包含个人信息的 `.env`、`browser_profile/`、`logs/` 上传至任何公开仓库。
> 5. **版权与下架响应**：本项目与 Catfood Studio / Yostar 等游戏官方无任何关联。若权利方认为本仓库内容存在不妥之处，请通过 Issue 联系，作者将在核实后第一时间处理或下架。

---

## 功能简介

自动完成雀魂网页版每日固定操作：
**上号进入大厅 → 自动处理弹窗/偶发网络提示 → 领取邮箱附件赠礼（可选） → 领取月卡魂玉（可选） → 进入商店（杂货屋）循环购买礼物直至铜币不足 → 进入活动页领取每日复活币 → 发送运行结果邮件通知 → 安全关闭退出**。

---

## 一、新手极速上手（推荐：桌面快捷方式 + 可视化界面）

如果你不熟悉修改 `.env` 配置文件或不想在文件夹里翻找脚本：

1. **生成桌面快捷方式**：双击项目根目录的 `创建桌面快捷方式.bat`，会在电脑桌面生成带图标的 **`雀魂日常助手`** 快捷方式。
2. **双击桌面快捷方式即可运行**：无黑框静默拉起并在浏览器自动打开配置控制台（也可以直接双击 `打开配置面板.bat`）。
3. **页面内一站式完成配置与启动**：
   - 在页面内即可直接选择区服、设置随机/固定运行时间、配置 QQ/163/Gmail 邮箱提醒、发送测试邮件、一键首次登录、立即试跑以及启用/停用 Windows 每日定时任务；用完点右上角「退出软件」即可关闭后台服务。

---

## 二、命令行与手动安装说明

### 1. 环境与依赖安装（必选）
需要 **Python 3.11+**（推荐 3.13），安装依赖并下载 Playwright Chromium 内核：

```powershell
pip install playwright opencv-python-headless numpy pillow pydantic pydantic-settings
playwright install chromium
```

### 2. 创建本地配置文件（必选）
在项目根目录复制配置模板生成 `.env`（**`.env` 已被 `.gitignore` 忽略，不会被 Git 提交**）：

```powershell
Copy-Item .env.example .env
```

### 3. 首次登录保存登录态（必选，仅需做一次）
运行登录模式打开浏览器窗口：

```powershell
$env:PYTHONPATH="src"
python -m majsoul_daily.cli --mode login --headed
```

在弹出的网页版窗口中正常登录并进入游戏大厅，然后回到终端按 `Enter` 退出。登录态会自动保存在本地 `browser_profile/` 目录中，后续日常运行无需重复输密码。

### 4. 界面模板准备（默认已内置，其他区服按需替换）
- 仓库 `templates/` 目录已内置一套适用于 `1280×720` 分辨率繁中/国服界面的按钮模板。
- 如果你使用的是**日服或国际服（英文界面）**，需要运行截图模式，按屏幕实际按钮重新裁剪对应图片替换 `templates/` 中的同名文件：
  ```powershell
  $env:PYTHONPATH="src"
  python -m majsoul_daily.cli --mode capture --headed
  ```
- **可选增强功能模板**（缺失时自动跳过，不影响原有买礼物和领复活币流程）：
  - **邮箱附件自动领取**：已内置 `mail_btn.png`（大厅「郵件」灯笼）、`mail_back_btn.png`（邮箱右上角返回箭头）、`mail_delete_btn.png`（识别已领取状态，不会误删）；等有未领附件的邮件时，补充截取领取按钮保存为 `mail_claim_btn.png`（或 `mail_claim_all_btn.png`）即可自动领取。
  - **月卡魂玉自动领取**：已内置 `jade_icon.png`（用于定位顶部輝玉 `+` 入口进入輝玉屋，避免误点铜币 `+` 号）；等开通「月勢御守」后，补充截取「領取」按钮保存为 `claim_monthly_btn.png` 即可自动领取（未配置时绝不会点击 `NTD` 充值价格按钮）。

---

## 二、配置文件说明（`.env`）

所有个人配置统一存放在项目根目录的 **`.env`** 文件中，代码中**无任何硬编码敏感信息**。

### 1. 基础运行配置

| 配置项 | 必选 / 可选 | 默认值 | 说明 |
| :--- | :---: | :--- | :--- |
| `MAJSOUL_SERVER_URL` | **必选**（有默认） | `https://game.maj-soul.com/1/` | 雀魂网页版地址（国服/繁中账号服：`https://game.maj-soul.com/1/`；日服：`https://game.maj-soul.net/1/`；国际服：`https://mahjongsoul.game.yo-star.com/`） |
| `MAJSOUL_HEADLESS` | 可选 | `false` | 是否无头隐藏浏览器；默认 `false` 以便真正执行时可直观看到游戏画面与购买动作 |
| `MAJSOUL_EMAIL` | 可选 | 空 | 备选登录账号（依赖 `browser_profile/` 免密时无需填写） |
| `MAJSOUL_PASSWORD` | 可选 | 空 | 备选登录密码（依赖 `browser_profile/` 免密时无需填写） |

### 2. 定时调度配置（可选）

| 配置项 | 必选 / 可选 | 默认值 | 说明 |
| :--- | :---: | :--- | :--- |
| `MAJSOUL_FIXED_RUN_TIME` | 可选 | 空 | 固定每日运行时间（24 小时制 `HH:MM`，如 `12:30`）。**留空时启用下方的随机时间窗；填写后将严格按固定时间执行** |
| `MAJSOUL_RANDOM_WINDOW_START` | 可选 | `11:00` | 随机时间窗起点（仅在 `MAJSOUL_FIXED_RUN_TIME` 留空时生效） |
| `MAJSOUL_RANDOM_WINDOW_END` | 可选 | `13:00` | 随机时间窗终点（每天在起点与终点之间随机等待后执行，降低固定时间点规律性） |
| `MAJSOUL_TRANSIENT_RETRY_INTERVAL_MINUTES` | 可选 | `30` | 遇到游戏维护、网络波动等非代码问题时，等待多少分钟后自动重试 |
| `MAJSOUL_TRANSIENT_MAX_RETRIES` | 可选 | `3` | 非代码问题自动重试的最大次数（每次都会先发邮件说明原因） |

### 3. 每日邮箱通知配置（可选）

| 配置项 | 必选 / 可选 | 默认值 | 说明 |
| :--- | :---: | :--- | :--- |
| `MAJSOUL_SMTP_ENABLED` | 可选 | `false` | 设为 `true` 开启执行完毕后的邮件通知（成功通知结果，失败通知具体原因） |
| `MAJSOUL_SMTP_HOST` | 开启通知时必选 | `smtp.qq.com` | SMTP 服务器地址 |
| `MAJSOUL_SMTP_PORT` | 开启通知时必选 | `465` | SMTP SSL 端口 |
| `MAJSOUL_SMTP_USER` | 开启通知时必选 | 空 | 发件人邮箱地址 |
| `MAJSOUL_SMTP_PASSWORD` | 开启通知时必选 | 空 | 邮箱 **SMTP 授权码**（注意：QQ/163 邮箱请填写授权码，而非邮箱登录密码） |
| `MAJSOUL_NOTIFY_TO` | 开启通知时必选 | 空 | 接收通知的邮箱地址 |

---

## 三、怎么运行

### 1. 手动单次运行
在项目根目录打开终端：

```powershell
# 静默运行（推荐日常或脚本调用）
$env:PYTHONPATH="src"
python -m majsoul_daily.cli --mode run

# 有头窗口运行（推荐首次调试观察点击位置）
$env:PYTHONPATH="src"
python -m majsoul_daily.cli --mode run --headed
```

### 2. Windows 每日定时自启动
在项目根目录运行以下脚本一键注册 Windows 任务计划程序：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_task.ps1
```

- **默认随机模式**：`.env` 中 `MAJSOUL_FIXED_RUN_TIME` 留空时，系统每天 `11:00` 通过静默启动器在后台无窗口等待随机延迟（`11:00 ~ 13:00` 之间）；到点真正开始执行时才弹出日志终端与浏览器窗口，完整展示游戏画面与购买流程。若恰逢官方维护或网络波动，会先发邮件通知原因并按配置间隔自动重试。
- **固定时间模式**：在 `.env` 中填入 `MAJSOUL_FIXED_RUN_TIME=12:30` 等具体时间后，**重新运行一次 `register_task.ps1`** 即可按固定时间准点执行。
- **修改或卸载定时任务**：
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\unregister_task.ps1
  ```

---

## 四、常见问题与测试

- **运行日志与排查**：每次运行都会在 `logs/run_YYYYMMDD.log` 记录详细过程；若发生异常，会自动将当前画面保存为 `logs/*.png` 方便定位卡住位置。
- **运行单元测试**：
  ```powershell
  python -m pytest -v
  ```
