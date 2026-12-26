# 实况足球兑换码 · 实况足球公众号礼包码批量兑换（Windows）

把实况足球礼包码的**整段分享文字**粘进去，它自动在已登录的 Windows 电脑版微信里，进入《实况足球》官方公众号的私信窗口，逐条发送兑换码并记录公众号回复。

> 个人免费分享的非官方工具，**不是网易官方软件或接口**。它只操作你电脑上已经登录的电脑版微信，不读取微信数据库，不保存、不上传你的账号或密码。

**本项目是源代码公开的（open source）**：上面这份 `pes_redeem.py`、`pes_redeem_gui.py` 是实际运行在发布版 exe 里的代码；你可以审查，也可以按下面步骤自行重现或自行构建。

## 下载（Windows 10 / 11，64 位）

- **推荐：**[下载压缩包（约 24.3 MB）](https://github.com/xg-nissen/pes-redeem-code/releases/latest/download/PES-Redeem-Code-v1.0.1-win64.zip)，内含 exe + 中文使用说明。
- 或者：[直接下载单文件 exe（约 24.6 MB）](https://github.com/xg-nissen/pes-redeem-code/releases/latest/download/PES-Redeem-Code-v1.0.1-win64.exe)。不用装 Python。
- [SHA256SUMS.txt](https://github.com/xg-nissen/pes-redeem-code/releases/latest/download/SHA256SUMS.txt) 校验下载是否完整。
- 发布页：<https://github.com/xg-nissen/pes-redeem-code/releases/latest>

> 版本：v1.0.1，2026-12-26。文件名及校验值见下文。

## 怎么用

1. 打开并登录电脑版微信，让它停在**主界面**（不要最小化，不要只放系统托盘，也别被其它窗口挡住）。这个微信号需要已关注《实况足球》公众号；不用你事先找到它。
2. 双击 `实况足球兑换码.exe`。单文件，不用装 Python，不用任何安装脚本。
3. 把整段分享内容粘进输入框（标题、说明、作者署名都不用删），或复制后点「读取剪贴板原文」。只识别 8–20 位的大写兑换码（纯大写字母或含数字都可以，像 BDGSFDMBHWB 这种纯字母码也能识别），中文说明自动忽略，重复码自动去重。
4. 点「开始批量兑换」，然后松手别动鼠标键盘。程序自动：

   `微信左侧「通讯录」→ 顶部搜索「实况足球」→ 点名称完全一致的《实况足球》公众号 → 点「私信」→ 发送「兑换码」→ 等「请输入兑换码:」→ 发一条兑换码 → 读回复`

   一次提示只受理一条码，所以**每条码前都会重新发一次「兑换码」**。
5. 结果看列表与「历史记录」。奖励请自行到游戏内【礼物盒／邮件】领取，程序不读取游戏、不确认到账。

更多细节见 [USAGE-zh-CN.txt](USAGE-zh-CN.txt)。

## 更新记录

- **v1.0.1（2026-12-26）**：修复解析规则过窄的问题。之前要求码里必须同时有数字，导致纯大写字母的 11 位兑换码（如 `BDGSFDMBHWB`）被当成说明文字漏掉；现在纯大写字母码和含数字码都能识别。常见英文全大写说明词仍会忽略。新增 4 项解析回归测试（共 29 项）。
- **v1.0.0（2026-12-20）**：首个公开版本，通讯录→搜索《实况足球》→私信→发『兑换码』触发→逐条发码→识别回复。

## 已实测范围与边界

- Windows 11 + 电脑版微信 **4.2 / 4.2.1（64 位）**；PyInstaller 单文件 exe 已在只含 exe 的干净临时目录中运行。
- 冷启动（微信停在主界面、未预打开公众号聊天）时，实际自动走完「通讯录 → 搜索实况足球 → 公众号 → 私信 → 发『兑换码』→ 发码 → 读取回复」全流程。测试使用明显无效的假码，公众号回复「兑换码不存在，请核对」，工具正确记为「未通过」并写入本机日志。
- 「兑换成功」只按公众号回复 `兑换成功，请前往游戏内-【礼物盒】领取奖励` 判定，不是工具自己猜的。
- **运行时需要电脑解锁、微信保持主界面可见，并且会占用鼠标键盘**；它是自动填表，不是可无人看管的挂机。
- **不会**自己启动微信、唤醒托盘中的微信、或切换/登录另一个账号；如果读不到微信主界面，只会提示你先打开。
- **不会**处理角色绑定、手机号验证、领取上限等；具体以公众号或游戏实际提示为准。
- 对回复不明的码记为「结果未知」并暂停，**不会自动重试**；在同一账号进度分组中，已成功或明确拒绝的码重跑会跳过。
- **只按屏幕控件和文字响应**；微信或公众号改版后可能失效。遇到未知界面/回复会停下或记为未知，不会把失败当成功。
- 程序没有数字签名。别人的电脑首次运行时可能出现 Windows SmartScreen“未知发布者 / 已保护你的电脑”；确认来源可信后可选「更多信息 → 仍要运行」。

## 从源码运行（开发 / 审查用）

需要 Windows 10/11、Python 3.12（64 位）。推荐在虚拟环境里：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
rem 直接运行图形界面（需要可用桌面）：
.venv\Scripts\pythonw.exe pes_redeem_gui.py
rem 或者双击已创建环境的 run.bat / setup.bat
```

- `pes_redeem.py`：微信公众号导航、UI 自动化、解析、发送、回复识别、本地进度/日志。
- `pes_redeem_gui.py`：Tk 图形界面；启动后台线程时初始化该线程的 COM/UIAutomation。
- `test_logic.py`：**完全不操作微信**的单元/流程测试：`python test_logic.py`（25 项）。
- 命令行：`python pes_redeem.py --help`；`--dry-run` 只解析预览，不操作微信。直接传码会进入终端历史，请自行注意。
- 运行或测试时请勿把你真实的 `logs/`、`last-input.txt`、`last-account.txt` 提交或发出去（`.gitignore` 已忽略它们）。

## 自行构建 exe（可重现）

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe tools\make_onefile.py
```

构建使用 PyInstaller 6.22.3 `--onefile --windowed`，产物为 `dist\实况足球兑换码.exe`，同时生成同名 spec 到 `build\` 下。PyInstaller 输出一般不会与发布的 exe 逐字节一致（内嵌的导入时间戳、外部工具版本差异等）；**应用自身两个模块的字节码应与发布版一致**，可用 PyInstaller 的 `archive_viewer` / `CArchiveReader` 对照。`requirements-build.txt` 列出了测试和构建时使用的版本，`tools/make_onefile.py` 是完整的打包脚本。

## 文件与隐私（担心安全请看这一节）

- **源代码公开**：`pes_redeem.py`、`pes_redeem_gui.py`、`tools/make_onefile.py` 就是运行的代码。没有闭源组件、没有下载执行的额外脚本、没有上传服务器。
- **网络**：应用运行时代码不发起任何网络连接（没有 requests/urllib/socket/http 请求）；仅本机 Windows 界面自动化。第三方依赖自身不由本项目控制，它们会随 PyInstaller 一起打进 exe；构建时只从 pip 安装。
- **系统调用面**：`ctypes`/`win32*`/`uiautomation`（只读控件文本、鼠标点击、键盘剪贴板输入、枚举窗口、读写本机文件）、`tkinter`（界面）。可以全文搜索 `pes_redeem.py` 与 `pes_redeem_gui.py`。
- **数据存储**：首次运行在 exe 所在目录自动新建 `logs/redeem-log.csv`、`logs/progress.json`、`last-input.txt`、`last-account.txt`，只保存在本机。兑换码与结果会以**明文**存在这些文件里，不要把它们发给别人。
- **不包含任何用户数据**：仓库和 Release 中没有真实用户的兑换码、账号进度、历史日志、账号或 Cookie；测试与打包只用了明显无效的合成码。日志、进度文件夹已列在 `.gitignore`。
- 一个本机 UI 自动化工具无法证明“绝对安全”；有疑问请先读源码、自行运行测试或自行构建，或不用它。

## 校验与版本（v1.0.1）

Release 资产：

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `PES-Redeem-Code-v1.0.1-win64.exe` | 25,838,084 字节 | `a0fbb011d746b8f558cf523dca16693ab8ed6e0043f05702dcbbf229df947644` |
| `PES-Redeem-Code-v1.0.1-win64.zip` | 25,508,659 字节 | `e3d117d9c79e4dd52ce8000c6ad4bde3908d728a07eb15341aaeb91afbb71069` |

在 Windows PowerShell 中可运行 `Get-FileHash .\PES-Redeem-Code-v1.0.1-win64.exe -Algorithm SHA256` 对照。

## 许可证

[MIT License](LICENSE) —— 可以查看、修改、再分发；按“现状”提供，不附带任何担保。

---

非官方个人项目。仅供学习与个人使用；请遵守微信与游戏平台的使用规则。
