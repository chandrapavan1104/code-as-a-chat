# Finding tools on the phone

The four tabs are Chats, Work, Tools and Alerts. Tools replaces Library in
the same position, so existing notification destinations stay stable.

## Everyday use

- Open a shortcut at the top of Chats to go straight to its screen.
  The row disappears while typing and on short landscape screens.
- Choose **Tools → Edit** to pin or unpin an entry. Drag its handle to
  change position. The first four available pins appear in chat.
  Unpin all four to hide the row when there are no other pins.
- Search by destination or action. Try `fan`, `upload`, `quota`, `wake word`
  or `sign-ins`. The pin beside a result changes the shared list.
- The grid button on Work and Alerts opens the same directory in a sheet.
  The settings gear opens phone preferences. Manage skills controls which
  server skills are enabled. Overview still opens the earlier dashboard.

## Design and verification

The old Library grouped only part of the server catalog. Its Quick actions
dashboard and separate All skills picker hid favorites. The former Quick
access menu was limited to Terminal and Trading. These entry points now use
a shared catalog and the same saved order. New installations start with
Home, Terminal, Trading and Files. Existing pins take priority. Only destination
IDs are stored. Missing server entries remain saved through connection loss.

The icon shortcuts only open screens. Terminal pairing, trading approval,
home confirmations and upload review remain in their existing screens.

237 Flutter tests passed, including narrow and enlarged text layouts,
search, shortcut persistence, offline fallback, keyboard visibility and
draft restoration. Check one-handed reach and text wrapping on the phone
during phone acceptance.

The previews use Flutter widgets with sample content and Roboto test fonts.
They omit Android system bars. The installed theme uses Inter.

[Chat shortcuts](previews/chat-shortcuts.png) · [Tools](previews/tools-light.png) · [Dark Tools](previews/tools-dark.png)

## Release

Build 1798058174 replaced 1797271371 through the existing Android updater.
The signing certificate matched. Both authenticated version endpoints returned
the new build. The full 168,072,878-byte download matched the local APK.
The previous APK and manifest are backed up in `~/.codeasachat/backups/apk-1797271371`.
