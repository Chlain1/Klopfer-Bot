import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from cogs import settings
from guild_settings import CHANNEL_SETTINGS, MESSAGE_SETTINGS, ROLE_SETTINGS
from tests.helpers import DummyContext, DummyGuild, DummyMember, open_database


def make_role(position, role_id=50, default=False, managed=False):
    role = MagicMock(spec=discord.Role, id=role_id, managed=managed, position=position)
    role.mention = f"<@&{role_id}>"
    role.is_default.return_value = default
    role.__ge__ = lambda self, other: self.position >= other.position
    return role


class TestSettingsCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.cog = settings.Settings(SimpleNamespace(database=self.database))
        guild = DummyGuild(1)
        guild.owner_id = 1000
        guild.me = SimpleNamespace(top_role=make_role(10))
        author = DummyMember(user_id=2)
        author.top_role = make_role(5)
        self.context = DummyContext(guild=guild, author=author)

    def reply(self):
        return self.context.send.call_args.kwargs["embed"]

    async def set_role(self, role):
        await self.cog.set_role.callback(self.cog, self.context, "join_role", role)
        return await self.database.get_id_setting(1, "join_role")

    async def test_set_and_reset_role(self):
        self.assertEqual(await self.set_role(make_role(4)), 50)
        self.assertIsNone(await self.set_role(None))
        self.assertIn("reset", self.reply().description)

    async def test_refuses_unusable_roles(self):
        for role in (
            make_role(0, default=True),
            make_role(1, managed=True),
            make_role(10),  # Not below the bot
            make_role(5),  # Not below the author
        ):
            self.assertIsNone(await self.set_role(role))

    async def test_owner_may_use_roles_above_own(self):
        self.context.author.id = 1000
        self.assertEqual(await self.set_role(make_role(6)), 50)

    async def test_channel(self):
        channel = MagicMock(id=60, mention="<#60>")
        channel.permissions_for.return_value = discord.Permissions.none()
        callback = self.cog.set_channel.callback
        await callback(self.cog, self.context, "klopf_channel", channel)
        self.assertEqual(await self.database.get_settings(1), {})

        channel.permissions_for.return_value = discord.Permissions.all()
        await callback(self.cog, self.context, "klopf_channel", channel)
        self.assertEqual(await self.database.get_settings(1), {"klopf_channel": "60"})
        await callback(self.cog, self.context, "klopf_channel", None)
        self.assertEqual(await self.database.get_settings(1), {})

    async def test_message_and_show(self):
        await self.set_role(make_role(4))
        await self.cog.set_message.callback(
            self.cog, self.context, "leave_message", text="Bye {member}"
        )
        await self.cog.settings.callback(self.cog, self.context)
        fields = {field.name: field.value for field in self.reply().fields}
        self.assertEqual(
            set(fields), {*ROLE_SETTINGS, *CHANNEL_SETTINGS, *MESSAGE_SETTINGS, "timezone"}
        )
        self.assertIn("<@&50>", fields["join_role"])
        self.assertIn("Europe/Berlin", fields["timezone"])
        self.assertIn("not set", fields["klopf_channel"])
        self.assertEqual(fields["leave_message"], "Bye {member}")

    async def test_timezone(self):
        async def set_timezone(name):
            await self.cog.set_timezone.callback(self.cog, self.context, name)
            return await self.database.get_setting(1, "timezone")

        self.assertEqual(await set_timezone(" america/new_york "), "America/New_York")
        for name in ("Mars/Olympus", "../../etc/passwd", ""):
            self.assertEqual(await set_timezone(name), "America/New_York")
            self.assertIn("don't know", self.reply().description)
        self.assertIsNone(await set_timezone(None))

        choices = await self.cog.suggest_timezones(None, "new y")
        self.assertEqual([choice.value for choice in choices], ["America/New_York"])
        self.assertEqual(len(await self.cog.suggest_timezones(None, "")), 25)

    async def test_setup(self):
        bot = AsyncMock()
        await settings.setup(bot)
        bot.add_cog.assert_awaited()
