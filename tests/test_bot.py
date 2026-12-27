import asyncio
import contextlib
import io
import pathlib
import sys
import tempfile
import types
import unittest

import discord

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import fivem_webhook_manager as manager
import resources


def url(number, host="discord.com", letter="a"):
    return f"https://{host}/api/webhooks/{10**17 + number}/{letter * 68}"


class FakeChannel:
    def __init__(self, name):
        self.name, self.id, self.hooks = name, 1, []

    async def webhooks(self):
        return self.hooks

    async def create_webhook(self, name):
        number = 900 + abs(hash((self.name, len(self.hooks)))) % 10**6
        hook = types.SimpleNamespace(id=10**17 + number, name=name, url=url(number, letter="n"))
        self.hooks.append(hook)
        return hook


class FakeCategory:
    def __init__(self):
        self.text_channels = []

    @property
    def channels(self):
        return self.text_channels


class FakeGuild:
    async def create_text_channel(self, name, category):
        channel = FakeChannel(name)
        category.text_channels.append(channel)
        return channel


class Quiet:
    async def say(self, text):
        pass


class ServerFolder(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.temp.name).resolve() / "resources"
        self.addCleanup(self.temp.cleanup)

    def put(self, name, content):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path


class ScanTests(ServerFolder):
    def test_webhooks_belong_to_their_resource(self):
        self.put("[qb]/[jobs]/qb-police/server/main.lua", f"local hook = '{url(1)}'")
        self.put("qb-logs/config.lua", f"Config.Webhook = \"{url(2, 'canary.discord.com')}\"")
        self.put("qb-shops/node_modules/x/index.js", url(3))
        self.put("qb-shops/config.lua", "Config.Webhook = 'https://discord.com/api/webhooks/your-webhook'")
        found, _ = resources.scan(self.base)
        self.assertEqual(set(found), {"qb-police", "qb-logs"})

    def test_names_discord_would_reject(self):
        self.assertEqual(resources.channel_name("Discord_Rich Presence"), "disc-rich-presence-logs")
        self.assertEqual(resources.channel_name("???"), "resource-logs")


class UpdateTests(ServerFolder):
    def test_only_the_url_changes(self):
        before = b"-- caf\xe9\r\nhook = '" + url(1).encode() + b"'\r\n"
        path = self.put("shop/config.lua", before)
        backups = pathlib.Path(self.temp.name) / "backups"
        self.assertEqual(resources.replace_webhooks(self.base, path, {url(1): url(5)}, backups), 1)
        self.assertEqual(path.read_bytes(), before.replace(url(1).encode(), url(5).encode()))
        self.assertEqual((backups / "shop" / "config.lua").read_bytes(), before)

    def test_a_shared_webhook_is_split_and_a_second_run_changes_nothing(self):
        shop = self.put("shop/config.lua", url(1))
        bank = self.put("bank/config.lua", url(1))
        category = FakeCategory()
        backups = pathlib.Path(self.temp.name) / "backups"

        def run():
            found, _ = resources.scan(self.base)
            mapping, _ = asyncio.run(manager.create_webhooks(FakeGuild(), category, found, Quiet()))
            return manager.update_files(self.base, found, mapping, backups)

        self.assertEqual(run()[:2], (2, 2))
        self.assertNotEqual(shop.read_bytes(), bank.read_bytes())
        self.assertEqual(run()[:2], (0, 0))
        self.assertEqual(len(category.channels), 2)


class CommandTests(unittest.TestCase):
    def test_commands_are_valid_and_only_for_admins(self):
        async def build():
            bot = manager.WebhookBot({"guild_id": 1, "category_id": 2, "path": ".", "token": "x"})
            manager.add_commands(bot)
            return [command.to_dict(bot.tree) for command in bot.tree.get_commands()]
        commands = asyncio.run(build())
        self.assertEqual({command["name"] for command in commands}, {"scan-webhooks", "webhook-status"})
        for command in commands:
            self.assertEqual(int(command["default_member_permissions"]), 8)

    def test_an_error_is_reported_to_the_user(self):
        sent = []

        async def send(message, ephemeral):
            sent.append(message)

        async def fail():
            bot = manager.WebhookBot({"guild_id": 1, "category_id": 2, "path": ".", "token": "x"})
            manager.add_commands(bot)
            response = types.SimpleNamespace(is_done=lambda: False, send_message=send)
            interaction = types.SimpleNamespace(response=response, followup=None)
            await bot.tree.on_error(interaction, discord.app_commands.AppCommandError("disk full"))

        with contextlib.redirect_stderr(io.StringIO()):
            asyncio.run(fail())
        self.assertEqual(sent, ["Something went wrong: disk full"])


if __name__ == "__main__":
    unittest.main()
