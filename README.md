# VLC Remote

One Discord bot controls multiple VLC 3 windows on a Windows host. Each voice channel maps to one loopback HTTP port. Continue sharing each window manually. No Discord user account tokens, message content access or voice connection required.

## Windows setup

1. Download the Windows artifact from a successful Actions run and extract it. Alternatively install Python 3.12 with the Windows launcher and run `build.cmd` from the source folder. Open `dist`.
2. Create a dedicated bot at https://discord.com/developers/applications and install it in the server with the bot and applications.commands scopes. Give it View Channel in all mapped voice channels and View Channel and Send Messages where commands are used. Allow viewers to use application commands. Startup sync replaces this application's guild commands.
3. In VLC open Tools → Preferences → All → Interface → Main interfaces → Lua. Set the Lua HTTP password, save and quit VLC. Leave global Web interface activation off when using the launcher. Save existing playlists as XSPF before restarting.
4. Copy config.example.json to config.json next to the executable. Set guild and channel IDs using Discord Developer Mode → Copy ID. Set password to the VLC web password. Set token to your bot token or use the DISCORD_TOKEN environment variable. Keep config.json private. Leave roles empty for anyone in a mapped voice channel or enter allowed role IDs as strings. Remove unused rows. Each playlist can be blank for manual loading or a saved playlist path like `D:/Shows/One.xspf`.
5. In PowerShell from that folder run `.\VLCRemote.exe --launch` once. Load local videos into each blank window. Check shuffle and loop-all are on. For a bot-only restart use `.\VLCRemote.exe` without --launch. Already open windows must have separate HTTP ports configured or be relaunched.
6. Before sharing, check `Get-NetTCPConnection -State Listen -LocalPort (8081..8085)` for the configured ports. Only 127.0.0.1 should be listening. Close VLC if it binds publicly. Never forward these ports. Verify each window with /nowplaying and /skip, then check Discord audio and video across episode changes.

## Commands

- /play episode — choose a filename or enter S01E03, s1e3, 1x3 or season 1 episode 3. Use restart to seek to zero. For duplicates pick a numbered suggestion. Only local file entries in VLC are indexed.
- /queue episode — up to 20 requests per window, in memory. /skip takes queued requests first. Otherwise VLC chooses the next item using its own shuffle setting.
- /previous goes back when the queue is empty. /pause toggles playback. /skipintro seeks forward 90 seconds. /nowplaying shows elapsed and total seconds.

Autocomplete caches for eight seconds and returns up to 25 matches. Commands recheck the live playlist. Errors and confirmations are private. Playback changes have a three-second stream cooldown and a five-second user cooldown per stream.

Queues watch for a changed playing ID once per second. A shuffled frame or audio may briefly play first. A manual track change can trigger the queue. A stopped player or repeating the same ID requires /skip. Restarting the bot clears queues. Avoid reloading playlists while requests are pending.

## Development

Use Python 3.12. Install with `python -m pip install -r requirements.txt`, run `python -m unittest`, then `python bot.py` with config.json in the source folder. The tests simulate VLC and Discord. Actual capture and audio routing require the host PC.
