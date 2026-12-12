![Hermes Ear — Your voice. Your agents.](docs/assets/cover.png)

<p align="center">
  <strong>Talk to Hermes through your headphones. Keep talking while your tasks run.</strong>
</p>

<p align="center">
  <a href="https://github.com/lztxwd6666/hermes-ear/releases/tag/v0.2.0-preview.1"><code>0.2.0&nbsp;Preview&nbsp;1</code></a> &nbsp; <code>Android&nbsp;12+</code> &nbsp; <code>Hermes&nbsp;Agent</code> &nbsp; <code>CPU&nbsp;speech</code> &nbsp; <a href="LICENSE"><code>MIT</code></a>
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md"><strong>简体中文</strong></a><br>
  <a href="#quick-start">Quick start</a> · <a href="#architecture">Architecture</a> · <a href="#privacy">Privacy</a> · <a href="#contributing">Contributing</a>
</p>

**Hermes Ear** connects an Android phone and ordinary headphones to your own [Hermes Agent](https://github.com/NousResearch/hermes-agent). Start listening, say **你好贾维斯** (“Hello, Jarvis”), and give it something to do. You can start another task, refine the first one or just chat. When a result is ready, a soft chime lets you know. Say **讲** (“Tell me”) when you're ready to listen.

<p align="center">
  <a href="docs/screens/listening.png"><img src="docs/screens/listening.png" alt="Listening to a question while tasks run" width="30%"></a> &nbsp;
  <a href="docs/screens/conversation.png"><img src="docs/screens/conversation.png" alt="Today shows a conversation and a request to update a route" width="30%"></a> &nbsp;
  <a href="docs/screens/tasks.png"><img src="docs/screens/tasks.png" alt="The route is in progress with an update pending, and the packing list is ready" width="30%"></a>
</p>

<p align="center"><em>Listen · Today · Tasks</em><br>Android UI tests render these screens with fictional conversations and tasks.</p>

## Two tasks, one conversation

Imagine packing for a weekend bike ride. Your hands are full and you still need a route.

| What you say | What happens |
| --- | --- |
| “Plan a Saturday ride around West Lake.” | Hermes starts a route plan in its own conversation. |
| “Make me a packing list too.” | A second task starts alongside the first. |
| “For the route, avoid busy roads.” | Once matched to the route, the update waits for its current step to finish. Hermes continues in the same conversation with the new constraint. |
| “How do I choose the right gear for a hill?” | The main chat stays available while both tasks run. |
| *Chime.* **“讲。”** | You hear a pending result. Long replies are shortened for playback. The full text is available on the phone. |

These examples translate the Chinese interaction. For an exact target, tap **补充** on a specific task. Speak during playback to interrupt. For about ten seconds after a reply, the assistant checks whether your next sentence is a follow-up.

> [!IMPORTANT]
> **Listening starts when you turn it on.** Detected speech, including speech before the wake word, reaches your paired voice server for transcription. Get consent from everyone present. Optional ambient analysis has a separate switch and defaults to off. [See where data goes](#privacy).

## Quick start

This independent developer preview supports one user and one paired phone per instance. The interface, wake words and command shortcuts are Chinese-first. Docker Compose starts the speech service and a dedicated Hermes gateway with the Ear plugin.

| What you need | Details |
| --- | --- |
| Phone | Android 12+ on arm64 or x86_64. Headphones are optional in explicit speaker mode. |
| Server | A Linux or WSL2 host the phone can reach, Docker Compose v2, Python 3.11+ and OpenSSL with `-addext`. Run as a regular user. |
| Speech | The default stack runs on CPU. Allow about 1.2 GB for the initial speech downloads plus space for images, extraction and state. [Model sources and terms](THIRD_PARTY.md) |
| Language model | Select a model in Hermes or bring a local or hosted OpenAI-compatible endpoint. Compute, billing and retention depend on that choice. |

### 1. Start a private server

Replace `192.0.2.10` with a **LAN address or private DNS name reachable from the phone**. Choose your timezone for daily transcript cleanup. Follow the prompt to select a Hermes model.

```sh
git clone https://github.com/lztxwd6666/hermes-ear.git
cd hermes-ear
./deploy/start.sh 192.0.2.10 --timezone Asia/Shanghai
docker compose ps
```

<details>
<summary><strong>Already have an OpenAI-compatible endpoint?</strong></summary>

On first setup, substitute this command for the start command above. Replace the example URL and model. Enter the key at the hidden prompt.

```sh
./deploy/start.sh 192.0.2.10 --provider private \
  --base-url https://model.example.org/v1 --model example/chat
```

For an existing installation, run `./deploy/start.sh` without arguments to keep its configuration. The [operations guide](docs/operations.md) covers changing providers, replacing the pairing and using a separate Hermes installation.

</details>

Wait for `voice` to show `healthy`. First-time model downloads and initialization can take several minutes. Keep WSS access on TCP port `8090` restricted to your private network.

### 2. Get the Android client

**[Download the Android preview APK](https://github.com/lztxwd6666/hermes-ear/releases/download/v0.2.0-preview.1/Hermes-Ear-v0.2.0-preview.1-debug.apk)** · [Release notes and SHA-256](https://github.com/lztxwd6666/hermes-ear/releases/tag/v0.2.0-preview.1)

This debug-signed build requires the server above. If Android reports a signature conflict with a previous test build, make sure you can pair again before uninstalling it. Uninstalling removes local pairing data.

To build from source, install JDK 17, Android SDK 35 and Build Tools 34.0.0, then set `ANDROID_HOME`. Run these commands from the repository root.

```sh
python3 android/prepare.py
(cd android && ./gradlew :app:assembleDebug)
```

Install `android/app/build/outputs/apk/debug/app-debug.apk` for testing. Use your own signing configuration and review model redistribution terms before distribution.

### 3. Pair and try a voice command

1. Open `runtime/pair.svg` on a private screen. Select **配对服务器 → 扫描二维码** on the phone. You can also paste `runtime/pair.json`. Both contain the device key. Keep them private.
2. Wait for **Hermes 在线**. Send `你好` in **今天 → 对话** to test the language model with the microphone off.
3. In **设置**, select headset audio, phone mic with headset playback, or phone speaker mode. With consent, start listening. Say `你好贾维斯`. After `我在` (“I'm here”), try `新任务，列一份骑行清单` (“New task, make a cycling checklist”).
4. Tap **暂停收听** in the app or the ongoing notification to pause. The app also tries to pause when a headset disconnects or a call takes over.

<details>
<summary><strong>See the first launch, pairing and audio settings screens</strong></summary>

<p align="center">
  <a href="docs/screens/home.png"><img src="docs/screens/home.png" alt="First launch before pairing" width="30%"></a> &nbsp;
  <a href="docs/screens/pair.png"><img src="docs/screens/pair.png" alt="Pairing options without credentials" width="30%"></a> &nbsp;
  <a href="docs/screens/settings.png"><img src="docs/screens/settings.png" alt="Microphone selection and speaker enrollment" width="30%"></a>
</p>

</details>

## Architecture

[![Android sends speech over WSS to a self-hosted voice server. Hermes isolates chat and parallel tasks. Ambient suggestions require confirmation.](docs/assets/architecture.svg)](docs/assets/architecture.svg)

| Component | Responsibility |
| --- | --- |
| [Android app](android/app/src/main/java/org/hermesear/app) | Kotlin and Jetpack Compose. A foreground service handles capture, playback and interruptions. Local speech detection and Zipformer keyword spotting run on the phone. Opus or PCM travels over WSS. |
| [Voice server](voice-server/ear) | FastAPI and SQLite. Streaming Chinese and English Paraformer ASR, optional CAM++ speaker verification and MeloTTS synthesis. The server tracks the daily timeline, task revisions and unread results. |
| [Hermes platform plugin](hermes-plugin/ear) | A main conversation and a separate Hermes conversation per task. Intent classification, recall and ambient suggestions run as separate model calls with tools disabled. |
| [Wire protocol](protocol/README.md) | Message acknowledgements, revisions, playback receipts and reconnects. Stale results cannot overwrite newer progress. Interrupted readouts stay unread. |

**What can an agent actually do?** Drafting a checklist only needs a language model. Checking live availability, booking a table or placing an order requires the appropriate Skills, plugins or MCP services installed and authorized in the dedicated Hermes instance. Most tool calls ask for a one-time phone decision by default. The [approval rules](docs/operations.md#using-hermes) list exceptions such as web search.

Unanswered phone requests expire after 90 seconds. Stopping a task cannot undo a completed action. If a task says **需核实** (“Check status”), verify the outcome with the destination before resuming. For orders, check the merchant's receipt.

## Privacy

| Data | Where it goes |
| --- | --- |
| Microphone audio | While listening, the phone sends detected speech to the paired voice server, including speech before the wake word. The default service does not write raw audio files. Disconnected audio is dropped. |
| Daily transcript and chat | The server stores text in SQLite. Daily entries and pending suggestions expire at local midnight or next startup. Manual clearing is available. |
| Addressed speech and recall | Conversation, short follow-up classification and selected passages for explicit recall can reach the chosen model, including a cloud provider. |
| Ambient analysis | **Off by default.** When enabled, new ambient text and task titles go to a tool-free model call in minute batches. A suggestion needs phone confirmation to start or update a task. Text from disabled periods is skipped. |
| Voiceprint and tasks | An optional speaker vector stays on the voice server until deleted. A voice match only helps distinguish speakers. Clearing today leaves delegated tasks, Hermes sessions, memory, backups and data already received by providers intact. |

Protect `.env`, `runtime/`, pairing codes and logs. Reproduce issues with invented speech and remove addresses, account details, credentials and personal conversations from reports.

## Common questions

<details>
<summary><strong>What if the phone cannot connect or the agent stays silent?</strong></summary>

Check that the phone can reach the paired host and port. WSL2 loopback access alone does not demonstrate phone connectivity. Follow the [health checks](docs/operations.md#startup-and-health) to verify both `speech` and `hermes`, then try typed chat. If automatic routing times out, select **对话** (chat), **新任务** (task) or **回顾** (recall) directly.

</details>

<details>
<summary><strong>Why does my headset miss other voices?</strong></summary>

Bluetooth call processing can filter out the room. With permission, try **环境收听** to use the phone microphone with headset playback. Wake accuracy, battery drain, screen-off lifetime, call handling and latency depend on the actual hardware. Use the [device checklist](docs/device-checklist.md) to measure them.

</details>

<details>
<summary><strong>Can I replace the wake word, speech stack or language model?</strong></summary>

Yes. Update the Android keyword file and server fallback together, then rebuild the APK. The voice server loads custom engines through `EAR_ENGINE`. Hermes handles the language model. See the [adapter guide](docs/models.md).

</details>

## Contributing

Start with the [contributor guide](CONTRIBUTING.md). Python tests cover task state, approvals and protocol behavior. Android tests exercise the UI and speech detection. An [isolated integration test](tests/stack_smoke.sh) runs the real Hermes gateway against a fixture model to exercise concurrent tasks, updates and phone approvals. Reports from the [physical device checklist](docs/device-checklist.md) are especially welcome.

[Operations](docs/operations.md) · [Protocol v1](protocol/README.md) · [Model adapters](docs/models.md) · [ASR research](experiments/model-asr/README.md) · [Third-party notices](THIRD_PARTY.md)

Original code is available under the [MIT license](LICENSE). Hermes Ear is an independent community project. Dependencies and models retain their own licenses.
