SnapTask 0.5.2 · Windows

开始 / Start
1. 把 ZIP 完整解压。如果旧版仍在运行，从「更多」或 Windows 托盘选择「完全退出 SnapTask」。
2. 双击 Start_SnapTask.bat。需要 64 位 Python 3.11 或更新版本；首次启动仍需联网安装界面组件。
3. 粘贴或选择截图，点「智能提取待办」。不用另外下载模型、设置 AI 账号或填写 API key。

Fully extract the ZIP, quit any older SnapTask from its tray menu, then double-click Start_SnapTask.bat.
The launcher still uses Python and installs the desktop UI dependencies on first launch.
The compact model is already bundled. Paste or select a screenshot and use Smart extract.

试用 / Try it
- 选择 assets/smart_demo_notice.png。试着提取两条待办：交提纲、参加讨论。纯公告应被跳过。
- 右侧可核对每条建议对应的原文、时间和地点。日期不明确时，先补全再设置提醒。程序不会自动保存任务或创建提醒。
- 轻量分类器主要针对常见中文、英文通知；复杂措辞可能漏项。还可用基础识别或手动新增。
- 识别「日期／時間／地點」分行的通知：合并为一条待办；例如 27/11/2026 与「上午十一時三十分至下午一時」会显示为 2026-11-27、11:30–13:00。提醒按你确认的开始时间设置。
- 程序会自动试用 Windows 已安装的中文识别器。如果繁体截图仍显示乱码，请在 Windows 语言设置中检查繁体中文语言的 OCR 功能。SnapTask 不额外下载模型。

升级 / Upgrade
- 原有待办仍存于 %LOCALAPPDATA%\SnapTask\tasks.sqlite3。无需复制或清理这个文件。
- 浮窗、登录自启和提醒设置保留。若把新版放到新目录且以前设过登录自启，在新版设置中重新保存一次。
- 如曾下载 0.5.0 的大模型，可选删除 %LOCALAPPDATA%\SnapTask\models\qwen2.5-1.5b-openvino-4d14c29 单个文件夹释放空间。仅当不再用 0.5.0 智能提取时删除。不要删除整个 SnapTask 数据目录。
- Windows 用户可用 Build_Windows_EXE.bat 自行打包 EXE。智能提取也随构建一起打包。
