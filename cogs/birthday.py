import calendar
from datetime import date

import discord
from discord import app_commands
from discord.ext import commands, tasks
from discord.ext.commands import Context

from guild_settings import MEMBER_MENTIONS, local_now, render_message

# Nobody gets pinged before this hour (in the timezone of the server)
ANNOUNCE_HOUR = 9

# Embed descriptions are limited to 4096 characters, a line needs at most ~40
MAX_LISTED = 50


def celebrated_on(month: int, day: int, year: int) -> date:
    """Returns when a birthday is celebrated: Feb 29 moves to Feb 28 if needed."""
    if (month, day) == (2, 29) and not calendar.isleap(year):
        day = 28
    return date(year, month, day)


def next_birthday(month: int, day: int, today: date) -> date:
    this_year = celebrated_on(month, day, today.year)
    if this_year >= today:
        return this_year
    return celebrated_on(month, day, today.year + 1)


class Birthday(commands.Cog, name="birthday"):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self.announce_birthdays.start()

    async def cog_unload(self) -> None:
        self.announce_birthdays.cancel()

    @commands.hybrid_group(
        name="birthday",
        description="Get pinged on your birthday, or see who is next.",
        fallback="list",
        invoke_without_command=True,
    )
    @commands.guild_only()
    async def birthday(self, context: Context) -> None:
        """
        List the upcoming birthdays of this server.

        :param context: The hybrid command context.
        """
        settings = await self.bot.database.get_settings(context.guild.id)
        today = local_now(settings).date()
        upcoming = sorted(
            (next_birthday(row["month"], row["day"], today), row["user_id"])
            for row in await self.bot.database.get_birthdays(context.guild.id)
            if context.guild.get_member(row["user_id"])
        )
        if not upcoming:
            embed = discord.Embed(
                description="Nobody has added their birthday yet, use `/birthday set`.",
                color=0xE02B2B,
            )
            return await context.send(embed=embed)
        embed = discord.Embed(
            title="🎂 Upcoming birthdays",
            description="\n".join(
                f"**{day.strftime('%d.%m.')}** <@{user_id}>"
                for day, user_id in upcoming[:MAX_LISTED]
            ),
            color=0xBEBEFE,
        )
        await context.send(embed=embed)

    @birthday.command(name="set", description="Save your birthday.")
    @commands.guild_only()
    @app_commands.describe(day="The day (1-31).", month="The month (1-12).")
    async def set_birthday(self, context: Context, day: int, month: int) -> None:
        """
        Save your birthday for this server.

        :param context: The hybrid command context.
        :param day: The day of the month.
        :param month: The month.
        """
        try:
            date(2000, month, day)  # A leap year, so that Feb 29 is valid
        except ValueError:
            embed = discord.Embed(description="That's not a date.", color=0xE02B2B)
            return await context.send(embed=embed)

        await self.bot.database.set_birthday(
            context.guild.id, context.author.id, month, day
        )
        description = f"Saved your birthday: **{day:02}.{month:02}.**"
        channel_id = await self.bot.database.get_id_setting(
            context.guild.id, "birthday_channel"
        )
        if channel_id is None:
            description += (
                "\nBirthdays aren't announced here until an admin sets "
                "`/settings channel birthday_channel`."
            )
        await context.send(embed=discord.Embed(description=description, color=0xBEBEFE))

    @birthday.command(name="remove", description="Delete your birthday.")
    @commands.guild_only()
    async def remove_birthday(self, context: Context) -> None:
        """
        Delete your birthday from this server.

        :param context: The hybrid command context.
        """
        removed = await self.bot.database.remove_birthday(
            context.guild.id, context.author.id
        )
        embed = discord.Embed(
            description=(
                "Your birthday has been deleted."
                if removed
                else "You haven't saved a birthday here."
            ),
            color=0xBEBEFE if removed else 0xE02B2B,
        )
        await context.send(embed=embed)

    @tasks.loop(minutes=15)
    async def announce_birthdays(self) -> None:
        """
        Pings everyone whose birthday is today. Runs often and remembers who was
        pinged, so that a restart neither skips nor repeats a birthday.
        """
        channels = await self.bot.database.get_id_setting_by_guild("birthday_channel")
        for guild_id, channel_id in channels.items():
            guild = self.bot.get_guild(guild_id)
            channel = guild.get_channel(channel_id) if guild else None
            if channel is None:
                continue
            settings = await self.bot.database.get_settings(guild_id)
            now = local_now(settings)
            if now.hour < ANNOUNCE_HOUR:
                continue
            for row in await self.bot.database.get_birthdays(guild_id):
                member = guild.get_member(row["user_id"])
                if (
                    member is None
                    or row["last_announced_year"] == now.year
                    or celebrated_on(row["month"], row["day"], now.year) != now.date()
                ):
                    continue
                try:
                    await channel.send(
                        render_message(settings, "birthday_message", member.mention),
                        allowed_mentions=MEMBER_MENTIONS,
                    )
                except discord.HTTPException as e:
                    self.bot.logger.warning(
                        f"Could not announce a birthday in {guild.name}: {e}"
                    )
                    continue
                await self.bot.database.mark_birthday_announced(
                    guild_id, member.id, now.year
                )

    @announce_birthdays.before_loop
    async def before_announce_birthdays(self) -> None:
        await self.bot.wait_until_ready()


async def setup(bot) -> None:
    await bot.add_cog(Birthday(bot))
