# 开发与从源码运行 / Development

## 从源码运行 / Run from source

需要 Python 3.12、NumPy、现代浏览器以及钢琴 SF2 音源：

1. `python -m venv .venv`，激活虚拟环境。
2. `python -m pip install -r requirements.txt`。
3. 按 [soundfonts/README.md](../soundfonts/README.md) 获取音源。
4. `python server.py`。程序启动本机 HTTP 服务；直接打开 HTML 不等价于运行应用。

## 开发测试 / Development tests

开发测试位于 `tools/` 和 `tools/fixtures/`。最小验证：

```sh
python tools/smoke.py --http-only
python tools/sidebar_records_smoke.py
python tools/invalid_cache_smoke.py
node tools/invalid_interval_smoke.mjs
node tools/midi-hands.mjs
```

需要 Node.js 18+。浏览器集成测试另需 Playwright 和可运行的 Chromium。

架构说明见 [architecture-decoupled.md](architecture-decoupled.md)。
