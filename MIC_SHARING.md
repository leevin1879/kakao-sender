# Microphone sharing (desktop integration)

The logged-in desktop app handles `MIC_ON` and `MIC_OFF` commands returned by
its existing heartbeat endpoint. Every new sharing session requires the local
user to select **허용** (Allow). **거부** (Deny), closing the dialog, or a 60-second
timeout declines the request. Remote input is ignored while consent is pending.

After approval, a **마이크 공유 중** window remains visible with a **중지** (Stop)
button. Stopping, logging out, exiting, or an upload/capture error ends the
session. `MIC_OFF` also cancels an unanswered dialog. Permission is not saved.
The pre-login agent does not accept microphone requests.

## Server contract

Use a new `issuedAt` for each command, matching the existing command mechanism:

```json
{"success": true, "allowed": true, "command": {"type": "MIC_ON", "issuedAt": "unique-request-time", "sessionId": "server-session-id"}}
```

To stop, send `MIC_OFF` with a new `issuedAt`. Command acknowledgements confirm
receipt, **not user consent**. Do not show "listening" solely from `MIC_ON` ACK.

Approved sessions POST JSON to `KAKAO_SENDER_MIC_URL` (default:
`https://members.1879.co.kr/api/kakao-sender/mic`) with a Bearer token. Payload:
`audio` (base64 WAV), `sessionId`, `deviceId`, member metadata, and `appVersion`.
Each clip is 4 seconds, mono PCM16 at 16 kHz, from the default microphone.
This does not capture speaker/system audio. A stop discards an unfinished clip;
an HTTP request already in flight cannot be recalled.

The running admin source is `C:\python\members-1879`, served at
`http://localhost:13005/admin/kakao-sender`. Its **마이크 듣기** button creates a
temporary session; the desktop receives that session ID in the heartbeat.
The API verifies the desktop token/member, device and session. It stores only
the latest three clips in process memory and deletes them on session end.
The desktop reports consent, denial and stop status. Before each clip it checks
that the viewer lease is still active. Closing the player ends the session;
an absent viewer expires it after 20 seconds. Server restarts end all sessions.
This local implementation is not deployed to the production website.

## Local verification

```powershell
.\.venv313\Scripts\python.exe -m unittest discover -s tests -v
.\.venv313\Scripts\python.exe kakao_sender.py
```

For the localhost admin, close the existing desktop app and run `./start-local.ps1`.
It routes login, OTP and authenticated APIs to port 13005 using
`KAKAO_SENDER_SERVER_URL`. Sign in to this local environment (including OTP if
requested). Token and saved credential files are isolated by server origin;
the production login remains unchanged. Mixing a production login token with
local heartbeat/microphone APIs fails signature validation and cannot deliver
a microphone request. The admin player now distinguishes queued requests,
delivered requests and confirmed consent dialogs.

Tests mock recording and networking; they do not record or upload real audio.
`sounddevice` is included in requirements. PyInstaller's installed sounddevice
hook collects the PortAudio DLL for future executable builds; this change has
not rebuilt or published an executable.
