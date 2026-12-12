![Hermes Ear — Your voice. Your agents.](docs/assets/cover.png)

<p align="center">
  <strong>戴上耳机，把事情交给 Hermes。任务在后台跑，你可以接着聊。</strong>
</p>

<p align="center">
  <a href="https://github.com/lztxwd6666/hermes-ear/releases/tag/v0.2.0-preview.1"><code>0.2.0&nbsp;Preview&nbsp;1</code></a> &nbsp; <code>Android&nbsp;12+</code> &nbsp; <code>Hermes&nbsp;Agent</code> &nbsp; <code>CPU&nbsp;speech</code> &nbsp; <a href="LICENSE"><code>MIT</code></a>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong><br>
  <a href="#快速开始">快速开始</a> · <a href="#工作原理">工作原理</a> · <a href="#数据与隐私">数据与隐私</a> · <a href="#参与开发">参与开发</a>
</p>

**Hermes Ear** 把一部 Android 手机、一副普通耳机和你自己的 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 连在一起。开启收听后，说「你好贾维斯」就能提问、交办任务，或者修改正在处理的事。任务完成先响一声，等你说「讲」再读结果。

<p align="center">
  <a href="docs/screens/listening.png"><img src="docs/screens/listening.png" alt="收听页显示正在识别的语音和后台任务" width="30%"></a> &nbsp;
  <a href="docs/screens/conversation.png"><img src="docs/screens/conversation.png" alt="今天页显示新增任务和补充要求的对话" width="30%"></a> &nbsp;
  <a href="docs/screens/tasks.png"><img src="docs/screens/tasks.png" alt="任务页显示路线规划仍在进行，装备清单已经完成" width="30%"></a>
</p>

<p align="center"><em>收听 · 今天 · 任务</em><br>截图由 Android 界面测试渲染，使用虚构对话和任务。</p>

## 想象一次周末骑行

周六想去西湖骑车。你在收拾背包，两只手都没空。

| 你说 | 耳机和手机里发生了什么 |
| --- | --- |
| 「你好贾维斯，新任务，帮我规划周六的西湖骑行路线。」 | Hermes 开始规划路线，主对话仍然可用。 |
| 「贾维斯，再帮我列一份骑行装备清单。」 | 清单进入另一条独立会话，两件事可以同时推进。 |
| 「贾维斯，给骑行路线补充一个要求，避开车多的路段。」 | 识别到目标任务后，补充内容排进路线会话。当前步骤结束后，Hermes 带着原来的上下文继续。 |
| 「贾维斯，请解释一下骑行时怎么选挡。」 | 你和助手继续聊天，不用等两项任务结束。 |
| 听到提示音，**「讲。」** | 耳机播报一条待读结果。长回复只读节选，手机上可以看完整文字。 |

多件事名字相近时，打开 **任务 → 选中对应任务 → 补充**，就能指定把要求加在哪里。播报时可以开口打断。助手答完后约十秒内可以直接接话，系统会判断这句话是不是在跟它说。

> [!IMPORTANT]
> **收听由你主动开启。** 开启后，包含唤醒前谈话在内的人声片段会传到你配对的语音服务器，形成当天转写。请先征得在场者同意。环境分析默认关闭，和收听是两个独立开关。[了解数据去向](#数据与隐私)

## 快速开始

当前为独立社区开发预览版，交互以中文为主。每套实例服务一个人、一部配对手机。标准部署包括语音服务、Hermes 网关及插件，不需要提前安装 Hermes。

| 准备项 | 需要什么 |
| --- | --- |
| 手机 | Android 12 及以上，支持 arm64 和 x86_64。没有耳机也可在设置中主动选择手机外放。 |
| 主机 | 手机能访问的 Linux 或 WSL2 环境，Docker Compose v2、Python 3.11+、支持 `-addext` 的 OpenSSL。使用普通用户运行。 |
| 语音 | 默认在主机 CPU 上推理。首次下载约 1.2 GB 语音权重，另需镜像、解压和运行空间。[模型来源与许可](THIRD_PARTY.md) |
| 大模型 | 自选 Hermes 支持的模型，也可以接入本地或云端的 OpenAI 兼容接口。模型的算力、费用和数据策略由所选服务决定。 |

### 1. 在私有网络启动服务

把 `192.0.2.10` 换成**手机能访问的服务器地址**，可以用局域网 IP 或私有域名。选好时区，它决定何时清理当天转写。按终端提示选择 Hermes 模型。

```sh
git clone https://github.com/lztxwd6666/hermes-ear.git
cd hermes-ear
./deploy/start.sh 192.0.2.10 --timezone Asia/Shanghai
docker compose ps
```

<details>
<summary><strong>已有 OpenAI 兼容的模型接口</strong></summary>

首次部署时，在仓库目录执行下面这条命令，替换上面的启动命令。域名、模型名都是示例。密钥在隐藏输入提示中填写。

```sh
./deploy/start.sh 192.0.2.10 --provider private \
  --base-url https://model.example.org/v1 --model example/chat
```

已有实例直接执行 `./deploy/start.sh` 保留配置。修改供应商、替换配对或接入独立 Hermes 实例请看[运维指南](docs/operations.md)。

</details>

等 `voice` 显示 `healthy`。首次下载和加载模型需要几分钟。默认连接使用 WSS 和 TCP 端口 `8090`，请把访问范围限制在私有网络。

### 2. 获取 Android 客户端

**[下载 Android 开发预览版 APK](https://github.com/lztxwd6666/hermes-ear/releases/download/v0.2.0-preview.1/Hermes-Ear-v0.2.0-preview.1-debug.apk)** · [版本说明与 SHA-256 校验值](https://github.com/lztxwd6666/hermes-ear/releases/tag/v0.2.0-preview.1)

这是调试签名包，需要配合上面的自托管服务使用。如果系统提示与旧测试包签名冲突，请先确认可以重新配对，再卸载旧版。卸载会清除手机上的配对信息。

也可以自行构建。安装 JDK 17、Android SDK 35 和 Build Tools 34.0.0，设置 `ANDROID_HOME`。在仓库根目录运行以下命令。

```sh
python3 android/prepare.py
(cd android && ./gradlew :app:assembleDebug)
```

安装 `android/app/build/outputs/apk/debug/app-debug.apk`。调试包供测试使用。正式分发需使用自己的签名，并核对随包模型的许可。

### 3. 扫码配对，完成第一次对话

1. 在私人屏幕打开 `runtime/pair.svg`。手机选择 **配对服务器 → 扫描二维码**。也可以粘贴 `runtime/pair.json` 的内容。两者都含设备密钥，切勿发送给他人。
2. 看到 **Hermes 在线** 后，先在 **今天 → 对话** 打字发送「你好」，确认大模型能回复。此时无需开启麦克风。
3. 在 **设置** 选择耳机收音、手机收音配耳机播放，或手机外放。取得同意后开启收听，说「你好贾维斯」。听到「我在」后试试「新任务，列一份骑行清单」。
4. 随时在应用或常驻通知里点 **暂停收听**。耳机断开或通话占用音频时，服务会尝试暂停。

<details>
<summary><strong>查看首次启动、配对和音频设置界面</strong></summary>

<p align="center">
  <a href="docs/screens/home.png"><img src="docs/screens/home.png" alt="尚未配对的收听首页" width="30%"></a> &nbsp;
  <a href="docs/screens/pair.png"><img src="docs/screens/pair.png" alt="不含配对凭据的扫码入口" width="30%"></a> &nbsp;
  <a href="docs/screens/settings.png"><img src="docs/screens/settings.png" alt="麦克风选择和声纹设置" width="30%"></a>
</p>

</details>

## 工作原理

[![手机通过 WSS 把语音传到自托管语音服务，Hermes 将普通对话和各项任务分开处理。可选的环境分析需要用户确认才能创建任务。](docs/assets/architecture.svg)](docs/assets/architecture.svg)

| 模块 | 负责什么 |
| --- | --- |
| [Android 客户端](android/app/src/main/java/org/hermesear/app) | Kotlin 与 Jetpack Compose。前台服务负责收音、播放和打断。手机本地做语音活动检测和 Zipformer 关键词检测，通过 WSS 发送 Opus 或 PCM。 |
| [语音服务](voice-server/ear) | FastAPI 与 SQLite。Paraformer 做中英流式转写，CAM++ 可选说话人验证，MeloTTS 合成语音。服务管理当天记录、任务版本和待读状态。 |
| [Hermes 平台插件](hermes-plugin/ear) | 主对话和每项任务都有各自的 Hermes 会话。意图判断、回顾和环境分析单独调用模型，均禁用工具。 |
| [通信协议](protocol/README.md) | 定义消息确认、任务版本、播报回执与断线恢复。旧版本结果不会覆盖新进度，播放中断会保留待读标记。 |

**任务可以做到哪一步？** 整理清单和撰写文稿可以直接交给模型。查实时余票、订座或订餐，需要为这套 Hermes 实例安装并授权对应的 Skills、插件或 MCP 服务。默认配置下，多数工具操作会发到手机，由你单次允许或拒绝。搜索等少数操作例外，详见[审批范围](docs/operations.md#using-hermes)。

手机上的审批请求 90 秒未答复会被拒绝。停止任务无法撤销已经执行的操作。遇到 **需核实** 时，先检查目标系统的记录，再决定是否继续，避免重复提交。实际订单以商家回执为准。

## 数据与隐私

| 数据 | 如何处理 |
| --- | --- |
| 麦克风音频 | 开启收听后，检测到的人声片段会传给配对的语音服务，包含唤醒前的人声。默认服务不写原始录音文件，断线期间的音频不会补传。 |
| 当天转写与对话 | 语音服务存入 SQLite，按配置时区在午夜或下次启动时清理当天记录和待确认线索。可手动清空。 |
| 唤醒后对话与回顾 | 对话、短时接话判断和「回顾今天」选取的相关片段可能发往所选大模型，包括云端服务。 |
| 环境分析 | **默认关闭。** 开启后，每分钟将新增环境文字和任务标题交给禁用工具的模型调用。线索经手机确认后才能新建或补充任务。关闭期间的内容不会补交分析。 |
| 声纹与任务 | 可选声纹向量保存在语音服务，可单独删除。声纹仅辅助判断说话人。清空今天不会删除已委派任务、Hermes 会话或记忆、备份及供应商已收到的数据。 |

请保管好 `.env`、`runtime/`、配对二维码和日志。提交问题时请用虚构语句复现，移除地址、账号、密钥和真实谈话。

## 常见问题

<details>
<summary><strong>手机连不上，或者能打字却没有回复</strong></summary>

先检查手机能否访问配对时的主机和端口。WSL2 内部能访问不代表手机也能访问。按[健康检查](docs/operations.md#startup-and-health)确认 `speech` 和 `hermes` 均为真，再用 **今天 → 对话** 验证模型。自动分流超时时，可以直接选 **对话**、**新任务** 或 **回顾**。

</details>

<details>
<summary><strong>为什么耳机能听清我，却听不清旁边的人？</strong></summary>

蓝牙通话麦克风可能过滤环境声。征得同意后可以试试 **环境收听**，用手机麦克风收音、耳机播放。长时间锁屏、耗电、来电抢占、唤醒率与延迟都需要在具体设备上验证。[真机验收表](docs/device-checklist.md)列出了可复现的测试场景。

</details>

<details>
<summary><strong>可以替换唤醒词、语音模型和大模型吗？</strong></summary>

可以。唤醒词需要同时更新客户端关键词和服务端回退规则，再构建 APK。语音引擎通过 `EAR_ENGINE` 接入，大模型在 Hermes 中配置。见[模型适配指南](docs/models.md)。

</details>

## 参与开发

从[贡献指南](CONTRIBUTING.md)开始。Python 测试覆盖任务状态、审批与协议，Android 测试覆盖界面和语音检测。[独立集成测试](tests/stack_smoke.sh)使用真实 Hermes 网关和模拟模型，可验证并行任务、补充要求与审批流程。欢迎提交不同耳机和手机的[真机测试结果](docs/device-checklist.md)。

[运维手册](docs/operations.md) · [协议 v1](protocol/README.md) · [模型接口](docs/models.md) · [独立 ASR 实验](experiments/model-asr/README.md) · [第三方声明](THIRD_PARTY.md)

原创代码采用 [MIT 许可](LICENSE)。Hermes Ear 是独立社区项目，依赖和模型按各自许可使用。
