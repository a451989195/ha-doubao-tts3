# 豆包语音合成 3.0 · Home Assistant

让 **Assist 用中文回答**，也可以让支持播放网络音频的音箱朗读自动化消息。集成使用火山引擎 Doubao Seed-TTS 3.0，支持 Home Assistant 流式分块交付（首块到达即开始播放，异常时首块前自动整段兜底重试），提供 8 种音色、0.5–2.0 倍语速和 24 kHz MP3 输出。

[下载安装包](https://github.com/a451989195/ha-doubao-tts3/releases/download/v1.1.0/doubao_tts3-v1.1.0.zip) · [接入 Assist](#接入-assist) · [音箱试听](#音箱试听) · [常见问题](#常见问题) · [反馈问题](https://github.com/a451989195/ha-doubao-tts3/issues)

> 这是社区维护的云端 TTS 集成，只负责把文字读出来。已有的语音识别、对话助手和其他 TTS 可以继续使用。仅做消息播报时，无需配置大语言模型或麦克风。

## 开始前

- **Home Assistant**　仓库声明的最低版本为 2026.11.0，已在 Core 2026.11.3 上验证。需要管理员权限。
- **火山引擎**　使用自己的豆包语音项目和 API Key。合成会消耗项目额度，可能收费。先查看[官方计费说明](https://docs.volcengine.com/docs/doubao-voice/billing-overview?lang=zh)和项目实际余额。
- **网络**　运行 HA 的主机需要能通过 HTTPS 访问 `voice.cn-beijing.volces.com`。朗读文本和 API Key 会发送到火山引擎北京区域。密钥保存在本机 HA 配置中，请保护配置及备份。

### 准备语音项目

1. 打开[豆包语音开通管理](https://console.volcengine.com/speech/new/setting/activate?projectName=default)。链接默认进入 default 项目，使用其他项目时请先切换。
2. 确认目标项目已开通 **语音合成 3.0**。仅开通语音识别或合成 2.0 无法验证 3.0 权限。
3. 在同一项目的 **开发者 → API Key** 中获取可用密钥。[打开默认项目的 API Key 管理](https://console.volcengine.com/speech/new/setting/apikeys?projectName=default)
4. 请复制完整的密钥值，勿填 Key ID、Access Key ID 或 App ID，也不要加 `Bearer ` 前缀。密钥只填在自己的 HA 中。

## 安装

以下方式任选一种。**安装下载插件文件，添加集成才会创建 TTS 实体。**

### 方式一 · Marketplace 或 HACS 自定义仓库

复制仓库地址：

```text
https://github.com/a451989195/ha-doubao-tts3
```

1. 在 Marketplace 打开自定义仓库管理。使用 HACS 时，点右上角 **⋮ → Custom repositories**。如提示连接 GitHub，请按页面指引授权。
2. 粘贴上面的完整地址。如果需要选类别，选 **Integration（集成）**，然后添加。
3. 搜索 **Doubao TTS 3.0**，选择最新稳定版并下载安装。按页面提示重启 HA。如果已经能打开插件的设置表单，可以直接继续。
4. 继续下方「添加集成」。如在默认目录搜不到插件，先确认自定义仓库已添加成功。

[HACS 自定义仓库说明](https://www.hacs.xyz/docs/faq/custom_repositories/)

### 方式二 · 手动安装 ZIP

1. 从 [Releases](https://github.com/a451989195/ha-doubao-tts3/releases/latest) 下载附件 `doubao_tts3-v1.1.0.zip`。解压后找到 `custom_components/doubao_tts3`。如果下载的是 GitHub 生成的 Source code，请先打开最外层项目目录。
2. 找到 HA 的 `configuration.yaml` 所在目录。将解压出的 `doubao_tts3` 文件夹复制到该目录的 `custom_components` 下。目录不存在时先创建，保留已有其他集成。
3. 检查路径后重启 Home Assistant。无需编辑 `configuration.yaml`。

```text
配置目录/
├── configuration.yaml
└── custom_components/
    └── doubao_tts3/
        ├── manifest.json
        ├── __init__.py
        ├── api.py
        ├── config_flow.py
        ├── tts.py
        ├── strings.json
        └── translations/
```

## 添加集成

打开 **设置 → 设备与服务 → 添加集成**，搜索 **Doubao TTS 3.0**。如果已在安装页面打开同名配置表单，直接填写即可。

| 配置项 | 首次建议 | 说明 |
| --- | --- | --- |
| API Key | 自己的豆包语音项目密钥 | 同一 HA 实例仅支持一个配置条目 |
| 音色 | 团子 | 也可选知性女声、温柔小雅、温柔淑女、小天、云舟、悠悠君子、阳光青年 |
| 语速倍率 | 1.0 | 0.5 最慢，2.0 最快。想稍快一点可试 1.1 |

提交时集成会合成“你好”验证配置，消耗少量额度。**这一步不会自动播放声音。** 成功后打开集成的实体列表，记下实际实体 ID，通常为 `tts.doubao_tts_3`。后续可从集成的配置选项调整音色和语速。

## 接入 Assist

1. 在 **设置 → 语音助手** 中打开手机或语音终端实际使用的助手。建议先记下原语音合成引擎和音色，方便切回。
2. 在 **文字转语音（Text-to-speech）** 中选择 **Doubao TTS 3**，语言选中文。已有语音转文字和对话代理保持不变。
3. 音色留为默认时使用集成设置；助手明确指定的音色优先。保存后，用麦克风问一句“现在几点了？”。
4. 检查是否正确识别、显示回答并听到语音。若只有文字，请查看下方排错表，或用音箱单独测试合成。

## 音箱试听

打开 **开发者工具 → 动作**，切换至 YAML 模式。替换示例中的两个实体 ID，确认播放器音量合适后执行。此动作会让所选播放器出声，可能中断当前播放。

```yaml
action: tts.speak
target:
  entity_id: tts.doubao_tts_3
data:
  media_player_entity_id: media_player.living_room
  message: "你好，欢迎回家。"
  language: zh
  cache: false
```

要在某次自动化中临时使用「温柔小雅」和 1.1 倍语速，可将上例的 `data` 改为以下内容。日常使用默认音色时省略 `options` 即可。

```yaml
data:
  media_player_entity_id: media_player.living_room
  message: "洗衣机已完成洗涤，请记得晾衣服。"
  language: zh
  options:
    voice: multi_female_wenrouxiaoya_v3_uranus_bigtts
    speed: 1.1
```

[插件支持的音色 ID](custom_components/doubao_tts3/api.py) · [HA 播报动作说明](https://www.home-assistant.io/integrations/tts/) · [火山引擎 3.0 接口文档](https://docs.volcengine.com/docs/doubao-voice/seed-tts-3-0-http-streaming?lang=zh)

## 常见问题

| 现象 | 建议检查 |
| --- | --- |
| 添加集成时搜不到 | 确认下载已经完成。手动安装时，检查 `custom_components/doubao_tts3/manifest.json` 是否直接存在，避免多嵌套一层。重启 HA 后刷新页面。 |
| 401 或密钥无效 | 核对项目，复制完整 API Key，检查是否误填 ID、旧版凭据或已停用的密钥。 |
| 403 或无资源权限 | 核对密钥所属项目的合成 3.0 服务与音色权限。先试默认音色，保留现有权限范围。 |
| 429、限流或超时 | 检查并发、额度和 HA 主机网络。暂缓重复请求，查看系统日志。 |
| 提示 Speech to text failed | 语音输入阶段失败，先检查助手的语音识别引擎。可用上面的播报动作独立测试 TTS。 |
| 有文字回复，播放器无声 | 确认助手选择了正确的 TTS、播放器支持 MP3、未静音且能访问 HA 提供的音频地址。手机测试请使用语音输入。 |
| 改音色后没变化 | 检查助手或自动化是否显式指定了音色。换一句新文本或临时关闭缓存再试听。 |

在 **设置 → 系统 → 日志** 中搜索 `doubao_tts3` 或 `Doubao TTS 3.0`。反馈问题请附 HA 版本、集成版本、安装方式、错误类别与复现步骤。请勿贴出密钥、完整配置、音频下载链接或私人对话。

## 更新与回退

- 自定义仓库用户可在原安装工具中检查更新。手动安装用户先备份原插件目录，再用新版替换该目录并重启 HA。
- 想立即恢复原来的播报声音，可在助手中切回原 TTS，并检查引用新实体的自动化。无需删除语音识别插件或重置助手。

## 本地测试

安装 Python 与 `aiohttp` 后，在仓库根目录运行 `python -m unittest discover -s tests`。这些测试覆盖音频流解码和异常结束，不会调用付费接口。
