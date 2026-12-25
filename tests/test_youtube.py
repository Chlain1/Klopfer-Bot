import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import feedparser

from cogs import youtube
from tests.helpers import DummyChannel, DummyContext, DummyGuild, DummyRole, open_database

CHANNEL_ID = "UCBR8-60-B28hp2BmDPdntcQ"


def video(number):
    return feedparser.FeedParserDict(
        yt_videoid=f"v{number}",
        published=f"2026-01-{number:02}T12:00:00+00:00",
        title=f"Video {number}",
        link=f"https://youtu.be/v{number}",
        author="Someone",
    )


class TestYouTubeCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.channel = DummyChannel(60)
        self.channel.mention = "<#60>"
        self.channel.permissions_for = lambda member: self.permissions
        self.permissions = discord.Permissions(mention_everyone=True)
        role = DummyRole(role_id=70)
        role.mention = "<@&70>"
        role.mentionable = False
        self.guild = DummyGuild(1, roles=[role], channels=[self.channel])
        self.bot = SimpleNamespace(
            database=self.database,
            logger=MagicMock(),
            get_guild={1: self.guild}.get,
            get_channel={60: self.channel}.get,
            wait_until_ready=AsyncMock(),
        )
        self.cog = youtube.YouTube(self.bot)

    async def subscribe(self, name=CHANNEL_ID, role_id=70, last_published=""):
        await self.database.add_youtube_subscription(
            1, name, CHANNEL_ID, 60, role_id, last_published
        )

    async def check(self, *numbers):
        """Runs an update check and returns the IDs of the announced videos."""
        self.channel.send.reset_mock()
        videos = AsyncMock(return_value=[video(number) for number in numbers])
        with patch("cogs.youtube.fetch_videos", videos):
            await self.cog.check_youtube_updates.coro(self.cog)
        return [
            call.kwargs["embed"].description.split("/")[-1]
            for call in self.channel.send.call_args_list
        ]

    def test_parse_youtube_channel(self):
        for value, expected in {
            CHANNEL_ID: CHANNEL_ID,
            " @YouTube ": "@YouTube",
            "https://www.youtube.com/@YouTube/videos": "@YouTube",
            "youtube.com/@YouTube?si=x": "@YouTube",
            f"https://youtube.com/channel/{CHANNEL_ID}": CHANNEL_ID,
            "https://m.youtube.com/@%C3%84hre": "@Ähre",
            "YouTube": None,
            "UCshort": None,
            "https://example.com/@YouTube": None,
            "--exec": None,
        }.items():
            with self.subTest(value):
                self.assertEqual(youtube.parse_youtube_channel(value), expected)

    async def test_resolve_channel_id(self):
        self.assertEqual(await youtube.resolve_channel_id(CHANNEL_ID), CHANNEL_ID)
        run = AsyncMock(return_value={"channel_id": CHANNEL_ID})
        with patch("cogs.youtube._run_ytdlp", run):
            self.assertEqual(await youtube.resolve_channel_id("@a"), CHANNEL_ID)
            self.assertEqual(run.call_args.args[-1], "https://www.youtube.com/@a")
            run.return_value = None
            with self.assertRaises(ValueError):
                await youtube.resolve_channel_id("@a")

    async def test_announces_every_new_video_once(self):
        await self.subscribe(last_published=video(1).published)
        self.assertEqual(await self.check(1), [])
        self.assertEqual(await self.check(1, 2, 3), ["v2", "v3"])
        self.assertEqual(self.channel.send.call_args.kwargs["content"], "<@&70>")
        self.assertEqual(await self.check(1, 2, 3), [])

    async def test_deleted_video_does_not_repeat_older_ones(self):
        await self.subscribe(last_published=video(3).published)
        self.assertEqual(await self.check(1, 2), [])
        self.assertEqual(await self.check(1, 2, 4), ["v4"])

    async def test_first_video_and_limit(self):
        await self.subscribe()
        self.assertEqual(await self.check(), [])
        self.assertEqual(await self.check(1), ["v1"])
        self.assertEqual(
            await self.check(*range(1, 10)), ["v5", "v6", "v7", "v8", "v9"]
        )

    async def test_imported_subscription(self):
        await self.database.connection.execute(
            "INSERT INTO youtube_subscriptions VALUES (1, '@a', NULL, 60, 1, 'v2', NULL)"
        )
        with patch(
            "cogs.youtube.resolve_channel_id", AsyncMock(return_value=CHANNEL_ID)
        ):
            self.assertEqual(await self.check(1, 2, 3), ["v3"])
        self.assertEqual(self.channel.send.call_args.kwargs["content"], "@everyone")
        sub = (await self.database.get_youtube_subscriptions(1))[0]
        self.assertEqual(sub["youtube_id"], CHANNEL_ID)

    async def test_imported_subscription_with_unknown_video(self):
        await self.subscribe(last_published=None)
        self.assertEqual(await self.check(1, 2), [])
        self.assertEqual(await self.check(1, 2, 3), ["v3"])

    async def test_error_does_not_stop_other_subscriptions(self):
        await self.subscribe("@broken", role_id=71)
        await self.subscribe()
        self.channel.send.side_effect = [discord.HTTPException(MagicMock(), "x"), None]
        self.assertEqual(len(await self.check(1)), 2)
        self.bot.logger.error.assert_called_once()

    async def test_unknown_guild_and_channel(self):
        await self.database.add_youtube_subscription(9, "@a", CHANNEL_ID, 60, 9, "")
        self.assertEqual(await self.check(1), [])
        await self.subscribe()
        self.guild.channels = []
        self.assertEqual(await self.check(1), [])

    async def submit(self, name="@a", channel="60", role=""):
        modal = youtube.YouTubeSubscribeModal(self.cog, self.guild)
        modal.youtube_channel._value = name
        modal.discord_channel._value = channel
        modal.role_id._value = role
        interaction = SimpleNamespace(
            user=None,
            response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        with patch("cogs.youtube.discord.TextChannel", DummyChannel):
            await modal.on_submit(interaction)
        send = interaction.response.send_message
        if not send.called:
            send = interaction.followup.send
        return send.call_args.kwargs["embed"].description

    async def test_subscribe_modal(self):
        self.assertIn("not a YouTube", await self.submit(name="nope"))
        self.assertIn("Invalid Discord", await self.submit(channel="61"))
        self.assertIn("must be a number", await self.submit(channel="x"))
        self.assertIn("Invalid role", await self.submit(role="71"))
        self.assertIn("must be a number", await self.submit(role="x"))

        resolve = AsyncMock(return_value=CHANNEL_ID)
        videos = AsyncMock(return_value=[video(1)])
        with patch("cogs.youtube.resolve_channel_id", resolve):
            with patch("cogs.youtube.fetch_videos", videos):
                self.assertIn("Successfully", await self.submit(role="70"))
                self.assertIn("Already", await self.submit(name=CHANNEL_ID))
            resolve.side_effect = ValueError
            self.assertIn("Could not find", await self.submit())
        self.assertEqual(await self.check(1), [])
        self.assertEqual(await self.check(1, 2), ["v2"])

    async def test_subscribe_needs_permission_to_ping(self):
        everyone = DummyRole(role_id=1)  # Has the ID of the server
        everyone.mention, everyone.mentionable = "@everyone", True
        self.guild.roles.append(everyone)
        with patch("cogs.youtube.resolve_channel_id", AsyncMock(return_value=CHANNEL_ID)):
            with patch("cogs.youtube.fetch_videos", AsyncMock(return_value=[])):
                self.permissions = discord.Permissions(manage_guild=True)
                for role in ("", "1", "70"):
                    self.assertIn("not allowed", await self.submit(role=role))
                self.assertEqual(await self.database.get_youtube_subscriptions(1), [])
                self.guild.roles[0].mentionable = True
                self.assertIn("Successfully", await self.submit(role="70"))
                self.permissions = discord.Permissions(mention_everyone=True)
                await self.database.remove_youtube_subscription(1, "@a")
                self.assertIn("Successfully", await self.submit())

    async def test_list(self):
        context = DummyContext(guild=self.guild)
        await self.cog.youtube_list.callback(self.cog, context)
        embed = context.send.call_args.kwargs["embed"]
        self.assertIn("No YouTube", embed.description)
        await self.subscribe()
        await self.subscribe("@deleted", role_id=71)
        await self.cog.youtube_list.callback(self.cog, context)
        fields = context.send.call_args.kwargs["embed"].fields
        self.assertIn("<@&70>", fields[0].value)
        self.assertIn("Deleted role", fields[1].value)

    async def test_unsubscribe(self):
        context = DummyContext(guild=self.guild)
        await self.cog.youtube_unsubscribe.callback(self.cog, context)
        self.assertNotIn("view", context.send.call_args.kwargs)

        await self.subscribe()
        await self.cog.youtube_unsubscribe.callback(self.cog, context)
        view = context.send.call_args.kwargs["view"]
        view.select._values = [CHANNEL_ID]
        interaction = SimpleNamespace(
            permissions=discord.Permissions.none(),
            response=SimpleNamespace(send_message=AsyncMock()),
            message=SimpleNamespace(edit=AsyncMock()),
        )
        await view.select.callback(interaction)
        self.assertEqual(len(await self.database.get_youtube_subscriptions(1)), 1)
        interaction.permissions = discord.Permissions.all()
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_youtube_subscriptions(1), [])
        await view.select.callback(interaction)
        embed = interaction.response.send_message.call_args.kwargs["embed"]
        self.assertIn("not found", embed.description)
