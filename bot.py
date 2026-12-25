"""
Copyright © Krypton 2019-Present - https://github.com/kkrypt0nn (https://krypton.ninja)
Description:
🐍 A simple template to start to code your own and personalized Discord bot in Python

Version: 6.5.0
"""

import json
import logging
import os
import platform
import random
import sys
import asyncio
from datetime import time, timedelta

import discord
from discord.ext import commands, tasks
from discord.ext.commands import Context, bot
from dotenv import load_dotenv

from database import DatabaseManager
from guild_settings import MEMBER_MENTIONS, local_now, render_message


# The klopf loops run every minute, because the time differs between servers. These are
# the (hour, minute) in the timezone of a server at which they do something.
EVERY_MINUTE = [time(hour, minute) for hour in range(24) for minute in range(60)]
# asyncio may wake a loop up slightly too early, when it's still the previous minute.
WAKE_UP_TOLERANCE = timedelta(seconds=1)
CHECK_TIMES = {(hour, hour - 1) for hour in range(1, 24)} | {(23, 59)}
PERIODIC_MESSAGE_TIMES = {(hour, hour + 1) for hour in range(23)}

# Load environment variables from .env file
load_dotenv()

DATABASE_PATH = os.getenv(
    "DATABASE_PATH",
    f"{os.path.realpath(os.path.dirname(__file__))}/database/database.db",
)

if not os.path.isfile(f"{os.path.realpath(os.path.dirname(__file__))}/config.json"):
    sys.exit("'config.json' not found! Please add it and try again.")
else:
    with open(f"{os.path.realpath(os.path.dirname(__file__))}/config.json") as file:
        config = json.load(file)

"""	
Setup bot intents (events restrictions)
For more information about intents, please go to the following websites:
https://discordpy.readthedocs.io/en/latest/intents.html
https://discordpy.readthedocs.io/en/latest/intents.html#privileged-intents


Default Intents:
intents.bans = True
intents.dm_messages = True
intents.dm_reactions = True
intents.dm_typing = True
intents.emojis = True
intents.emojis_and_stickers = True
intents.guild_messages = True
intents.guild_reactions = True
intents.guild_scheduled_events = True
intents.guild_typing = True
intents.guilds = True
intents.integrations = True
intents.invites = True
intents.messages = True # `message_content` is required to get the content of the messages
intents.reactions = True
intents.typing = True
intents.voice_states = True
intents.webhooks = True

Privileged Intents (Needs to be enabled on developer portal of Discord), please use them only if you need them:
intents.members = True
intents.message_content = True
intents.presences = True
"""

intents = discord.Intents.default()
intents.members = True

"""
Uncomment this if you want to use prefix (normal) commands.
It is recommended to use slash commands and therefore not use prefix commands.

If you want to use prefix commands, make sure to also enable the intent below in the Discord developer portal.
"""
intents.message_content = True

# Setup both of the loggers


class LoggingFormatter(logging.Formatter):
    # Colors
    black = "\x1b[30m"
    red = "\x1b[31m"
    green = "\x1b[32m"
    yellow = "\x1b[33m"
    blue = "\x1b[34m"
    gray = "\x1b[38m"
    # Styles
    reset = "\x1b[0m"
    bold = "\x1b[1m"

    COLORS = {
        logging.DEBUG: gray + bold,
        logging.INFO: blue + bold,
        logging.WARNING: yellow + bold,
        logging.ERROR: red,
        logging.CRITICAL: red + bold,
    }

    def format(self, record):
        log_color = self.COLORS[record.levelno]
        format = "(black){asctime}(reset) (levelcolor){levelname:<8}(reset) (green){name}(reset) {message}"
        format = format.replace("(black)", self.black + self.bold)
        format = format.replace("(reset)", self.reset)
        format = format.replace("(levelcolor)", log_color)
        format = format.replace("(green)", self.green + self.bold)
        formatter = logging.Formatter(format, "%Y-%m-%d %H:%M:%S", style="{")
        return formatter.format(record)


logger = logging.getLogger("discord_bot")
logger.setLevel(logging.INFO)

# Console handler
console_handler = logging.StreamHandler()
console_handler.setFormatter(LoggingFormatter())
# File handler
file_handler = logging.FileHandler(filename="discord.log", encoding="utf-8", mode="w")
file_handler_formatter = logging.Formatter(
    "[{asctime}] [{levelname:<8}] {name}: {message}", "%Y-%m-%d %H:%M:%S", style="{"
)
file_handler.setFormatter(file_handler_formatter)

# Add the handlers
logger.addHandler(console_handler)
logger.addHandler(file_handler)


class DiscordBot(commands.Bot):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned_or(config["prefix"]),
            intents=intents,
            help_command=None,
            # Texts like song titles must not ping anyone. Messages that are supposed
            # to ping pass their own allowed_mentions.
            allowed_mentions=discord.AllowedMentions(
                everyone=False, roles=False, users=False
            ),
            *args,
            **kwargs
        )
        """
        This creates custom bot variables so that we can access these variables in cogs more easily.

        For example, The config is available using the following code:
        - self.config # In this class
        - bot.config # In this file
        - self.bot.config # In cogs
        """
        self.logger = logger
        self.config = config
        self.database = None

    async def init_db(self) -> None:
        """
        Opens the database. The cogs rely on it, so this has to run before they load.
        """
        try:
            self.database = await DatabaseManager.open(DATABASE_PATH)
        except Exception as e:
            self.logger.error(
                f"Could not open the database {DATABASE_PATH}: {type(e).__name__}: {e}. "
                "Using a temporary one, ALL CHANGES ARE LOST ON RESTART."
            )
            self.database = await DatabaseManager.open(":memory:")

    async def close(self) -> None:
        await super().close()
        if self.database is not None:
            await self.database.close()

    async def load_cogs(self) -> None:
        """
        The code in this function is executed whenever the bot will start.
        """
        for file in os.listdir(f"{os.path.realpath(os.path.dirname(__file__))}/cogs"):
            if file.endswith(".py"):
                extension = file[:-3]
                try:
                    await self.load_extension(f"cogs.{extension}")
                    self.logger.info(f"Loaded extension '{extension}'")
                except Exception as e:
                    exception = f"{type(e).__name__}: {e}"
                    self.logger.error(
                        f"Failed to load extension {extension}\n{exception}"
                    )

    @tasks.loop(minutes=1.0)
    async def status_task(self) -> None:
        """
        Setup the game status task of the bot.
        """
        statuses = ["with Klopfer-Teilnehmer!"]
        await self.change_presence(activity=discord.Game(random.choice(statuses)))

    @status_task.before_loop
    async def before_status_task(self) -> None:
        """
        Before starting the status changing task, we make sure the bot is ready
        """
        await self.wait_until_ready()

    async def setup_hook(self) -> None:
        """
        This will just be executed when the bot starts the first time.
        """
        self.logger.info(f"Logged in as {self.user.name}")
        self.logger.info(f"discord.py API version: {discord.__version__}")
        self.logger.info(f"Python version: {platform.python_version()}")
        self.logger.info(
            f"Running on: {platform.system()} {platform.release()} ({os.name})"
        )
        self.logger.info("-------------------")
        await self.init_db()
        await self.load_cogs()
        self.status_task.start()
        await self.did_you_klopf()
        self.check_time.start()

    async def on_message(self, message: discord.Message) -> None:
        """
        The code in this event is executed every time someone sends a message, with or without the prefix

        :param message: The message that was sent.
        """
        if message.author == self.user or message.author.bot:
            return
        await self.process_commands(message)

    async def on_command_completion(self, context: Context) -> None:
        """
        The code in this event is executed every time a normal command has been *successfully* executed.

        :param context: The context of the command that has been executed.
        """
        full_command_name = context.command.qualified_name
        split = full_command_name.split(" ")
        executed_command = str(split[0])
        if context.guild is not None:
            self.logger.info(
                f"Executed {executed_command} command in {context.guild.name} (ID: {context.guild.id}) by {context.author} (ID: {context.author.id})"
            )
        else:
            self.logger.info(
                f"Executed {executed_command} command by {context.author} (ID: {context.author.id}) in DMs"
            )

    async def on_command_error(self, context: Context, error) -> None:
        """
        The code in this event is executed every time a normal valid command catches an error.

        :param context: The context of the normal command that failed executing.
        :param error: The error that has been faced.
        """
        if isinstance(error, commands.CommandOnCooldown):
            minutes, seconds = divmod(error.retry_after, 60)
            hours, minutes = divmod(minutes, 60)
            hours = hours % 24
            embed = discord.Embed(
                description=f"**Please slow down** - You can use this command again in {f'{round(hours)} hours' if round(hours) > 0 else ''} {f'{round(minutes)} minutes' if round(minutes) > 0 else ''} {f'{round(seconds)} seconds' if round(seconds) > 0 else ''}.",
                color=0xE02B2B,
            )
            await context.send(embed=embed)
        elif isinstance(error, commands.NotOwner):
            embed = discord.Embed(
                description="You are not the owner of the bot!", color=0xE02B2B
            )
            await context.send(embed=embed)
            if context.guild:
                self.logger.warning(
                    f"{context.author} (ID: {context.author.id}) tried to execute an owner only command in the guild {context.guild.name} (ID: {context.guild.id}), but the user is not an owner of the bot."
                )
            else:
                self.logger.warning(
                    f"{context.author} (ID: {context.author.id}) tried to execute an owner only command in the bot's DMs, but the user is not an owner of the bot."
                )
        elif isinstance(error, commands.MissingPermissions):
            embed = discord.Embed(
                description="You are missing the permission(s) `"
                + ", ".join(error.missing_permissions)
                + "` to execute this command!",
                color=0xE02B2B,
            )
            await context.send(embed=embed)
        elif isinstance(error, commands.BotMissingPermissions):
            embed = discord.Embed(
                description="I am missing the permission(s) `"
                + ", ".join(error.missing_permissions)
                + "` to fully perform this command!",
                color=0xE02B2B,
            )
            await context.send(embed=embed)
        elif isinstance(error, commands.MissingRequiredArgument):
            embed = discord.Embed(
                title="Error!",
                # We need to capitalize because the command arguments have no capital letter in the code and they are the first word in the error message.
                description=str(error).capitalize(),
                color=0xE02B2B,
            )
            await context.send(embed=embed)
        else:
            raise error

    @tasks.loop(time=EVERY_MINUTE)
    async def send_periodic_message(self):
        now = discord.utils.utcnow() + WAKE_UP_TOLERANCE
        channels = await self.database.get_id_setting_by_guild("klopf_channel")
        for guild_id, channel_id in channels.items():
            settings = await self.database.get_settings(guild_id)
            local = local_now(settings, now)
            if (local.hour, local.minute) not in PERIODIC_MESSAGE_TIMES:
                continue
            channel = self.get_channel(channel_id)
            if channel is None:
                self.logger.warning(
                    f"Klopf channel {channel_id} of server {guild_id} not found"
                )
                continue
            embed = discord.Embed(description=render_message(settings, "klopf_message"))
            try:
                await channel.send(embed=embed)
            except discord.HTTPException as e:
                self.logger.warning(
                    f"Could not send the klopf reminder to channel {channel_id}: {e}"
                )

    async def did_you_klopf(self):
        self.send_periodic_message.start()

    @tasks.loop(time=EVERY_MINUTE)
    async def check_time(self):
        """
        Takes the "klopfed correctly" role away again in every server that uses it.
        """
        now = discord.utils.utcnow() + WAKE_UP_TOLERANCE
        roles = await self.database.get_id_setting_by_guild("klopf_done_role")
        for guild_id, role_id in roles.items():
            local = local_now(await self.database.get_settings(guild_id), now)
            if (local.hour, local.minute) not in CHECK_TIMES:
                continue
            guild = self.get_guild(guild_id)
            role = guild.get_role(role_id) if guild else None
            if role is None:
                self.logger.warning(
                    f"Klopf done role {role_id} of server {guild_id} not found"
                )
                continue

            for member in guild.members:
                if role in member.roles:
                    try:
                        await member.remove_roles(role)
                    except discord.HTTPException as e:
                        self.logger.warning(
                            f"Failed to remove role {role.name} from {member.name}: {e}"
                        )


# Run the client with your Discord bot token
load_dotenv()

bot = DiscordBot()

@bot.event
async def on_message(message):
    # Other bots are ignored too, otherwise two bots could answer each other forever
    if message.author == bot.user or message.author.bot:
        return

    if "crazy" in message.content.lower():
        await message.reply(
            "Crazy? I Was Crazy Once. They Locked Me In A Room. A Rubber Room. A Rubber Room With Rats. And Rats Make Me Crazy.")

    await bot.process_commands(message)

async def send_member_message(guild, settings, key, member_text):
    """Sends the join or leave message to the welcome channel of a server."""
    channel = guild.system_channel
    if "welcome_channel" in settings:
        channel = guild.get_channel(int(settings["welcome_channel"])) or channel
    if channel is None:
        bot.logger.warning(f"No welcome or system channel found for {guild.name}")
        return
    try:
        await channel.send(
            render_message(settings, key, member_text),
            allowed_mentions=MEMBER_MENTIONS,
        )
    except discord.HTTPException as e:
        bot.logger.warning(f"Could not send the {key} in {guild.name}: {e}")

@bot.event
async def on_member_join(member):
    guild = member.guild
    bot.logger.info(f'{member} has joined the server {guild.name}')
    settings = await bot.database.get_settings(guild.id)
    await send_member_message(guild, settings, "welcome_message", member.mention)

    if "join_role" not in settings:
        return
    role = guild.get_role(int(settings["join_role"]))
    if role is None:
        bot.logger.warning(f"The join role of {guild.name} doesn't exist anymore")
        return
    try:
        await member.add_roles(role)
        bot.logger.info(f"{member} has been given the role {role}")
    except discord.HTTPException as e:
        bot.logger.warning(f"Could not give {member} the role {role}: {e}")

@bot.event
async def on_member_remove(member):
    guild = member.guild
    bot.logger.info(f'{member.name} has left the server {guild.name}')
    settings = await bot.database.get_settings(guild.id)
    await send_member_message(guild, settings, "leave_message", member.name)

if __name__ == "__main__":
    bot.run(os.getenv("TOKEN"))
