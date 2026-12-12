# Operating one private instance

## Startup and health

The root Compose file runs one voice server and one dedicated Hermes gateway. Use one project directory per user. Compose reads deployment keys from the root `.env`. Do not print an expanded Compose configuration in a public log.

```sh
docker compose config --quiet
docker compose ps
docker compose exec -T voice python -c 'import ssl,urllib.request; print(urllib.request.urlopen("https://localhost:8090/health",context=ssl.create_default_context(cafile="/tls/cert.pem")).read())'
```

The health output has three booleans. `speech` means the models loaded. `hermes` means the bridge is connected. Send a synthetic chat and a task to verify the upstream model. The app also supports a typed conversation through **今天**. If the automatic intent call times out, select **对话** or **新任务** explicitly. A disconnected gateway can leave ongoing work marked **需核实**. Check the result at the destination before resuming.

Stop with `docker compose stop`. Start with `docker compose up -d`. After editing the Python voice service, rebuild with `docker compose up -d --build voice`. Restart Hermes after editing the mounted plugin or its model configuration. The named volume holds the downloaded models. The bind-mounted `runtime` directory holds private data. Avoid switching the instance during an approval or active task.

## Storage

| File or directory | Contents |
| --- | --- |
| `.env` | Separate device and bridge keys, timezone, Linux UID and GID. Optional `EAR_LISTEN` to bind one IPv4 address |
| `runtime/tls` | TLS private key and public certificate |
| `runtime/pair.json`, `runtime/pair.svg` | Device key, server URL and certificate fingerprint |
| `runtime/voice/ear.sqlite` | Daily text, job results, consent, optional voice vector and message IDs |
| `runtime/hermes` | Dedicated Hermes configuration, accounts, memories, gateway sessions, skills and logs |

The SQLite database is a regular file. Use a private account and encrypted host storage if required. A backup may retain a previously deleted transcript. Clearing the phone pairing removes the phone's local credentials only. To revoke a leaked pairing or renew a certificate, replace the device secret and the certificate on the server and pair again.

## Replace the pairing or change the LAN address

Use a maintenance window. Stop the project, keep a private backup of the current `.env` and `runtime`, and generate a **fresh** instance in a separate directory using `deploy.setup.setup(Path(...), host, zone)`. Keep the existing voice database and Hermes profile. Replace the root deployment keys, `runtime/tls`, `runtime/hermes/ear-cert.pem` and `runtime/pair.json` together with the new files. Reapply any custom `EAR_LISTEN`, speaker or engine settings. Restart with `docker compose up -d --force-recreate`, regenerate the code with `./deploy/pair.sh`, then scan it again. The startup script never overwrites an existing pairing.

If you deploy behind your own TLS proxy, the phone must trust the actual certificate served at its WSS address. Preserve WebSocket upgrade headers. Do not publish the bridge endpoint to other tenants. On WSL2, reachability from the Windows host and the phone can differ from a WSL loopback test. Check the phone network independently.

## Using Hermes

The default stack installs the [ear platform](../hermes-plugin/ear) as a read-only plugin. It never needs your personal agent directory. Add only those Skills, plugins and MCP servers you want the dedicated agent to access. A tool description alone cannot query live availability or complete a payment.

To use a separately managed installation, use Hermes Agent v1.0.0, a dedicated `HERMES_HOME`, and only the Compose voice service. Stop the Compose Hermes gateway before connecting another. Install the `ear` directory under `$HERMES_HOME/plugins`, enable the plugin and its platform, and configure the same approval settings as [setup.py](../deploy/setup.py). Provide the following variables to the gateway process.

| Name | Value |
| --- | --- |
| `EAR_BRIDGE_URL` | `wss://<voice-server>:8090/bridge` |
| `EAR_BRIDGE_KEY` | Bridge key from the project environment |
| `EAR_CA` | Absolute path to the public certificate when using the generated certificate |
| `EAR_ALLOWED_USERS` | `owner` |
| `EAR_HOME_CHANNEL` | `notice` |
| `EAR_GUARD` | `1` |

Run `hermes gateway run` with that profile. The optional auxiliary task is named `ear_voice`. Without an explicit mapping it follows Hermes' model selection. The custom-endpoint setup configures the same model and endpoint for the primary provider and this tool-free task. Keep model keys in the private Hermes environment.

The guard affects the **whole dedicated instance**. Web search, extraction, skills listing, skill viewing and session search skip the extra phone prompt. Other tool requests use Hermes approval handling and the phone's request-specific Allow once or Deny buttons. Unanswered phone prompts expire after 90 seconds. Large requests that cannot fit the review are blocked. Check the exact operation before accepting. A trusted plugin or a command interpreter can perform more than one action. Install only trusted code and use restricted service accounts. Scheduled deliveries use the notice channel. Model provider logging and data retention are outside this service.

For maintainers, the upstream documentation covers [platform plugins](https://hermesagent.com/docs/developer-guide/adding-platform-adapters), [model calls](https://hermesagent.com/docs/developer-guide/plugin-llm-access) and [approval transports](https://hermesagent.com/docs/user-guide/features/plugins).
