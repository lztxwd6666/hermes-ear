# Contributing

Please keep personal accounts, host names, model choices and tool credentials out of the source tree. Use a separate Hermes profile for development. Open an issue with the Android version, audio path, headset model, server CPU and steps using invented speech. Remove all tokens, QR codes, transcripts and private URLs from reports.

## Local checks

Use Python 3.12, a JDK 17 installation, Android SDK 35 and Build Tools 34.0.0.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
ruff check voice-server hermes-plugin deploy tests android/prepare.py
ruff format --check voice-server hermes-plugin deploy tests android/prepare.py
pytest -q
python android/prepare.py
(cd android && ./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug)
```

## Integration checks

Download weights only after reviewing [upstream terms](THIRD_PARTY.md). The speech tests run on CPU. The optional stack test builds a voice image and runs the real Hermes gateway with a local model fixture in its own temporary Compose project. It needs Docker access and loopback port 18092. It creates test keys and tears down its own containers. The model fixture never makes service bookings.

```sh
export EAR_MODELS="$PWD/.models"
PYTHONPATH=voice-server python -m ear.models
pytest -q -s tests/test_speech.py
bash tests/stack_smoke.sh
```

The ASR research scripts in `experiments/model-asr` have their own PyTorch and Transformers dependencies. Follow their README if changing that experiment.

## Review criteria

- Keep the phone protocol backwards compatible or explicitly bump the version.
- Keep ambient inference tool-free and test rejection, disconnects and duplicate messages before adding new actions.
- Include test results and the device checklist for audio routing changes. Use synthetic examples for screenshots.
- Report potential data exposure privately to a maintainer without attaching secrets or real audio.

## Publishing a developer preview

Maintainers can publish a prerelease from `main`. Increment the Android version code, set a version name such as `0.2.0-preview.1`, add `docs/releases/v0.2.0-preview.1.md` and update the download links in both READMEs. Use the exact single-line commit message `Release preview v0.2.0-preview.1` for that version.

After both checks pass, the preview job publishes the debug APK built in that run and a SHA-256 checksum. It downloads the published files to verify them. Use a new version for each preview. Keep signing keys and local pairing data out of Git.
