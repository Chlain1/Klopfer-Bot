import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from cogs.moderation import Moderation
from tests.helpers import DummyChannel, DummyContext, DummyGuild, DummyMember, DummyMessage


class DummyAttachment:
    def __init__(self, url="http://example.com/file.png"):
        self.url = url


class DummyUser:
    def __str__(self):
        return "User"


def make_guild(members=()):
    guild = DummyGuild(name="g", guild_id=1, members=list(members))
    guild.owner_id = 1000
    guild.fetch_member = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404), "unknown")
    )
    return guild


def make_member(user_id, top_role):
    member = DummyMember(user_id=user_id)
    member.top_role = top_role
    return member


class DummyBot:
    def __init__(self):
        self.http = SimpleNamespace(ban=AsyncMock())
        self.get_user = MagicMock(return_value=None)
        self.fetch_user = AsyncMock(return_value=DummyUser())


class TestModerationCog(unittest.IsolatedAsyncioTestCase):
    async def test_purge(self):
        bot = DummyBot()
        cog = Moderation(bot)
        channel = DummyChannel()
        channel.purge = AsyncMock(return_value=[1, 2, 3])
        context = DummyContext(channel=channel, author=DummyMember())
        await cog.purge.callback(cog, context, amount=2)
        self.assertTrue(context.send.called)
        self.assertTrue(channel.send.called)

    async def test_purge_and_archive_limits(self):
        cog = Moderation(DummyBot())
        context = DummyContext(guild=make_guild())
        for amount in (-1, 0, 101):
            await cog.purge.callback(cog, context, amount=amount)
        context.channel.purge.assert_not_awaited()
        for limit in (-1, 0, 501):
            await cog.archive.callback(cog, context, limit=limit)
            self.assertNotIn("file", context.send.call_args.kwargs)

    async def test_hackban_hierarchy(self):
        members = [make_member(1, 5), make_member(2, 4), make_member(3, 6), make_member(1000, 1)]
        for author_id, target_id, allowed in (
            (1, 2, True), (1, 1, False), (1, 3, False), (1, 1000, False), (1000, 3, True),
        ):
            for cached in (True, False):
                bot = DummyBot()
                cog = Moderation(bot)
                by_id = {member.id: member for member in members}
                guild = make_guild(members if cached else ())
                guild.fetch_member = AsyncMock(side_effect=by_id.get)
                context = DummyContext(guild=guild, author=by_id[author_id])
                await cog.hackban.callback(cog, context, user_id=str(target_id))
                self.assertEqual(bot.http.ban.await_count, int(allowed), (author_id, target_id))

    async def test_hackban_success(self):
        bot = DummyBot()
        cog = Moderation(bot)
        context = DummyContext(guild=make_guild(), author=DummyMember())
        await cog.hackban.callback(cog, context, user_id="123", reason="x")
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("banned", embed.description)

    async def test_hackban_failure(self):
        bot = DummyBot()
        bot.http.ban = AsyncMock(side_effect=Exception("fail"))
        cog = Moderation(bot)
        context = DummyContext(guild=make_guild(), author=DummyMember())
        await cog.hackban.callback(cog, context, user_id="123")
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("error", embed.description.lower())

    async def test_archive(self):
        bot = DummyBot()
        cog = Moderation(bot)
        channel = DummyChannel(channel_id=999)
        author = DummyMember()
        guild = DummyGuild(name="g", guild_id=1)
        context = DummyContext(channel=channel, guild=guild, author=author)
        msg = DummyMessage(author, content="hello", attachments=[DummyAttachment()], channel=channel)
        channel.set_history([msg])
        await cog.archive.callback(cog, context, limit=1)
        content = context.send.call_args.kwargs["file"].fp.read().decode()
        self.assertIn("hello", content)
        self.assertFalse(os.path.exists("999.log"))

    async def test_archive_without_attachments(self):
        bot = DummyBot()
        cog = Moderation(bot)
        channel = DummyChannel(channel_id=1000)
        author = DummyMember()
        guild = DummyGuild(name="g", guild_id=1)
        context = DummyContext(channel=channel, guild=guild, author=author)
        msg = DummyMessage(author, content="hello", attachments=[], channel=channel)
        channel.set_history([msg])
        await cog.archive.callback(cog, context, limit=1)
        content = context.send.call_args.kwargs["file"].fp.read().decode()
        self.assertIn("hello", content)
        self.assertFalse(os.path.exists("1000.log"))

    async def test_setup(self):
        bot = AsyncMock()
        bot.add_cog = AsyncMock()
        await __import__("cogs.moderation").moderation.setup(bot)
        bot.add_cog.assert_awaited()
