import asyncio
import re
from datetime import datetime
from urllib.parse import quote, unquote

import aiohttp
import discord
from discord.ext import commands, tasks
from discord.ext.commands import Context
import feedparser

from cogs.music import _run_ytdlp

FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
FEED_TIMEOUT = aiohttp.ClientTimeout(total=20)

# After a long downtime, only announce this many of the missed videos per channel
MAX_ANNOUNCED_VIDEOS = 5

youtube_url_rx = re.compile(r"^(?:https?://)?(?:www\.|m\.)?youtube\.com/(?:channel/)?")
channel_id_rx = re.compile(r"UC[\w-]{22}", re.ASCII)
handle_rx = re.compile(r"@[^\s/?#&]+")


def parse_youtube_channel(value: str) -> str | None:
    """
    Extracts the channel ID or @handle out of what a user entered.

    :param value: A channel ID, a @handle or the URL of a channel.
    :return: The channel ID or @handle, None if it's neither.
    """
    name = re.split(r"[/?#]", youtube_url_rx.sub("", unquote(value.strip())))[0]
    if channel_id_rx.fullmatch(name) or handle_rx.fullmatch(name):
        return name
    return None


async def resolve_channel_id(youtube_channel: str) -> str:
    """Returns the channel ID of a @handle. Channel IDs are returned unchanged."""
    if not youtube_channel.startswith("@"):
        return youtube_channel
    info = await _run_ytdlp(
        "-J",
        "--flat-playlist",
        "--playlist-items",
        "1",
        f"https://www.youtube.com/{quote(youtube_channel, safe='@')}",
    )
    channel_id = (info or {}).get("channel_id")
    if not channel_id:
        raise ValueError(f"No channel ID found for {youtube_channel}")
    return channel_id


async def fetch_videos(youtube_id: str) -> list:
    """Returns the latest videos of a channel, oldest first."""
    async with aiohttp.ClientSession(timeout=FEED_TIMEOUT) as session:
        async with session.get(FEED_URL.format(youtube_id)) as response:
            response.raise_for_status()
            content = await response.read()
    feed = await asyncio.to_thread(feedparser.parse, content)
    # The timestamps are ISO 8601 in UTC, so they sort correctly as text
    return sorted(feed.entries, key=lambda video: video.published)


def role_ping(guild: discord.Guild, role_id: int) -> str:
    """Returns the text that pings a role, nothing if the role was deleted."""
    if role_id == guild.id:
        return "@everyone"
    role = guild.get_role(role_id)
    return role.mention if role else ""


class YouTube(commands.Cog, name="youtube"):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.check_youtube_updates.start()

    async def cog_unload(self) -> None:
        self.check_youtube_updates.cancel()

    @commands.hybrid_command(
        name="youtube_subscribe",
        description="Subscribe to YouTube channel notifications.",
    )
    @commands.has_permissions(manage_guild=True)
    async def youtube_subscribe(self, context: Context) -> None:
        """
        Subscribe to YouTube channel notifications via modal.

        :param context: The hybrid command context.
        """
        if context.interaction is None:
            embed = discord.Embed(
                description="❌ This command only works as a slash command: `/youtube_subscribe`",
                color=0xE02B2B,
            )
            return await context.send(embed=embed)
        
        modal = YouTubeSubscribeModal(self, context.guild)
        await context.interaction.response.send_modal(modal)

    @commands.hybrid_command(
        name="youtube_unsubscribe",
        description="Unsubscribe from YouTube channel notifications.",
    )
    @commands.has_permissions(manage_guild=True)
    async def youtube_unsubscribe(self, context: Context) -> None:
        """
        Unsubscribe from YouTube channel notifications via dropdown.

        :param context: The hybrid command context.
        """
        subscriptions = await self.bot.database.get_youtube_subscriptions(
            context.guild.id
        )
        if not subscriptions:
            embed = discord.Embed(
                description="No YouTube subscriptions found for this server.",
                color=0xE02B2B,
            )
            return await context.send(embed=embed)

        embed = discord.Embed(
            title="Unsubscribe from YouTube Channel",
            description="Select a channel to unsubscribe from:",
            color=0xFF0000,
        )
        view = YouTubeUnsubscribeView(self, context.guild, subscriptions)
        await context.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="youtube_list",
        description="List all YouTube subscriptions for this server.",
    )
    @commands.has_permissions(manage_guild=True)
    async def youtube_list(self, context: Context) -> None:
        """
        List all YouTube subscriptions for this server.

        :param context: The hybrid command context.
        """
        subscriptions = await self.bot.database.get_youtube_subscriptions(
            context.guild.id
        )
        if not subscriptions:
            embed = discord.Embed(
                description="No YouTube subscriptions found for this server.",
                color=0xE02B2B,
            )
            return await context.send(embed=embed)

        embed = discord.Embed(
            title="YouTube Subscriptions",
            description="List of all active YouTube subscriptions:",
            color=0xFF0000,
        )

        # Discord doesn't allow more than 25 fields
        for sub in subscriptions[:25]:
            channel = self.bot.get_channel(sub["channel_id"])
            channel_mention = channel.mention if channel else "Unknown Channel"
            role_mention = role_ping(context.guild, sub["role_id"]) or "Deleted role"

            embed.add_field(
                name=f"📺 {sub['youtube_channel']}",
                value=f"Channel: {channel_mention}\nRole: {role_mention}",
                inline=False,
            )

        await context.send(embed=embed)

    @tasks.loop(minutes=10)
    async def check_youtube_updates(self) -> None:
        """Check for new YouTube videos every 10 minutes."""
        for sub in await self.bot.database.get_all_youtube_subscriptions():
            guild = self.bot.get_guild(sub["guild_id"])
            if not guild:
                continue
            try:
                await self.check_subscription(guild, sub)
            except Exception as e:
                self.bot.logger.error(
                    f"Error checking YouTube updates for {sub['youtube_channel']}: "
                    f"{type(e).__name__}: {e}"
                )

    @check_youtube_updates.before_loop
    async def before_check_youtube_updates(self) -> None:
        await self.bot.wait_until_ready()

    async def check_subscription(self, guild: discord.Guild, sub: dict) -> None:
        """Announces the videos of one subscription that are new since the last check."""
        youtube_id = sub["youtube_id"] or await resolve_channel_id(
            sub["youtube_channel"]
        )
        videos = await fetch_videos(youtube_id)
        newest = videos[-1].published if videos else ""

        seen_until = sub["last_published"]
        if seen_until is None:
            # Imported from the old JSON file, which only knew the last video's ID.
            # If that's gone too, start with the next video instead of old ones.
            seen_until = next(
                (v.published for v in videos if v.yt_videoid == sub["last_video_id"]),
                newest,
            )
        new_videos = [video for video in videos if video.published > seen_until]

        # Saved before sending, so that a failure can't ping people repeatedly.
        # The newest video may have been deleted, never go back in time then.
        await self.bot.database.update_youtube_subscription(
            sub["guild_id"],
            sub["youtube_channel"],
            youtube_id,
            max(seen_until, newest),
        )

        channel = guild.get_channel(sub["channel_id"])
        if channel is None:
            return
        for video in new_videos[-MAX_ANNOUNCED_VIDEOS:]:
            embed = discord.Embed(
                title="🎬 New YouTube Video!",
                description=f"**{video.title}**\n\n{video.link}",
                color=0xFF0000,
                timestamp=datetime.fromisoformat(video.published),
            )
            embed.set_image(
                url=f"https://i.ytimg.com/vi/{video.yt_videoid}/hqdefault.jpg"
            )
            embed.set_footer(text=f"Channel: {video.get('author', youtube_id)}")
            await channel.send(
                content=role_ping(guild, sub["role_id"]) or None,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(everyone=True, roles=True),
            )


class YouTubeSubscribeModal(discord.ui.Modal, title="Subscribe to YouTube Channel"):
    def __init__(self, cog: 'YouTube', guild: discord.Guild):
        super().__init__()
        self.cog = cog
        self.guild = guild

    youtube_channel = discord.ui.TextInput(
        label="YouTube Channel",
        placeholder="@username, UC... or the URL of the channel",
        required=True,
        max_length=100,
    )

    discord_channel = discord.ui.TextInput(
        label="Discord Channel ID",
        placeholder="Channel ID where notifications will be sent",
        required=True,
        max_length=20,
    )

    role_id = discord.ui.TextInput(
        label="Role ID (optional)",
        placeholder="Leave empty for @everyone",
        required=False,
        max_length=20,
    )

    async def on_submit(self, interaction: discord.Interaction):
        youtube_channel = parse_youtube_channel(self.youtube_channel.value)
        discord_channel_id = self.discord_channel.value.strip()
        role_id_value = self.role_id.value.strip()

        if youtube_channel is None:
            embed = discord.Embed(
                description="❌ That's not a YouTube channel ID, @username or channel URL!",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(embed=embed, ephemeral=True)

        # Validate Discord channel
        try:
            channel = self.guild.get_channel(int(discord_channel_id))
            if not channel or not isinstance(channel, discord.TextChannel):
                embed = discord.Embed(
                    description="❌ Invalid Discord channel ID!",
                    color=0xE02B2B,
                )
                return await interaction.response.send_message(embed=embed, ephemeral=True)
        except ValueError:
            embed = discord.Embed(
                description="❌ Discord channel ID must be a number!",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(embed=embed, ephemeral=True)

        # Validate role ID (optional)
        if role_id_value:
            try:
                role = self.guild.get_role(int(role_id_value))
                if not role:
                    embed = discord.Embed(
                        description="❌ Invalid role ID!",
                        color=0xE02B2B,
                    )
                    return await interaction.response.send_message(embed=embed, ephemeral=True)
                role_id = role.id
                mentionable = role.mentionable and role_id != self.guild.id
                role_mention = role.mention
            except ValueError:
                embed = discord.Embed(
                    description="❌ Role ID must be a number!",
                    color=0xE02B2B,
                )
                return await interaction.response.send_message(embed=embed, ephemeral=True)
        else:
            role_id = self.guild.id  # The ID of @everyone
            role_mention = "@everyone"
            mentionable = False

        # The bot pings on behalf of the user, so they need the permission themselves
        if not mentionable and not channel.permissions_for(interaction.user).mention_everyone:
            embed = discord.Embed(
                description=f"❌ You are not allowed to ping {role_mention} in {channel.mention}! "
                "Enter the ID of a role you may ping. Leaving it empty means @everyone.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(embed=embed, ephemeral=True)

        # Looking the channel up can take longer than the 3 seconds Discord allows
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            youtube_id = await resolve_channel_id(youtube_channel)
            videos = await fetch_videos(youtube_id)
        except Exception as e:
            self.cog.bot.logger.warning(
                f"Could not look up YouTube channel {youtube_channel}: "
                f"{type(e).__name__}: {e}"
            )
            embed = discord.Embed(
                description=f"❌ Could not find **{youtube_channel}** on YouTube. "
                "Check the name, or try again later.",
                color=0xE02B2B,
            )
            return await interaction.followup.send(embed=embed, ephemeral=True)

        # Check if subscription already exists
        database = self.cog.bot.database
        for sub in await database.get_youtube_subscriptions(self.guild.id):
            if youtube_id == sub["youtube_id"] or youtube_channel == sub["youtube_channel"]:
                embed = discord.Embed(
                    description=f"❌ Already subscribed to **{youtube_channel}**!",
                    color=0xE02B2B,
                )
                return await interaction.followup.send(embed=embed, ephemeral=True)

        await database.add_youtube_subscription(
            self.guild.id,
            youtube_channel,
            youtube_id,
            channel.id,
            role_id,
            # Only videos published from now on are announced
            videos[-1].published if videos else "",
        )

        embed = discord.Embed(
            description=f"✅ Successfully subscribed to **{youtube_channel}**!\n"
            f"📺 Notifications will be sent to {channel.mention}\n"
            f"🔔 Role to ping: {role_mention}",
            color=0x00FF00,
        )
        await interaction.followup.send(embed=embed, ephemeral=True)


class YouTubeUnsubscribeView(discord.ui.View):
    def __init__(self, cog: 'YouTube', guild: discord.Guild, subscriptions: list[dict]):
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.select = YouTubeUnsubscribeSelect(cog, guild, subscriptions)
        self.add_item(self.select)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class YouTubeUnsubscribeSelect(discord.ui.Select):
    def __init__(self, cog: 'YouTube', guild: discord.Guild, subscriptions: list[dict]):
        self.cog = cog
        self.guild = guild

        # Build options
        options = []
        for sub in subscriptions:
            channel = guild.get_channel(sub["channel_id"])
            channel_name = channel.name if channel else "Unknown Channel"
            options.append(
                discord.SelectOption(
                    label=sub["youtube_channel"][:100],
                    value=sub["youtube_channel"],
                    description=f"Notifications in #{channel_name}"
                )
            )

        options = options[:25]  # Discord limit

        super().__init__(
            placeholder="Choose a channel to unsubscribe",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        # The menu is visible to everyone in the channel
        if not interaction.permissions.manage_guild:
            return await interaction.response.send_message(
                "You are not allowed to do that.", ephemeral=True
            )

        youtube_channel_id = self.values[0]
        if not await self.cog.bot.database.remove_youtube_subscription(
            self.guild.id, youtube_channel_id
        ):
            embed = discord.Embed(
                description=f"❌ Subscription not found for **{youtube_channel_id}**.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(embed=embed, ephemeral=True)

        embed = discord.Embed(
            description=f"✅ Successfully unsubscribed from **{youtube_channel_id}**!",
            color=0x00FF00,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

        # Disable the view
        for item in self.view.children:
            item.disabled = True
        await interaction.message.edit(view=self.view)


async def setup(bot) -> None:
    await bot.add_cog(YouTube(bot))
