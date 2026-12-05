# Interoperability and provenance

Andromeda Access implements a local operator interface and the wire operations needed to manage compatible access controllers. Its UI, SQLite workspace, transports, emulator and Python field transformations are independently authored.

## Protocol sources

The primary public reference is the [Polimex WebSDK](https://websdk.polimex.online/docs/), last revised July 2017. It describes command identifiers, JSON transport, card permissions, schedules, holidays, reader settings, clocks and event codes.

The project also used authorized observation and testing of an existing AndromedaTool installation, native helper comparisons and a passive identification capture. Source analysis informed compatibility details. This is a new implementation, with synthetic fixtures supporting its observed behavior.

| Area | Publicly described material | Additional compatibility observations |
| --- | --- | --- |
| Commands and payloads | WebSDK command IDs and fields | Firmware/model differences in card records and reader flags |
| Transport | HTTP JSON command/reply format | Direct TCP framing, CRC and acknowledgment behavior |
| Events | Public event code list and example data | Raw poll layouts, firmware translation and door/reader normalization |
| Identification | Hardware, serial and firmware fields | A firmware739 iCON50 identification reply and a short discovery announcement |
| Data migration | Source column names needed by the importer | Relationships between controller, door and card records in an authorized local export |

The public SDK was available during the work. Public documentation supplies the implemented facts wherever it covers them. The table records the additional observations; it does not assert that every historical analysis step was indispensable.

## Release scope

The public package contains executable interoperability code, a compact event-number mapping and synthetic tests. It supports card-controller profiles mapped to iCON200/TiCON200 models 13–18, 26–28 and 31. Emulator comparisons currently exercise iCON50/739, iCON110/735 and iCON130/735.

Unrecognized event detail is retained as a raw record. Unsupported specialized controller layouts are rejected before card-event decoding. The local data model uses zero for an unknown door rather than an internal value from the older application's callback implementation.

Original program binaries, firmware, database/schema exports, decompiler output, native-register traces, full analysis catalogs and resident records stay outside this release. The implementation uses column names and numeric protocol relationships needed to communicate with controllers and import users' own data. Display labels are written for this project.

## Rights and references

EU software law distinguishes a program's protected expression from its functionality and interface principles. [Directive2009/24/EC, Articles1,5,6 and8](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32009L0024) sets conditions for observation, interoperability decompilation and use of the resulting information. [SAS Institute, C-406/10](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:62010CJ0406) addresses functionality and file formats while preserving protection for copied expression. Those conditions informed the publication review and the narrower artifact selection.

The MIT license applies to this implementation. It grants rights in the project's code and does not license vendor software. Dependencies keep their own terms, listed in [third-party notices](../THIRD_PARTY_NOTICES.md). Product names describe compatibility with independently maintained software.
