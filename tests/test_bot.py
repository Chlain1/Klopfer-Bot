import asyncio
import logging
import os
import tempfile
import unittest
import runpy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import discord
from discord.ext import commands

import bot as bot_module
from tests.helpers import DummyChannel, DummyContext, DummyGuild, DummyMember, DummyMessage, DummyRole, DummyUser, open_database


def at(hour, minute, month=1, **kwargs):
    """Sets the current time, given in UTC."""
    now = datetime(2026, month, 1, hour, minute, tzinfo=timezone.utc, **kwargs)
    return patch("bot.discord.utils.utcnow", return_value=now)


class TestBot(unittest.IsolatedAsyncioTestCase):
    async def test_logging_formatter(self):
        formatter = bot_module.LoggingFormatter()
        record = logging.LogRecord("x", logging.INFO, "", 1, "msg", (), None)
        output = formatter.format(record)
        self.assertIn("msg", output)

    async def make_bot(self):
        """Creates a bot with an empty in-memory database."""
        bot = bot_module.DiscordBot()
        bot.logger = MagicMock()
        await self.use_database(bot)
        return bot

    async def use_database(self, bot):
        bot.database = await open_database()
        self.addAsyncCleanup(bot.database.close)

    async def test_init_db_success(self):
        bot = bot_module.DiscordBot()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "test.db")
            with patch("bot.DATABASE_PATH", path):
                await bot.init_db()
            await bot.close()
            self.assertTrue(os.path.exists(path))

    async def test_init_db_failure_uses_temporary_database(self):
        bot = bot_module.DiscordBot()
        bot.logger = MagicMock()
        with patch("bot.DATABASE_PATH", "/does/not/exist/test.db"):
            await bot.init_db()
        bot.logger.error.assert_called_once()
        self.assertEqual(await bot.database.get_settings(1), {})
        await bot.close()

    async def test_load_cogs(self):
        bot = bot_module.DiscordBot()
        bot.logger = MagicMock()
        with patch("bot.os.listdir", return_value=["a.py", "b.py", "c.txt"]):
            bot.load_extension = AsyncMock(side_effect=[None, Exception("x")])
            await bot.load_cogs()

    async def test_status_task(self):
        bot = bot_module.DiscordBot()
        bot.change_presence = AsyncMock()
        await bot.status_task.coro(bot)
        bot.change_presence.assert_awaited()

    async def test_before_status_task(self):
        bot = bot_module.DiscordBot()
        bot.wait_until_ready = AsyncMock()
        await bot.before_status_task()
        bot.wait_until_ready.assert_awaited()

    async def test_setup_hook(self):
        bot = bot_module.DiscordBot()
        bot._connection.user = SimpleNamespace(name="bot")
        bot.logger = MagicMock()
        calls = MagicMock()
        bot.init_db = AsyncMock(side_effect=calls.init_db)
        bot.load_cogs = AsyncMock(side_effect=calls.load_cogs)
        bot.status_task.start = MagicMock()
        bot.check_time.start = MagicMock()
        bot.did_you_klopf = AsyncMock()
        await bot.setup_hook()
        bot.status_task.start.assert_called_once()
        # The cogs need the database
        self.assertEqual(calls.mock_calls, [call.init_db(), call.load_cogs()])

    async def test_on_message_ignores_bot(self):
        bot = bot_module.DiscordBot()
        bot._connection.user = DummyUser(user_id=999)
        msg = DummyMessage(author=bot.user, content="hi")
        bot.process_commands = AsyncMock()
        await bot.on_message(msg)
        bot.process_commands.assert_not_called()

    async def test_on_message_processes(self):
        bot = bot_module.DiscordBot()
        bot._connection.user = DummyUser(user_id=999)
        msg = DummyMessage(author=DummyUser(), content="hi")
        bot.process_commands = AsyncMock()
        await bot.on_message(msg)
        bot.process_commands.assert_awaited()

    async def test_on_command_completion(self):
        bot = bot_module.DiscordBot()
        guild = DummyGuild(guild_id=1, name="g")
        author = DummyMember(user_id=2, name="m")
        context = DummyContext(guild=guild, author=author, command_name="ping")
        bot.logger = MagicMock()
        await bot.on_command_completion(context)
        context.guild = None
        await bot.on_command_completion(context)

    async def test_on_command_error_branches(self):
        bot = bot_module.DiscordBot()
        ctx = DummyContext()

        cooldown = commands.Cooldown(1, 1)
        await bot.on_command_error(ctx, commands.CommandOnCooldown(cooldown, 1.0, commands.BucketType.default))
        ctx.guild = DummyGuild(guild_id=1, name="g")
        await bot.on_command_error(ctx, commands.NotOwner())
        ctx.guild = None
        await bot.on_command_error(ctx, commands.NotOwner())
        await bot.on_command_error(ctx, commands.MissingPermissions(["x"]))
        await bot.on_command_error(ctx, commands.BotMissingPermissions(["y"]))
        missing_param = SimpleNamespace(name="arg", displayed_name="arg")
        await bot.on_command_error(ctx, commands.MissingRequiredArgument(missing_param))

        with self.assertRaises(Exception):
            await bot.on_command_error(ctx, Exception("boom"))

    async def test_send_periodic_message(self):
        bot = await self.make_bot()
        channels = {11: DummyChannel(11), 21: DummyChannel(21)}
        bot.get_channel = channels.get
        await bot.send_periodic_message.coro(bot)
        channels[11].send.assert_not_awaited()

        await bot.database.set_setting(1, "klopf_channel", "11")
        await bot.database.set_setting(2, "klopf_channel", "21")
        await bot.database.set_setting(2, "klopf_message", "Klopf!")
        await bot.database.set_setting(3, "klopf_channel", "31")  # Deleted channel
        channels[11].send.side_effect = discord.HTTPException(MagicMock(), "no")
        with at(12, 13):
            await bot.send_periodic_message.coro(bot)
        channels[11].send.assert_not_awaited()
        with at(12, 13, second=59, microsecond=999000):  # Woken up early for 13:14
            await bot.send_periodic_message.coro(bot)
        channels[11].send.assert_awaited_once()
        embed = channels[21].send.call_args.kwargs["embed"]
        self.assertEqual(embed.description, "Klopf!")

        await bot.database.set_setting(2, "timezone", "UTC")
        channels[21].send.reset_mock()
        for now, count in ((at(12, 14), 0), (at(12, 13), 1)):
            with now:
                await bot.send_periodic_message.coro(bot)
            self.assertEqual(channels[21].send.await_count, count)
        with at(12, 15, month=7):  # Daylight saving time, 14:15
            await bot.send_periodic_message.coro(bot)
        self.assertEqual(channels[11].send.await_count, 3)

    async def test_did_you_klopf(self):
        bot = bot_module.DiscordBot()
        bot.send_periodic_message.start = MagicMock()

        await bot.did_you_klopf()
        bot.send_periodic_message.start.assert_called_once()

    async def test_check_time_removes_role_in_every_guild(self):
        bot = await self.make_bot()
        guilds = {}
        for guild_id in (1, 2):
            role = DummyRole(role_id=guild_id * 10, name="r")
            members = [DummyMember(roles=[role]), DummyMember(roles=[])]
            guilds[guild_id] = DummyGuild(guild_id, roles=[role], members=members)
            await bot.database.set_setting(guild_id, "klopf_done_role", str(role.id))
        guilds[3] = DummyGuild(3)
        await bot.database.set_setting(3, "klopf_done_role", "30")  # Deleted role
        await bot.database.set_setting(4, "klopf_done_role", "40")  # Left the guild
        guilds[1].members[0].remove_roles.side_effect = discord.HTTPException(
            MagicMock(), "no"
        )
        bot.get_guild = guilds.get

        with at(12, 13):  # Klopf time, 13:13 in Germany
            await bot.check_time.coro(bot)
        guilds[1].members[0].remove_roles.assert_not_awaited()
        with at(12, 12):
            await bot.check_time.coro(bot)
        for guild_id in (1, 2):
            with_role, without_role = guilds[guild_id].members
            with_role.remove_roles.assert_awaited_once()
            without_role.remove_roles.assert_not_awaited()

    async def test_event_on_message_crazy(self):
        module_bot = bot_module.bot
        module_bot._connection.user = DummyUser(user_id=999)
        message = DummyMessage(author=DummyUser(), content="crazy")
        message.reply = AsyncMock()
        module_bot.process_commands = AsyncMock()
        await bot_module.on_message(message)
        message.reply.assert_awaited()

    async def test_event_on_message_ignores_other_bots(self):
        module_bot = bot_module.bot
        module_bot._connection.user = DummyUser(user_id=999)
        message = DummyMessage(author=DummyUser(bot=True), content="crazy")
        message.reply = AsyncMock()
        await bot_module.on_message(message)
        message.reply.assert_not_awaited()

    async def test_no_mentions_by_default(self):
        mentions = bot_module.DiscordBot().allowed_mentions
        self.assertFalse(mentions.everyone or mentions.roles or mentions.users)

    async def test_event_on_message_ignore_self(self):
        module_bot = bot_module.bot
        module_bot._connection.user = DummyUser(user_id=999)
        message = DummyMessage(author=module_bot.user, content="hi")
        message.reply = AsyncMock()
        module_bot.process_commands = AsyncMock()
        await bot_module.on_message(message)
        module_bot.process_commands.assert_not_called()

    async def test_event_on_message_no_crazy(self):
        module_bot = bot_module.bot
        module_bot._connection.user = DummyUser(user_id=999)
        message = DummyMessage(author=DummyUser(), content="hello")
        message.reply = AsyncMock()
        module_bot.process_commands = AsyncMock()
        await bot_module.on_message(message)
        module_bot.process_commands.assert_awaited()

    async def test_member_join_role_differs_per_guild(self):
        module_bot = bot_module.bot
        await self.use_database(module_bot)
        roles = [DummyRole(role_id=5), DummyRole(role_id=6)]
        await module_bot.database.set_setting(1, "join_role", "5")
        await module_bot.database.set_setting(2, "join_role", "6")
        await module_bot.database.set_setting(4, "join_role", "7")  # Deleted role

        for guild_id, expected in ((1, roles[0]), (2, roles[1]), (3, None), (4, None)):
            guild = DummyGuild(guild_id, roles=roles, system_channel=DummyChannel())
            member = DummyMember(guild=guild)
            await bot_module.on_member_join(member)
            if expected:
                member.add_roles.assert_awaited_once_with(expected)
            else:
                member.add_roles.assert_not_awaited()

        member.guild.id = 1
        member.add_roles.side_effect = discord.HTTPException(MagicMock(), "no")
        await bot_module.on_member_join(member)

    async def test_member_join_leave_messages(self):
        module_bot = bot_module.bot
        await self.use_database(module_bot)
        system_channel, welcome_channel = DummyChannel(1), DummyChannel(2)
        guild = DummyGuild(
            1, system_channel=system_channel, channels=[welcome_channel]
        )
        member = DummyMember(name="Klaus", user_id=9, guild=guild)

        await bot_module.on_member_join(member)
        self.assertEqual(
            system_channel.send.call_args.args[0], "<@9> ist jetzt ein Ährenmann:in!"
        )

        await module_bot.database.set_setting(1, "welcome_channel", "2")
        await module_bot.database.set_setting(1, "leave_message", "Bye {member}")
        await bot_module.on_member_remove(member)
        self.assertEqual(welcome_channel.send.call_args.args[0], "Bye Klaus")

        welcome_channel.send.side_effect = discord.HTTPException(MagicMock(), "no")
        await bot_module.on_member_remove(member)

        guild.channels, guild.system_channel = [], None
        await bot_module.on_member_remove(member)

    async def test_config_missing_exits(self):
        with patch("os.path.isfile", return_value=False):
            with patch("sys.exit", side_effect=SystemExit) as exit_mock:
                with self.assertRaises(SystemExit):
                    runpy.run_module("bot", run_name="__test__")
        self.assertTrue(exit_mock.called)

    async def test_main_guard_runs(self):
        file_mock = MagicMock()
        file_mock.__enter__.return_value.read.return_value = '{"prefix": "!"}'
        with patch("os.path.isfile", return_value=True):
            with patch("builtins.open", return_value=file_mock):
                with patch("discord.ext.commands.Bot.run", return_value=None):
                    runpy.run_module("bot", run_name="__main__")
