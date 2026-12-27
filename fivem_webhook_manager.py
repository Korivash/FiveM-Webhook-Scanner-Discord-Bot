import asyncio
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

import resources

HERE = Path(__file__).resolve().parent
BACKUPS = HERE / "webhook_backups"
OUTPUT = HERE / "webhook_output"
CHANNELS_PER_CATEGORY = 50
WEBHOOKS_PER_CHANNEL = 15


def load_config():
    load_dotenv(HERE / ".env")
    config = {
        "token": os.getenv("DISCORD_BOT_TOKEN", "").strip(),
        "guild_id": os.getenv("DISCORD_GUILD_ID", "").strip(),
        "category_id": os.getenv("QB_LOGS_CATEGORY_ID", "").strip(),
        "path": os.getenv("FIVEM_RESOURCES_PATH", "").strip(),
    }
    problems = []
    if not config["token"]:
        problems.append("DISCORD_BOT_TOKEN is empty")
    for key, name in (("guild_id", "DISCORD_GUILD_ID"), ("category_id", "QB_LOGS_CATEGORY_ID")):
        if not config[key].isdigit():
            problems.append(f"{name} must be a number (right-click > Copy ID in Discord)")
        else:
            config[key] = int(config[key])
    if not config["path"] or not Path(config["path"]).is_dir():
        problems.append(f"FIVEM_RESOURCES_PATH is not a folder: {config['path'] or '(empty)'}")
    return config, problems


class Progress:
    def __init__(self, interaction):
        self.interaction = interaction

    async def say(self, text):
        print(text)
        text = text[:2000]
        try:
            await self.interaction.followup.send(text)
        except discord.HTTPException:
            # An interaction expires after 15 minutes, and a big server can take longer than that.
            try:
                await self.interaction.channel.send(text)
            except discord.HTTPException:
                pass


async def create_webhooks(guild, category, found, progress):
    """Returns {resource: {old url: new url}} and a list of the channels that were used."""
    mapping, channels = {}, []
    for number, (resource, urls) in enumerate(sorted(found.items()), 1):
        step = f"[{number}/{len(found)}]"
        name = resources.channel_name(resource)
        try:
            channel = discord.utils.get(category.text_channels, name=name)
            if channel is None:
                if len(category.channels) >= CHANNELS_PER_CATEGORY:
                    await progress.say(f"{step} Skipped `{resource}`: the category already has {CHANNELS_PER_CATEGORY} channels, which is Discord's limit.")
                    continue
                channel = await guild.create_text_channel(name=name, category=category)

            existing = {hook.id for hook in await channel.webhooks()}
            wanted = [url for url in sorted(urls) if resources.webhook_id(url) not in existing]
            if len(existing) + len(wanted) > WEBHOOKS_PER_CHANNEL:
                await progress.say(f"{step} Skipped `{resource}`: it needs more than {WEBHOOKS_PER_CHANNEL} webhooks, which is Discord's limit for one channel.")
                continue

            mapping[resource] = {}
            for index, url in enumerate(wanted, 1):
                hook_name = name.removesuffix("-logs") if len(wanted) == 1 else f"{name.removesuffix('-logs')[:70]}-{index}"
                mapping[resource][url] = (await channel.create_webhook(name=hook_name[:80])).url
            channels.append({"name": name, "id": channel.id, "resource": resource})
            await progress.say(f"{step} #{name}: {len(wanted)} new, {len(urls) - len(wanted)} already done")
        except discord.HTTPException as error:
            await progress.say(f"{step} Problem with `{resource}`: {error}")
    return mapping, channels


def update_files(base, found, mapping, backup_folder):
    files, replacements, failed = 0, 0, []
    for resource, new_urls in mapping.items():
        for path in sorted({path for url in new_urls for path in found[resource][url]}):
            try:
                count = resources.replace_webhooks(base, path, new_urls, backup_folder)
            except OSError as error:
                failed.append(f"{path}: {error}")
                continue
            files += bool(count)
            replacements += count
    return files, replacements, failed


def save_report(found, mapping, channels):
    OUTPUT.mkdir(exist_ok=True)
    now = datetime.now()
    report = {
        "timestamp": now.isoformat(timespec="seconds"),
        "channels": channels,
        "resources": {
            resource: [
                {"old": old, "new": new, "files": [str(path) for path in found[resource][old]]}
                for old, new in urls.items()
            ]
            for resource, urls in mapping.items()
        },
    }
    path = OUTPUT / f"webhook_mappings_{now:%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return path


def describe(found):
    lines = [f"`{resource}`: {len(urls)} webhook(s) in {len({p for files in urls.values() for p in files})} file(s)"
             for resource, urls in sorted(found.items())]
    text = "\n".join(lines[:30])
    return text + (f"\n... and {len(lines) - 30} more" if len(lines) > 30 else "")


class WebhookBot(discord.Client):
    def __init__(self, config):
        super().__init__(intents=discord.Intents.default())
        self.config = config
        self.lock = asyncio.Lock()
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        guild = discord.Object(id=self.config["guild_id"])
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

    async def on_ready(self):
        print(f"Logged in as {self.user}. Use /scan-webhooks in Discord.")

    async def run_scan(self, interaction, preview):
        progress = Progress(interaction)
        base = self.config["path"]
        category = interaction.guild.get_channel(self.config["category_id"])
        if not isinstance(category, discord.CategoryChannel):
            await progress.say("QB_LOGS_CATEGORY_ID is not a category on this server, or I cannot see it.")
            return

        found, files_read = await asyncio.to_thread(resources.scan, base)
        if not found:
            await progress.say(f"Read {files_read} files and found no Discord webhooks.")
            return
        await progress.say(f"Read {files_read} files. Webhooks found in {len(found)} resource(s):\n{describe(found)}")
        if preview:
            await progress.say("This was only a preview. Nothing was changed.")
            return

        mapping, channels = await create_webhooks(interaction.guild, category, found, progress)
        backup_folder = BACKUPS / datetime.now().strftime("%Y%m%d_%H%M%S")
        # Written before the files change, so that no new URL is lost if something goes wrong.
        report = await asyncio.to_thread(save_report, found, mapping, channels)
        files, replacements, failed = await asyncio.to_thread(update_files, base, found, mapping, backup_folder)

        lines = [f"**Done.** Replaced {replacements} webhook(s) in {files} file(s)."]
        if files:
            lines.append(f"Originals: `webhook_backups/{backup_folder.name}`. Old and new URLs: `webhook_output/{report.name}`.")
            lines.append("Restart your FiveM server so the resources load the new URLs.")
        if failed:
            lines.append("Could not update:\n" + "\n".join(failed[:10]))
        await progress.say("\n".join(lines))


def add_commands(bot):
    @bot.tree.command(name="scan-webhooks", description="Give every resource its own log channel and update its webhooks")
    @app_commands.describe(preview="Only show what would be changed")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def scan_webhooks(interaction: discord.Interaction, preview: bool = False):
        if bot.lock.locked():
            await interaction.response.send_message("A scan is already running.", ephemeral=True)
            return
        await interaction.response.defer()
        async with bot.lock:
            await bot.run_scan(interaction, preview)

    @bot.tree.command(name="webhook-status", description="Check the settings of this bot")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def webhook_status(interaction: discord.Interaction):
        category = interaction.guild.get_channel(bot.config["category_id"])
        needed = {"Manage Channels": "manage_channels", "Manage Webhooks": "manage_webhooks"}
        permissions = interaction.guild.me.guild_permissions
        lines = [
            f"Category: {category.name + f' ({len(category.channels)} channels)' if category else 'not found'}",
            f"Resources folder: {bot.config['path']}",
        ]
        lines += [f"{label}: {'yes' if getattr(permissions, name) else 'MISSING'}" for label, name in needed.items()]
        await interaction.response.send_message("```\n" + "\n".join(lines) + "\n```", ephemeral=True)

    @bot.tree.error
    async def on_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            message = "Only administrators can use this."
        else:
            traceback.print_exception(type(error), error, error.__traceback__)
            message = f"Something went wrong: {error}"[:2000]
        send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
        await send(message, ephemeral=True)


def main():
    config, problems = load_config()
    if problems:
        print("Check your .env file:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    bot = WebhookBot(config)
    add_commands(bot)
    try:
        bot.run(config["token"])
    except discord.LoginFailure:
        print("Discord did not accept the token. Check DISCORD_BOT_TOKEN.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
