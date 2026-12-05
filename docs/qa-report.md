# Interface QA, 2026-12-05

Plan: [qa-plan.md](qa-plan.md). The browser run used the local demo workspace on `http://127.0.0.1:57272`. The native run used the bundled Cocoa/WebKit application. All exercised card records were synthetic.

| Case | Result | Observed behavior |
| --- | --- | --- |
| Startup | Pass | One sample card, three controllers and three doors; Demo workspace indicator present. |
| Read controllers | Pass | iCON50/739, iCON110/735 and iCON130/735 identities and their reader counts were returned. |
| Create and program | Pass | Created card 5678 with PIN 0012 and a door assignment; reviewed the plan, wrote it, and read back its permissions. |
| Grant and revoke | Pass | Presentation generated Access granted; deactivation and verified sync removed access; the next presentation generated Access denied. Both events appeared in the timeline. |
| Controller settings | Pass | Enabled iCON50 master-card mode, saved it and reopened settings with the checkbox still enabled. |
| Schedules | Pass | Saved and read back Monday 08:00–18:00 and holiday 25/12 on iCON110. |
| Relay and communication | Pass | Open output reported completion. Start and Stop communication changed the active state. Native Connect selected iCON110 alone. |
| Backup and export | Pass | A dated SQLite backup and a JSON export were created. Native export verification is recorded below. |
| Layout | Pass | Desktop and 800×600 browser layouts kept the primary controls and dialogs usable. The native controller view also received a visual review. |

The supported browser console interface returned zero warnings or errors. API results were observed through the interface and controller readback. A separate complete browser network log was not collected.

## Fixes from the review

- Replaced the controller's raw card JSON with a table showing card number, label and readers.
- Preserved card counts when communication refreshes status, and displayed firmware versions.
- Kept a physical card's number fixed while editing its label, PIN and permissions; replacement cards use their own record.
- Added per-controller communication for networks that expose one controller at a time.
- Gave each demo controller the sample card on first creation.
- Set an explicit macOS deployment target so the launcher runs on the host rather than inheriting the compiler's newer target.
- Replaced the native WebKit download route after its sandbox-extension call stalled. Export now writes a private, uniquely named JSON file through the local service and displays its location.

## Native application verification

The installed app launched its bundled server. Read cards returned the sample record and reader permissions. A presentation produced Access granted. The controller's card count remained visible during communication, and Stop communication returned the button to Start communication.

The final native export displayed its saved path. The file contained the expected demo card, parsed as workspace format version 2, and had mode 0600. Opening and cancelling the native file chooser returned to the interface normally. Quitting the Demo app also stopped its bundled server. The standard app also loaded an imported workspace successfully.
