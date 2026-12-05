# Protocol and application verification

## External comparison

A separate copy of the original 32-bit AndromedaTool executable ran on Windows 7 against the loopback emulator through an SSH reverse forward. Its own synthetic Firebird database contained one user, three controllers and three doors. Normal Windows UI actions started communication and sent the card; no original process code was patched.

The three simulated profiles cover firmware 735/739, one/two/four readers, and three card-record layouts. The original executable and its test copy had the same SHA-256:

`4ddbe9a30631690c20e3399b3d99d39f42be325c4a56e81127cac143e36dc67f`

The native run produced three D1 card writes. Before programming, known card 123 and unknown card 456 were denied on each controller. After programming, card 123 was granted and 456 remained denied. The native database persisted twelve events: three grants and nine denials, with the expected user and door associations.

`tests/fixtures/native-e2e.json` freezes these requests, reply event payloads and native database rows. `test_native_parity.py` runs the Mac service against fresh emulator state and checks:

- Byte-for-byte equality of the three D1 writes.
- The twelve native event tuples, including timestamp, type, card, reader and known-user association.
- Event acknowledgment and absence of duplicate rows after a second poll.
- Revocation and verified removal from all three simulated card databases.

## Discovery evidence

`tests/fixtures/icon50-739.json` contains an anonymized identification reply from a passive capture: iCON50, hardware code 12, firmware 739, one reader, three outputs, 1,526 card slots and 3,056 event slots. The capture also showed a bare `Discovery:` announcement. Discovery sends the original application's `Discovery: Who is out there?..` query and can identify the announcing host or a local subnet's first host through an F0 address-255 query. A reply supplies the actual controller bus address.

## Independent checks

The emulator has its own framing and CRC implementation. Native request vectors and the original application provide checks outside the service's encoder/decoder pair. The wire implementation was checked using authorized observations, native callbacks and direct native CRC comparisons in a private research workspace.

The product suite covers TCP fragmentation/CRC rejection, TCP and HTTP card layouts, model-specific settings, clocks, relay and schedule round trips, time-schedule access decisions, reader 3/4 event codes, master enrollment transitions, event persistence/acknowledgment, workspace backup, discovery identity, transactional import, selected-controller polling and write/readback behavior. Lost write acknowledgments remain journaled for explicit follow-up.

## Verification boundaries

The end-to-end oracle is the original Windows application talking to the emulator. Controller identification also has passive packet evidence. Firmware CPU execution and physical outputs were not tested.

## Reproduce

```sh
source .venv/bin/activate
python -m unittest discover -s tests -v
```

All fixtures in this repository use synthetic identities. Original executables, databases, packet captures and resident records stay in the local research workspace.
