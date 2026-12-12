# Speech and model adapters

The voice server runs one process per private instance. It owns the speech engine and SQLite connection. The Android client sends one stream of mono 16 kHz audio. Hermes owns language inference, agent conversations, tools and scheduled work.

## Change the speech engine

The contract lives in [audio.py](../voice-server/ear/audio.py). Set `EAR_ENGINE=my_speech:create` and provide an importable `my_speech.py` in the voice image. The server calls `create(Path(EAR_MODELS))` once at startup and skips the default downloads. A Compose override can mount the file at `/app/my_speech.py:ro` and your own model directory at `/models:ro`. Build your own voice image for additional Python dependencies.

| Method | Contract |
| --- | --- |
| `create_stream()` | Return a new recognizer state per utterance. Keep it cheap. |
| `transcribe(stream, pcm, final)` | Accept new little-endian signed 16-bit samples. Return the full hypothesis. Flush with `final=True`, even with empty input. |
| `embedding(pcm)` | Return a unit vector of fixed size for one speaker, or `None` when uncertain. Re-enroll after changing the model. |
| `speak(text)` | Return `(sample_rate, pcm_bytes)`, mono signed 16-bit LE. |

Recognition, embedding and synthesis run on workers. Synchronize non-reentrant engines. A cancelled synthesis may still be finishing on a worker. The default engine serializes TTS and discards stale playback IDs. Tune `EAR_SPEAKER_THRESHOLD` with consented recordings from your own device. The default cosine threshold is 0.38. A voice match is a convenience signal with false accepts and rejects.

The Android wake detector uses pinyin tokens in [wake.txt](../android/app/src/main/assets/wake.txt). Rebuild the APK to change the words, update `WAKE` in [assistant.py](../voice-server/ear/assistant.py) for the server fallback and test both. Voice activity uses a local adaptive energy gate. Bluetooth microphones can filter room speech before Android receives it. Select the phone microphone for ambient capture.

## Change the language model

The Compose instance reads `runtime/hermes/config.yaml` and `runtime/hermes/.env`. Select a model with `docker compose run --rm --no-deps hermes model` while the gateway is stopped. In a named endpoint installation, update both `model` and the optional `auxiliary.ear_voice` mapping, or remove the auxiliary mapping to let that slot follow the main model. Restart with `docker compose up -d`. Protect both files. Test automatic routing as well as chat with synthetic input before using a different provider.

The original [ASR experiments](../experiments/model-asr/README.md) remain separate. A local checkpoint, a GPU and an account with any particular service are optional. Larger ASR and multimodal models require their own adapters and compatibility tests.
