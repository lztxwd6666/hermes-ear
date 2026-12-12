# Physical device acceptance

Record device, Android build, headset, audio mode, connection type, model provider, CPU and battery use. Use synthetic or consented conversations in a private room. The following are targets for a device trial, not measured guarantees.

| Scenario | Check |
| --- | --- |
| First run | Pair a fresh device. Deny the microphone first. Nothing should record until permission and explicit start. |
| Audio routing | Test headset mic and playback, phone mic plus headset playback, and explicit speaker mode separately. Check wired, Bluetooth SCO and BLE audio when available. |
| Daily use | Lock the screen for eight hours. Log battery use, reconnects, missed wakes and false wakes. Use the notification to pause. |
| Interruptions | Start speaking during TTS. Measure from voice onset to silence, aiming for under 200 ms. Test music, calls, headset removal and recovery. |
| Response | Measure from utterance end to first audible answer over at least 30 trials. Record cold and warm p50 and p95. A two-second response is a target. |
| Privacy | Verify ambient-only speech never creates a task. Disable analysis, clear today, toggle consent and cross local midnight. Delete the speaker vector. |
| Concurrent work | Start three tasks, ask a question, add details to one job and stop another. Verify task IDs, pending text, cues, interrupted readout and unread status. |
| Loss of service | Drop Wi-Fi while talking, while waiting for approval and immediately after a user turn. Check for missing or duplicate sends after reconnect. Restart the gateway during work and confirm the uncertain state. |
| Effects | Use a fake booking tool. Exercise Deny, timeout and Allow once, then repeat the call. No real orders or payments. |
