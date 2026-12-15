# Doubao TTS 3.0 for Home Assistant

独立中文语音合成集成。提供 8 种预置音色和 0.5–2.0 倍语速。默认团子、1.0 倍，输出 24 kHz MP3。可与其他识别和合成引擎共存。社区项目，与火山引擎及 Home Assistant 官方无隶属关系。

## 安装与使用

1. 在 Home Assistant Marketplace 或 HACS 中将本仓库添加为自定义集成并安装。手动安装时将 `custom_components/doubao_tts3` 复制到配置目录下的 `custom_components`。如果未发现集成，请重启 Home Assistant。
2. 在设备与服务中添加 Doubao TTS 3.0，使用已开通语音合成 3.0 的豆包语音项目 API Key。验证会合成一句“你好”。
3. 在 Assist 助手中选择 Doubao TTS 3，语言选中文。集成选项可调整默认音色和语速，助手中指定的音色优先。仅支持中文。若需回退，切回原合成引擎。

文本与 API Key 通过 HTTPS 发往火山引擎北京区域，消耗语音合成额度，可能产生费用。密钥保存在 Home Assistant 配置中，请保护配置和备份。不会读取其他集成的凭据。

[接口文档](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh) · [计费](https://docs.volcengine.com/docs/doubao-voice/billing-overview?lang=zh)

本地测试需要 Python 和 aiohttp，运行 `python -m unittest discover -s tests`。
