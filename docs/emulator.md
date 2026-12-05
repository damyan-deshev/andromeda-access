# Emulator guide

The standalone emulator exposes a controller bus over TCP, a WebSDK HTTP endpoint, UDP discovery and an authenticated test-control API. It uses its own framing and CRC implementation. The operator app uses the production client transport against it.

## Start a three-controller bus

From the repository, with the virtual environment active:

```sh
andromeda-emulator --profiles examples/emulator-profiles.json \
  --tcp-port 15101 --http-port 15102 --discovery-port 30303 \
  --state runtime/emulator/controllers.json \
  --log runtime/emulator/wire.jsonl \
  --launch-info runtime/emulator/launch.json
```

Press Ctrl+C to stop. Restarting with the same state file restores programmed cards and controller state. The three profiles use bus addresses 1, 2 and 3. All listeners bind to loopback.

## Connect an operator workspace

```sh
andromeda-access --data-dir runtime/operator save-controller @examples/local-controller.json
andromeda-access --data-dir runtime/operator serve --open
```

The example selects TCP `127.0.0.1:15101`, bus address 1. In Controllers, Connect to it and add a door using reader 1. To connect the other profiles, add connection records for the same endpoint with bus addresses 2 and 3.

Use the HTTP port with transport `http` to exercise `/sdk/cmd.json`. Discovery uses the configured UDP port and replies to the protocol's discovery query. The interactive Demo mode creates the three profiles and doors automatically.

## Profile fields

`--profiles` reads a JSON array. The supplied examples describe iCON50/739, iCON110/735 and iCON130/735.

| Field | Purpose |
| --- | --- |
| address | Controller bus ID |
| hardware, firmware, serial | Identification fields returned to the client |
| readers, inputs, outputs | Physical interface counts |
| max_cards, max_events | Card and event capacities |
| time_schedules | Advertised schedule slots |
| mode | Reader-to-door grouping |

`--state` selects persistent controller memory. `--log` records wire requests and responses. `--launch-info` writes the assigned ports and a fresh control token to a private JSON file.

## Test-control API

`GET /emulator/state` and `POST /emulator/ACTION` use the `X-Emulator-Key` header from the launch file's `control_token`. The helper reads that file and presents a card:

```sh
python examples/present_card.py runtime/emulator/launch.json 123 --address 1 --reader 1
```

The `present` action accepts `address`, `number` and `reader`. Presentations evaluate card rights and schedules, activate the simulated relay on a grant, and enqueue an event for the operator app to receive.

Additional actions in `Module.control` support deterministic clock advancement, master enrollment, card seeding and response faults. The executable tests show concrete payloads and assertions for these controls:

- `test_emulator.py`: TCP/HTTP layouts, schedules, master enrollment and persistent state.
- `test_service_server.py`: reviewed writes, identity changes and a lost acknowledgment.
- `test_native_parity.py`: frozen original-Windows card packets and event rows.
- `test_events.py`: unknown detail preservation and supported event layouts.

The test suite checks busy/full-memory responses, CRC failures, fragmented TCP replies, lost write replies, acknowledgments and duplicate events. Run it with:

```sh
python -m unittest discover -s tests -v
```
