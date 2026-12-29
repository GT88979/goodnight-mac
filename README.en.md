# Goodnight, Mac 🌙

**Let your Mac sleep. Codex takes the night shift on your Windows PC.**

[中文](README.md) · [Setup guide in Chinese](docs/setup.md) · [Recovery notes](docs/recovery.md)

> “Run the test suite and group the failures by cause. I’m off to bed.”

Send that job from your Mac to Codex on your Windows PC with `winjob`. Once you see `submitted`, close the lid. In the morning, use the job ID to check the results.

For interactive work, open the Windows project over SSH in Codex on your Mac. Files and commands stay on the PC, and model requests go to your configured provider. Keep the PC awake and online while the job runs.

**Experimental preview.** The generalized installer has been tested in preview mode. A clean installation and a physical reboot before desktop sign-in are still pending. This independent community project is unaffiliated with OpenAI.

## Quick start

1. On Windows, sign in to Codex. Prepare OpenSSH, Git for Windows, a local Python 3.10+ interpreter and a working network. Use an account you control with permission to register startup tasks.
2. Copy `windows/settings.example.json` to `windows/settings.json`. Set the interpreter path, optional Codex executable and allowed project directories. The installer uses Windows PowerShell 5.1. Preview with `.\windows\Install.ps1`. Review the plan before using `.\windows\Install.ps1 -Apply` from an elevated window under the intended account.
3. Follow [the key setup](docs/setup.md#ssh-keys). Give the SSH command launcher its own key. Both keys grant command execution on the host. Verify host fingerprints before connecting.
4. On your Mac, adapt [the SSH example](examples/ssh_config.example). Use `codex-workstation` in the Codex desktop SSH settings. Use `winjob-host` for background jobs.

```sh
./client/winjob run --project demo 'Write Hello to hello.txt and verify the result.'
./client/winjob list
```

Once the job reports `submitted`, disconnect. Use `status`, `log`, `result` or `stop` followed by the job ID. A job can attempt to reconnect to its exact Codex session after a reboot. Programs need their own checkpoints to recover in-memory computation. Automatic recovery for interactive chats is opt-in and depends on the installed app-server protocol.

Run `python3 -B -m unittest discover -s tests -v` to exercise the offline tests. License selection is pending.
