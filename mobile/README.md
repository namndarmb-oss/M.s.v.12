# Native mobile implementation plan

## Android (Kotlin)
Use Android Storage Access Framework (`ACTION_OPEN_DOCUMENT` /
`ACTION_OPEN_DOCUMENT_TREE`) so the device owner explicitly selects files.
Use a foreground service only while an owner-visible backup session is active.
Show a persistent notification and provide a Stop action. Store the device
token using Android Keystore-backed encrypted storage. Do not request broad
storage access unless a narrowly justified platform requirement exists.

## iOS (Swift)
Use `UIDocumentPickerViewController` and `PHPickerViewController` for
owner-selected documents and photos. Use Keychain for credentials. iOS does
not allow ordinary apps to read other apps' private data, SMS databases, or
call history. Background execution is limited; do not promise always-on
remote command execution.

## Required behavior
- Explain exactly what is transferred before pairing.
- Obtain explicit consent on the device.
- Require local approval for each backup job.
- Show a visible active-session indicator and Stop control.
- Allow the owner to revoke pairing and delete the local token.
- Upload only user-selected items over HTTPS.
