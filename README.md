# HandPractice — v0.7.1.4 Demo

**A local piano motion and interactive practice demonstration.**  
本地运行的钢琴指法、三维手部演奏和实体琴跟弹演示。

HandPractice 将 MusicXML 乐谱转化为可同步播放的五线谱与三维钢琴演奏，并通过实体键盘的 USB MIDI 输入进行跟弹。它的核心是乐谱解析、指法规划与手部动作生成；本版主要展示这一技术路径，尚不是成熟的音乐教学产品。

## 现在可以做什么 / Features

- 导入 MusicXML/MXL、部分 MuseScore MSCZ 文件，自动生成或读取指法。
- 三维双手示范、俯视与侧视、与五线谱同步。支持调速、跳转、区间循环及单手练习。
- 支持 USB MIDI 输入，在模拟琴键上反馈用户实际演奏；等待正确目标音符后前进，不模拟用户手部。
- 按曲目缓存生成动作与练习记录，支持置顶、重命名、移除和保存独立 XMLHP 工程。
- 使用本地采样音源；不需要云端 AI 或在线曲库。

## Windows Demo

在 Releases 下载 `HandPractice-0.7.1.4-Demo-Windows-x64.zip`，完整解压，双击 `start.cmd`，保持命令窗口打开。使用支持 WebGL/Web MIDI 的 Edge 或 Chrome。打开默认的 A 小调练习即可查看示范；通过侧边栏导入自己的乐谱。点击播放观看示范，暂停状态直接弹琴可进入跟弹。

## 从源码运行 / Run from source

需要 Python 3.12、NumPy、现代浏览器以及钢琴 SF2 音源：

1. `python -m venv .venv`，激活虚拟环境。
2. `python -m pip install -r requirements.txt`。
3. 按 [soundfonts/README.md](soundfonts/README.md) 获取音源。
4. `python server.py`。程序启动本机 HTTP 服务；直接打开 HTML 不等价于运行应用。

开发测试位于 `tools/` 和 `tools/fixtures/`。最小验证：`python tools/smoke.py --http-only`、`python tools/sidebar_records_smoke.py`、`python tools/invalid_cache_smoke.py`、`node tools/invalid_interval_smoke.mjs`、`node tools/midi-hands.mjs`。需要 Node.js 18+。浏览器集成测试另需 Playwright 和可运行的 Chromium。

## 项目结构 / Architecture

- `backend/`：解析、指法、动作规划、骨骼重定向、持久化与动作缓存
- `frontend/`：乐谱、3D、播放及 MIDI 用户界面
- `shared/`：本地 HTTP 接口与 GNM 衍生手部网格资产
- `examples/`：唯一随程序提供的 A 小调基础练习

更多信息见 [architecture](docs/architecture-decoupled.md)。

## Demo 限制 / Known limitations

- 自动指法及动作是近似示范。大跨度、交叉与快速换位仍可能需要人工核对，不能代替教师指导。
- 生成动作缺失或检测到触键不可靠时，受影响的手可能短暂隐藏；音乐与乐谱继续。部分复杂记谱仍有限制。
- MIDI 跟弹重点是音高、和弦和持音关系，不提供完整节奏评分、手指识别或踏板训练。
- 首次长谱导入可能等待；已生成动作后续可复用。本 Demo 并非声称支持所有乐谱。
- 原始谱文件不自动修改。移除曲目将清除本地记录与缓存，已导出的工程及原始文件不受影响。

## Credits

本项目借鉴并适配 Hand-thesia 的指法与程序化运动，使用 Google GNM Body 衍生手部资产、Three.js、OpenSheetMusicDisplay、SpessaSynth 和 FreePats 音源。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [licenses/](licenses/)。

项目自行编写部分的公开许可由维护者在发布前确定；上游组件继续适用各自许可。
