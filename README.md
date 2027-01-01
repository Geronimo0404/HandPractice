# HandPractice Demo

**A local piano motion and interactive practice demonstration.**  
本地运行的钢琴指法、三维手部演奏和实体琴跟弹演示。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

HandPractice 将 MusicXML 乐谱转化为可同步播放的五线谱与三维钢琴演奏，并通过实体键盘的 USB MIDI 输入进行跟弹。它的核心是乐谱解析、指法规划与手部动作生成；本版主要展示这一技术路径。

![HandPractice Demo 界面：曲目导入、三维双手示范、五线谱同步和播放控制](docs/images/handpractice-demo.png)

## 现在可以做什么 / Features

- 导入 MusicXML/MXL文件，读取指法，若没有现成指法，则会自动生成指法。
- 三维双手示范、俯视与侧视、与五线谱同步。支持调速、跳转、区间循环及单手练习。
- 支持 USB MIDI 输入，在模拟琴键上反馈用户实际演奏。

## 在Windows上使用

在 Releases 下载 `HandPractice-0.7.1.4-Demo-Windows-x64.zip`，完整解压，双击 `start.cmd`，保持命令窗口打开。使用支持 WebGL/Web MIDI 的 Edge 或 Chrome。第一次连接 USB MIDI 输入时需要同意接入。

## 开发

从源码运行与开发测试见 [docs/development.md](docs/development.md)。

## Credits

本项目借鉴并适配 Hand-thesia 的指法与程序化运动，使用 Google GNM Body 衍生手部资产、Three.js、OpenSheetMusicDisplay、SpessaSynth 和 FreePats 音源。详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [licenses/](licenses/)。

## License

HandPractice 自身包含的代码与文档采用 [MIT License](LICENSE)。第三方组件及其资产继续适用各自许可，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [licenses/](licenses/)。
