# Demo walkthrough

Open **Andromeda Access Demo.app**, or install from the repository and run:

```sh
source .venv/bin/activate
andromeda-access --data-dir runtime/demo-tour serve --demo --open
```

The demo contains three simulated controllers and their doors. On first creation, card `123` with PIN `1234` is programmed in each one. The workspace persists across restarts.

## Read and present the sample card

1. Open **Controllers**.
2. On iCON110, choose **Read cards**. The table shows card `0000000123` and reader lanes 1 and 2.
3. Close the table, choose **Present card**, keep number `123` and reader `1`, and submit.
4. Open **Events**. The new row records granted access.

## Program a new card

1. Under **Cards**, select **New card**.
2. Use label `Demo visitor`, number `5678` and PIN `0012`. Assign the iCON110 door and save.
3. Select **Sync** for that card and choose the iCON110 controller.
4. Review the selected reader permissions and choose **Write to controller**.
5. The result is verified through readback. **Read cards** now shows the new record.
6. Present `5678` on iCON110. An access-granted event appears.

## Revoke it

1. Edit Demo visitor, set its status to **Inactive**, and save.
2. Sync the card to iCON110 and write the reviewed change.
3. Present `5678` again. The event now records denied access.

Labels and permissions stay in the local workspace; the emulator keeps its own programmed card database. This lets you inspect the complete review, programming, readback and event flow.

## Explore the remaining controls

Under **Controllers**, use Settings for master-card enrollment mode and reader configuration, Schedules for time windows and holiday dates, and Open output for a timed relay activation. The available fields follow each simulated model's capabilities.

**Start communication** continuously receives events. **Stop communication** ends polling. **Back up database** creates a SQLite snapshot; **Export workspace** saves the workspace to Downloads.

The demo workspace can be found through **File → Show Workspace Folder** in the native app, or under the source command's chosen data directory.
