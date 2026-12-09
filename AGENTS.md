# Majsoul Daily Automation (`majsoul-daily`)

## 项目定位
基于 **Playwright + OpenCV 模板匹配** 的雀魂（国际服）日常铜币与礼物自动化工具。
核心流程：上号进入大厅 → 清理弹窗 → 商店/杂货屋循环买礼物直至铜币不足 → 领取 15000 复活币 → 安全下号。

## 开发与代码规范
- 运行环境：Python 3.13+，依赖库：`playwright`, `opencv-python-headless`, `numpy`, `pillow`, `pydantic`, `pydantic-settings`。
- 代码风格：严格遵循 PEP 8 与 Python 3.10+ 现代类型注解（`X | None`、`list[T]`、`pathlib.Path`），严禁裸 `except:`，严禁在仓库中硬编码账号密码或 Cookie。
- 自动化原则：采用持久化浏览器上下文（`browser_profile/`）保留官方登录态，仅通过真实鼠标点击 Canvas 交互，不篡改游戏协议。
- 变更验证：每次修改核心逻辑后，必须运行 `pytest` 确认单元测试通过。
