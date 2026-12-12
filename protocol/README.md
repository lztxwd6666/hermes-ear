# Ear protocol v1

One voice instance has two WebSocket channels. Use TLS and the `Authorization: Bearer …` header with a different random secret for each channel. The phone connects to `/ear`, the Hermes platform connects to `/bridge`. A new connection replaces the previous connection on the same channel (close 4001). HTTP `GET /health` exposes boolean `ok`, `speech`, `hermes`. Pairing JSON contains the WSS `url`, device `key` and the Base64 SHA-256 `pin` of the DER leaf certificate. The client checks its validity and hostname. Use a private network. Pairing is reusable until credentials are rotated.

Messages are UTF-8 JSON objects with a `type` property except for microphone frames. Use Unix seconds for `ts` and `expires`. A unique turn ID is 8–64 ASCII letters, digits or hyphens. Job revisions start at 1. UI captions can be localized independently.

## Phone

| Direction | Events and fields |
| --- | --- |
| Server → phone | `hello` supplies version 1, online, ambient, voiceprint, most recent history, jobs, approvals and proposals. `gateway` updates online. |
| Phone → server | `begin` with codec `opus` or `pcm` opens a single utterance. Send one raw Opus packet per binary message or 16 kHz signed little-endian PCM16 mono. Send `wake` during the utterance if the local detector fired. Finish with `end` or abort with `discard`. Audio is never retried. |
| Server → phone | `partial` has transient text. `line` carries seq, ts, kind, text and optional speak, manual, proposal or reading. Kinds are ambient, user, assistant and suggestion. |
| Phone → server | `turn` has id, text, mode and optional job. Modes are auto, chat, new, append, stop, continue, recall. Only resend with the original id until `ack`. Acknowledgement means accepted by the voice service. |
| Server → phone | `task` carries job and cue. Job fields include id, title, rev, status, result, pending, updated and unread. `hint` has a short notification. |
| Phone → server | `read` with job requests a spoken result. Its line carries reading.id and reading.rev. `speak` with a new id and text requests audio. `interrupt` cancels playback. `heard` with job and rev acknowledges successful playback. |
| Server → phone | `audio` has id, rate and Base64 PCM16 mono. `audio_end` has id and ok. Ignore chunks that do not match the current playback. |
| Both | `approval` carries id, text and expires to the phone. Return the same id and a boolean allow. `closed` removes it. `proposal` with id, accept and an optional job ignores, starts or appends a suggestion. `resolved` removes it. |
| Phone → server | `history` requests up to 80 entries before a seq. `clear` drops today's timeline and suggestions. `consent` controls future ambient analysis via enabled. `enroll` uses the next utterance for a speaker vector and `forget` deletes it. |
| Server → phone | `history`, `reset`, `consent`, `voiceprint`, `idle` and `error` update the client. |

After an assistant reply plays successfully, the phone sends `played` to extend the follow-up window. Notification sounds and ambient hints never open that window.

## Hermes

`route` → `intent`, `analyse` → `analysis` or `analyser_error`, and `recall` → `recalled` run without tools and are correlated by id. A suggestion cannot dispatch an agent. Only a separate, confirmed phone turn can do that.

`turn` and `stop` identify a Hermes DM with chat, id and rev. The conversation uses `main`. Each job has its own chat. A scheduled result from outside a tracked DM becomes a `notice`. The adapter emits `result`, `stopped` or `failure` with a distinct event id and keeps unacknowledged results in process memory. `received` marks delivery. `approval` → `decision` → `closed` is separate from task completion.

## Recovery

The SQLite store remembers received event and user IDs for seven days. A retry can deliver a result twice over the wire. Stale revisions never replace newer ones. Supplementary text is queued until the current step finishes, then dispatched in the same DM with a newer revision. A transport failure can leave an operation in an unknown state. No unverified external operation is automatically restarted. Verify the actual outcome before continuing. A stop cannot undo an action already taken.
