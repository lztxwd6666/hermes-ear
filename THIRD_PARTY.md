# Third-party software and model sources

The project license covers original code. Weights and the Android AAR are downloaded at build or first use. Checksums and exact release paths are in [android/prepare.py](android/prepare.py) and [voice-server/ear/models.py](voice-server/ear/models.py). Check upstream terms for your use, including distribution of an APK containing keyword weights.

| Component | Source and accompanying information |
| --- | --- |
| Hermes Agent | [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent), Compose image `nousresearch/hermes-agent:v1.0.0`. Runs as a separate service. |
| Android inference and speech runtime | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), Android AAR v1.12.23 and Python runtime pinned in [requirements.txt](voice-server/requirements.txt). |
| Keyword spotting | [WenetSpeech Zipformer 3.3M, 2024-01-01](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models). Archive README identifies Apache License 2.0. The APK uses int8 epoch-12 encoder, decoder, joiner and tokens. |
| Streaming ASR | [Bilingual Chinese and English Paraformer](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models). The bundled model README declares Apache-2.0 and links to [the conversion](https://huggingface.co/csukuangfj/streaming-paraformer-zh). |
| Voice synthesis | [MeloTTS zh_en](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models), model archive includes the MIT license from [MyShell](https://github.com/myshell-ai/MeloTTS). |
| Speaker verification | [3D-Speaker CAM++ zh-cn 16k](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models). The standalone ONNX file does not bundle a separate license file. Consult [the upstream model](https://www.modelscope.cn/models/iic/speech_campplus_sv_zh-cn_16k-common) before redistribution. |
| Android libraries | [Compose](https://developer.android.com/compose), [OkHttp](https://github.com/square/okhttp), [ZXing Android Embedded](https://github.com/journeyapps/zxing-android-embedded) and their dependencies. Versions are in [app/build.gradle.kts](android/app/build.gradle.kts). |
| Development tools | [Gradle wrapper](https://github.com/gradle/gradle), [Robolectric](https://github.com/robolectric/robolectric), pytest and Ruff. |

The optional [ASR experiment](experiments/model-asr/README.md) includes aggregate error rates on a subset of Google FLEURS. Its README credits the dataset and checkpoint sources. The fixture tests run without a personal model collection or LLM credentials.
