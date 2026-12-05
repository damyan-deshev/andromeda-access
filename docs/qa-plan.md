# Browser QA

Target: the demo workspace served by the current build. Use synthetic data.
Vision mode: enabled. Exercise the same interface used by the macOS WebKit shell.

1. Startup: one sample card and three controller profiles render; demo workspace is identified.
2. Read all controllers: iCON50/739, iCON110/735 and iCON130/735 identities and card counts appear.
3. New card: create QA card5678, PIN0012, assign a door, prepare/sync, inspect card readback.
4. Present and revoke: present the card, check a granted event; deactivate/sync, present again, check denial.
5. Controller settings: toggle master-card mode on iCON50, save, reopen and check readback.
6. Schedules: edit/read back a Monday interval and a holiday date on iCON110.
7. Relay and communication: open an output, start/stop communication, inspect the event timeline.
8. Backup/export: create a workspace backup, export its data, verify completion in the interface.
9. Visual review: inspect desktop layout, dialog fields, event table and a narrow viewport.

Record results in qa-report.md, including URL origin, DOM observations, console errors,
network evidence available through the supported browser interface, screenshots and fixes.
