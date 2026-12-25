import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from cogs import klopfen
from tests.helpers import DummyContext, DummyGuild, DummyMember, DummyRole, open_database

KLOPF_ROLE = 100
DONE_ROLE = 200


def at(hour, minute):
    """Sets the current time, given in UTC on a winter day."""
    now = datetime(2026, 1, 1, hour, minute, tzinfo=timezone.utc)
    return patch("guild_settings.discord.utils.utcnow", return_value=now)


class TestKlopfenCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        await self.database.set_setting(1, "klopf_role", str(KLOPF_ROLE))
        await self.database.set_setting(1, "klopf_done_role", str(DONE_ROLE))
        self.cog = klopfen.Klopf(SimpleNamespace(database=self.database))
        self.roles = [DummyRole(role_id=KLOPF_ROLE), DummyRole(role_id=DONE_ROLE)]

    async def test_leaderboard_command(self):
        members = [DummyMember(name=f"m{i}", user_id=i) for i in range(30)]
        for member in members:
            await self.database.add_klopf(1, member.id, correct=member.id != 0)
        await self.database.add_klopf(1, 7, correct=True)
        await self.database.add_klopf(1, 99, correct=True)  # Left the server
        await self.database.add_klopf(2, 8, correct=True)  # Other server
        context = DummyContext(guild=DummyGuild(members=members))
        await self.cog.leaderboard.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("Leaderboard", embed.title)
        self.assertEqual(len(embed.fields), 25)
        self.assertEqual(embed.fields[0].name, "m7")
        self.assertIn("Score: 2", embed.fields[0].value)

    async def test_not_configured(self):
        member = DummyMember(roles=self.roles)
        for guild in (DummyGuild(2, roles=self.roles), DummyGuild(1, roles=[])):
            for command in (self.cog.klopf, self.cog.kjoin, self.cog.kleave):
                context = DummyContext(guild=guild, author=member)
                await command.callback(self.cog, context)
                embed = context.send.call_args.kwargs["embed"]
                self.assertIn("/settings role klopf_role", embed.description)

    async def test_klopf_done_role_not_configured(self):
        await self.database.set_setting(1, "klopf_done_role", None)
        context = DummyContext(guild=DummyGuild(roles=self.roles))
        await self.cog.klopf.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("/settings role klopf_done_role", embed.description)

    async def test_klopf_twice_is_wrong(self):
        member = DummyMember(user_id=1, roles=self.roles)
        context = DummyContext(guild=DummyGuild(roles=self.roles), author=member)
        with at(9, 10):
            await self.cog.klopf.callback(self.cog, context)
        self.assertEqual((await self.database.get_leaderboard(1))[0]["score"], -5)

    async def test_klopf_correct_time(self):
        member = DummyMember(user_id=1, roles=self.roles[:1])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        with at(9, 10):
            await self.cog.klopf.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("richtig geklopft", embed.description)
        member.add_roles.assert_awaited_once_with(self.roles[1])
        self.assertEqual((await self.database.get_leaderboard(1))[0]["score"], 1)

    async def test_klopf_wrong_time(self):
        member = DummyMember(user_id=1, roles=self.roles[:1])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        with at(9, 9):
            await self.cog.klopf.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("falsch", embed.description)

    async def test_klopf_uses_timezone_of_server(self):
        member = DummyMember(user_id=1, roles=self.roles[:1])
        context = DummyContext(guild=DummyGuild(roles=self.roles), author=member)
        await self.database.set_setting(1, "timezone", "Asia/Kolkata")  # UTC+5:30
        for now, score in ((at(9, 10), -5), (at(9, 45), -4)):  # 14:40 and 15:15
            with now:
                await self.cog.klopf.callback(self.cog, context)
            self.assertEqual((await self.database.get_leaderboard(1))[0]["score"], score)

    async def test_klopf_not_participating(self):
        member = DummyMember(user_id=1, roles=[])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        await self.cog.klopf.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("nicht teil", embed.description)

    async def test_kjoin_already_in(self):
        member = DummyMember(user_id=1, roles=self.roles[:1])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        await self.cog.kjoin.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("schon teil", embed.description)

    async def test_kjoin_new(self):
        member = DummyMember(user_id=1, roles=[])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        await self.cog.kjoin.callback(self.cog, context)
        member.add_roles.assert_awaited()

    async def test_kleave(self):
        member = DummyMember(user_id=1, roles=self.roles[:1])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        await self.cog.kleave.callback(self.cog, context)
        member.remove_roles.assert_awaited()

    async def test_kleave_not_in(self):
        member = DummyMember(user_id=1, roles=[])
        guild = DummyGuild(roles=self.roles)
        context = DummyContext(guild=guild, author=member)
        await self.cog.kleave.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("nicht teil", embed.description)

    async def test_setup(self):
        bot = AsyncMock()
        bot.add_cog = AsyncMock()
        await klopfen.setup(bot)
        bot.add_cog.assert_awaited()
