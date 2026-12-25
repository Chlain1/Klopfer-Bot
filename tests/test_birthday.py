import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from cogs import birthday
from tests.helpers import (
    DummyChannel,
    DummyContext,
    DummyGuild,
    DummyMember,
    open_database,
)


class TestBirthdayCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.channel = DummyChannel(60)
        self.members = [DummyMember(user_id=1), DummyMember(user_id=2)]
        self.guild = DummyGuild(1, members=self.members, channels=[self.channel])
        bot = SimpleNamespace(
            database=self.database,
            logger=MagicMock(),
            get_guild={1: self.guild}.get,
            wait_until_ready=AsyncMock(),
        )
        self.cog = birthday.Birthday(bot)

    async def run_command(self, command, *args, author=None):
        context = DummyContext(guild=self.guild, author=author or self.members[0])
        await command.callback(self.cog, context, *args)
        return context.send.call_args.kwargs["embed"].description

    async def announce(self, *now):
        self.channel.send.reset_mock()
        with patch("cogs.birthday.datetime") as fake:
            fake.now.return_value = datetime(*now)
            await self.cog.announce_birthdays.coro(self.cog)
        return self.channel.send.await_count

    def test_leap_day(self):
        self.assertEqual(birthday.celebrated_on(2, 29, 2027), date(2027, 2, 28))
        self.assertEqual(birthday.celebrated_on(2, 29, 2028), date(2028, 2, 29))
        self.assertEqual(
            birthday.next_birthday(2, 29, date(2027, 3, 1)), date(2028, 2, 29)
        )

    async def test_commands(self):
        self.assertIn("Nobody", await self.run_command(self.cog.birthday))
        reply = await self.run_command(self.cog.set_birthday, 31, 2)
        self.assertIn("not a date", reply)
        reply = await self.run_command(self.cog.set_birthday, 24, 12)
        self.assertIn("24.12.", reply)
        self.assertIn("birthday_channel", reply)
        self.assertIn("<@1>", await self.run_command(self.cog.birthday))
        self.assertIn("deleted", await self.run_command(self.cog.remove_birthday))
        self.assertIn("haven't", await self.run_command(self.cog.remove_birthday))

    async def test_list_starts_with_next_birthday(self):
        await self.database.set_birthday(1, 1, 1, 5)
        await self.database.set_birthday(1, 2, 12, 24)
        with patch("cogs.birthday.datetime") as fake:
            fake.now.return_value = datetime(2026, 12, 20)
            reply = await self.run_command(self.cog.birthday)
        self.assertLess(reply.index("<@2>"), reply.index("<@1>"))

    async def test_announced_once_per_year(self):
        await self.database.set_birthday(1, 1, 12, 24)
        await self.database.set_birthday(1, 2, 12, 25)
        await self.database.set_birthday(1, 3, 12, 24)  # Left the server
        self.assertEqual(await self.announce(2026, 12, 24, 10), 0)  # No channel set

        await self.database.set_setting(1, "birthday_channel", "60")
        await self.database.set_setting(9, "birthday_channel", "90")  # Bot left
        self.assertEqual(await self.announce(2026, 12, 24, 8), 0)  # Too early
        self.assertEqual(await self.announce(2026, 12, 24, 10), 1)
        self.assertIn("<@1>", self.channel.send.call_args.args[0])
        self.assertEqual(await self.announce(2026, 12, 24, 11), 0)
        self.assertEqual(await self.announce(2027, 12, 24, 10), 1)

    async def test_failed_announcement_is_retried(self):
        await self.database.set_birthday(1, 1, 12, 24)
        await self.database.set_setting(1, "birthday_channel", "60")
        self.channel.send.side_effect = discord.HTTPException(MagicMock(), "no")
        await self.announce(2026, 12, 24, 10)
        self.channel.send.side_effect = None
        self.assertEqual(await self.announce(2026, 12, 24, 11), 1)

    async def test_loop_lifecycle(self):
        await self.cog.before_announce_birthdays()
        self.cog.announce_birthdays.start = MagicMock()
        await self.cog.cog_load()
        self.cog.announce_birthdays.start.assert_called_once()
        await self.cog.cog_unload()

    async def test_setup(self):
        bot = AsyncMock()
        await birthday.setup(bot)
        bot.add_cog.assert_awaited()
