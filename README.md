<p align="center"><img src="docs/header.svg" width="100%" alt="Left: four resources with tangled cables that all end in one Discord channel. Right: the same four resources, each with a straight cable to its own channel."></p>

# FiveM Webhook Scanner

You bought a server pack. Its log webhooks point to a Discord you have never seen, or all to one channel where a sold fish sandwich scrolls past right next to a banned cheater.

This Discord bot sorts that out. It reads your FiveM resources, finds every Discord webhook in them, gives **each resource its own channel** and writes the new webhook URLs back into your files.

Made for QBCore servers. It only looks for webhook URLs, so other frameworks work just as well.

## What happens when you run it

1. It reads the scripts and config files in your `resources` folder and lists the webhooks it finds, per resource. `[qb]/[jobs]/qb-police` counts as `qb-police`.
2. For each resource it makes a channel such as `#qb-police-logs` in the category you chose, or uses the one that is there.
3. It creates a new webhook for each old one.
4. It saves a list of old and new URLs, copies the original files to a backup folder, and replaces the URLs.

Files are changed byte by byte: only the URL is different afterwards. Run it again later and it only touches what is new.

**Try it without risk first:** `/scan-webhooks preview:True` shows what it finds and changes nothing.

## Set it up

The bot runs on Windows and Linux. It has to be on the machine with your FiveM server, because it works on the files directly. You need [Python 3.9 or newer](https://www.python.org/downloads/).

**1. Get the code**

```bash
git clone https://github.com/Korivash/FiveM-Webhook-Scanner-Discord-Bot.git
cd FiveM-Webhook-Scanner-Discord-Bot
pip install -r requirements.txt
```

On Linux, `pip` may refuse to install into the system. Then use a folder of its own, and `.venv/bin/python` instead of `python` in step 5. Debian and Ubuntu need the package `python3-venv` for it:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**2. Make the bot**

- Open the [Discord Developer Portal](https://discord.com/developers/applications), create an application, and copy the token on the **Bot** page. No privileged intents are needed.
- On **OAuth2 > URL Generator**, tick `bot` and `applications.commands`, then the permissions **View Channels**, **Send Messages**, **Manage Channels** and **Manage Webhooks**. Open the link and add the bot to your server.

**3. Make a category** for the log channels, such as "Server logs". Make it private: everybody who can see it can read your logs.

**4. Copy `.env.example` to `.env`** and fill it in:

| Setting | What it is |
|---|---|
| `DISCORD_BOT_TOKEN` | The token from step 2 |
| `DISCORD_GUILD_ID` | Your Discord server. Right-click its icon > *Copy Server ID* |
| `QB_LOGS_CATEGORY_ID` | The category from step 3. Right-click it > *Copy Channel ID* |
| `FIVEM_RESOURCES_PATH` | Your resources folder, for example `C:/FXServer/server-data/resources` or `/home/fivem/server-data/resources` |

No *Copy ID* in the menu? Turn on **User Settings > Advanced > Developer Mode**.

**5. Start it**

```bash
python fivem_webhook_manager.py
```

## Commands

Only administrators can see and use them.

| Command | |
|---|---|
| `/scan-webhooks preview:True` | Show what would be changed |
| `/scan-webhooks` | Do it |
| `/webhook-status` | Check the category, the folder and the bot's permissions |

Restart your FiveM server afterwards, so the resources load the new URLs.

## Where things end up

| Folder | |
|---|---|
| `webhook_backups/<date>/` | The original files, in the same folders as on your server |
| `webhook_output/` | A JSON file per run with every old and new URL, and the files they are in |

**To undo a run,** copy the contents of its backup folder over your `resources` folder.

Both folders contain working webhook URLs. Anybody who has one can post in your channel, so do not share them. Git ignores both.

## When it does not work

| Problem | What to do |
|---|---|
| The commands do not show up | Check `DISCORD_GUILD_ID`, and that you invited the bot with `applications.commands`. Then restart Discord |
| `not a category on this server, or I cannot see it` | You copied the ID of a channel instead of the category, or the category is private and the bot was not added to it |
| It finds nothing | A placeholder like `your-webhook-here` is not a webhook, so it is left alone. Encrypted (escrowed) scripts cannot be read either |
| `Skipped ... 50 channels` | A Discord category holds 50 channels. Delete log channels you never read, then run the scan again |
| `Skipped ... 15 webhooks` | A Discord channel holds 15 webhooks. Change that resource by hand |

## Changing the code

`resources.py` reads and changes files and knows nothing about Discord. `fivem_webhook_manager.py` is the bot. The tests use a pretend server folder and a pretend Discord:

```bash
python -m unittest discover -s tests
```

Pull requests are welcome.

## License

[MIT](LICENSE)
