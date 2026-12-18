# Manual chat test

Run from the project root using the client environment.

```powershell
.\Client\Client-venv\Scripts\python.exe .\tests\manual_chat.py
```

Use the IP and port printed in the terminal for both windows. Enter a PIN, your local MySQL password and a different display name in each window.

1. Check that both clients appear in each other's contact list.
2. Request a chat, decline it, then request again and accept.
3. Send messages in both directions. Check the text and scrolling.
4. End the chat and start it again. Check that previous messages appear.
5. Close one window and check that the other reports the chat ending or disconnecting.
6. Close both windows and press Enter in the launcher terminal.

The launcher keeps separate test key files and MySQL databases for each run. These remain available for inspection. To check PIN retries after restarting, use the saved key file from the printed test folder with `LAN_CHAT_KEY_FILE` set to its path and the matching `LAN_CHAT_DB_NAME` set to the folder name followed by `_alice` or `_bob`.
