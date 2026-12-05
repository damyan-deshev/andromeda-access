# Andromeda Access

A current Mac app for an aging access-control installation. Manage cards, PINs, door permissions and controller events without keeping a Windows 7 laptop alive for the job.

Andromeda Access is an independent interoperability project for Polimex iCON controllers. It includes a local web interface, a Python CLI, and a persistent controller emulator. Installation names, IP addresses, bus IDs and door layouts live in your workspace.

## Try it with three simulated controllers

### Mac application

1. Download **Andromeda-Access-Demo-macOS-arm64-0.1.0.zip** from [Releases](https://github.com/damyan-deshev/andromeda-access/releases).
2. Unzip it and move **Andromeda Access Demo.app** to Applications.
3. Open it. The demo contains three controllers, three doors and card **123**, PIN **1234**.
4. Open **Controllers → Present card**, enter `123`, and watch the granted event in **Events**.

The downloadable apps target Apple silicon and macOS 12 or later. They are signed ad hoc. On a first launch, macOS may require **System Settings → Privacy & Security → Open Anyway** after you attempt to open the app. Apple's [installation instructions](https://support.apple.com/en-us/102445) explain that flow. You can also run the source version below.

### From source

Python 3.11 or newer:

```sh
git clone https://github.com/damyan-deshev/andromeda-access.git
cd andromeda-access
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
andromeda-access --data-dir runtime/try-it serve --demo --open
```

The browser opens the same interface used by the Mac app. The demo uses persistent simulated iCON50, iCON110 and iCON130 profiles with firmware 739/735 and one, two and four readers. It stores its data under the selected directory's `demo` subfolder.

Follow the [demo walkthrough](docs/demo.md) to create a card, program it, present it, revoke its access and inspect the resulting events.

## Use with your installation

Download **Andromeda Access.app** from the same release, or run:

```sh
andromeda-access serve --open
```

1. Join the controller's network. For a controller running its own Wi-Fi access point, join that Wi-Fi in macOS.
2. Select **Discover** and add the controller, or create its connection profile under **Controllers**.
3. Select **Connect** on the controller. This identifies it and starts event polling for that controller. **Read cards** reads its card database.
4. Open **Doors** and map door names to the controller's reader lanes.
5. Create or edit a card, assign doors, then select **Sync**. Review the change and choose **Write to controller**. The app reads the record back to verify it.

**Connect** selects one controller. **Start communication** polls all configured controllers. This supports installations where separate Wi-Fi networks expose different controllers at the same IP address.

| Feature | Behavior |
| --- | --- |
| Cards | Labels, PINs, activation, reader permissions and time schedules |
| Programming | Review a change, write once, verify through readback |
| Events | Persist and deduplicate received events before acknowledgment |
| Controller settings | Reader modes, master-card enrollment mode, clock and outputs |
| Calendars | Time schedules and holiday lists supported by the identified model |
| Migration | Import AndromedaTool JSON-lines exports and retain their metadata |
| Data | Local SQLite workspace, dated backups and private JSON exports |

The operational codecs target the iCON200/TiCON200 card-controller family. Emulator-backed comparisons cover iCON50/739, iCON110/735 and iCON130/735. Unknown event details retain their raw payload for later interpretation. See [verification](docs/testing.md) for the tested behavior and [interoperability](docs/interoperability.md) for protocol sources and release scope.

## Your workspace

On macOS, the standard app stores data in `~/Library/Application Support/Andromeda Access/`. Demo uses the `demo` subfolder. **File → Show Workspace Folder** opens it.

**Back up database** creates a dated SQLite backup. To restore one, quit the app and copy the backup into the workspace folder as `access.sqlite`. **Export workspace** writes a JSON file to Downloads and shows its path.

For source runs, use `--data-dir PATH` or `ANDROMEDA_ACCESS_DATA` to select a workspace. The local interface binds to loopback and uses a fresh per-launch API token. The terminal prints the launch URL.

## Standalone emulator

The emulator has TCP, WebSDK HTTP and UDP discovery interfaces. It persists cards, configuration, schedules, clocks, relay state, master enrollment and event queues. It can run independently from the operator interface:

```sh
andromeda-emulator \
  --profiles examples/emulator-profiles.json \
  --state runtime/emulator/controllers.json \
  --log runtime/emulator/wire.jsonl \
  --tcp-port 15101 --http-port 15102 --discovery-port 30303 \
  --launch-info runtime/emulator/launch.json
```

In another terminal, with the virtual environment active:

```sh
andromeda-access --data-dir runtime/operator save-controller @examples/local-controller.json
andromeda-access --data-dir runtime/operator serve --open
```

Connect to the sample profile, add a door and program a card. Then simulate its presentation:

```sh
python examples/present_card.py runtime/emulator/launch.json 123 --address 1
```

See the [emulator guide](docs/emulator.md) for profile fields, the control API, fault injection and repeatable testing. All emulator listeners bind to `127.0.0.1`.

## CLI

```sh
andromeda-access discover
andromeda-access state
andromeda-access probe CONTROLLER_ID
andromeda-access snapshot CONTROLLER_ID
andromeda-access poll CONTROLLER_ID
andromeda-access backup /path/to/backup.sqlite
andromeda-access export /path/to/workspace.json
```

`save-controller`, `save-door` and `save-card` accept JSON or `@file.json`. `plan CONTROLLER_ID CARD_ID` prepares a change; `apply OPERATION_ID --execute` writes it. Each command provides `--help`.

`import-tool /path/to/export.jsonl` imports JSON lines with `_table` plus the original Firebird column names. Supported tables are `PORTS`, `CONTROLLERS`, `DOORS`, `USERS`, `USERS_DOORS`, `EVENTS` and `EVENT_TYPES`. Imports are transactional and recognized by file fingerprint.

## Build and test

```sh
source .venv/bin/activate
python -m unittest discover -s tests -v
```

The [Mac build guide](docs/build-macos.md) gives the pinned Python runtime and commands used for the arm64 release. `python native/build_macos.py` produces both `.app` bundles under `dist/`, including the runtime, dependency notices and Cocoa/WebKit launcher. The builder checks the runtime against its reviewed license inventory.

The original Windows application's three card-write packets and twelve persisted events are synthetic comparison fixtures in the test suite.

For changes to protocol behavior, include a synthetic fixture and explain the wire format or public documentation supporting it. See [contributing](CONTRIBUTING.md).

## License and credits

The implementation is [MIT licensed](LICENSE). [Third-party notices](THIRD_PARTY_NOTICES.md) cover bundled dependencies. The [Polimex WebSDK reference](https://websdk.polimex.online/docs/) documents much of the controller protocol. Polimex, iCON and AndromedaTool names identify compatibility targets; this project is independently maintained.
