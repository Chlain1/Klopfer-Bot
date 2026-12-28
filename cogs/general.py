"""
Copyright © Krypton 2019-Present - https://github.com/kkrypt0nn (https://krypton.ninja)
Description:
🐍 A simple template to start to code your own and personalized Discord bot in Python

Version: 6.5.0
"""

import platform
import random

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context


class General(commands.Cog, name="general"):
    def __init__(self, bot) -> None:
        self.bot = bot
        self.context_menu_user = app_commands.ContextMenu(
            name="Grab ID", callback=self.grab_id
        )
        self.bot.tree.add_command(self.context_menu_user)
        self.context_menu_message = app_commands.ContextMenu(
            name="Remove spoilers", callback=self.remove_spoilers
        )
        self.bot.tree.add_command(self.context_menu_message)

    # Message context menu command
    async def remove_spoilers(
            self, interaction: discord.Interaction, message: discord.Message
    ) -> None:
        """
        Removes the spoilers from the message. This command requires the MESSAGE_CONTENT intent to work properly.

        :param interaction: The application command interaction.
        :param message: The message that is being interacted with.
        """
        spoiler_attachment = None
        for attachment in message.attachments:
            if attachment.is_spoiler():
                spoiler_attachment = attachment
                break
        embed = discord.Embed(
            title="Message without spoilers",
            description=message.content.replace("||", ""),
            color=0xBEBEFE,
        )
        if spoiler_attachment is not None:
            embed.set_image(url=attachment.url)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # User context menu command
    async def grab_id(
            self, interaction: discord.Interaction, user: discord.User
    ) -> None:
        """
        Grabs the ID of the user.

        :param interaction: The application command interaction.
        :param user: The user that is being interacted with.
        """
        embed = discord.Embed(
            description=f"The ID of {user.mention} is `{user.id}`.",
            color=0xBEBEFE,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.hybrid_command(
        name="help", description="List all commands the bot has loaded."
    )
    async def help(self, context: Context) -> None:
        prefix = self.bot.config["prefix"]
        embed = discord.Embed(
            title="Help", description="List of available commands:", color=0xBEBEFE
        )
        for i in self.bot.cogs:
            if i == "owner" and not (await self.bot.is_owner(context.author)):
                continue
            cog = self.bot.get_cog(i.lower())
            if cog is None:
                print(f"No cog found with name {i.lower()}")
                continue
            bot_commands = cog.get_commands()
            data = []
            for command in bot_commands:
                description = command.description.partition("\n")[0]
                data.append(f"{prefix}{command.name} - {description}")
            help_text = "\n".join(data)
            embed.add_field(
                name=i.capitalize(), value=f"```{help_text}```", inline=False
            )
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="botinfo",
        description="Get some useful (or not) information about the bot.",
    )
    async def botinfo(self, context: Context) -> None:
        """
        Get some useful (or not) information about the bot.

        :param context: The hybrid command context.
        """
        embed = discord.Embed(
            description="Renewed Klopfer Bot",
            color=0xBEBEFE,
        )
        embed.set_author(name="Bot Information")
        embed.add_field(name="Owner:", value="Chlain", inline=True)
        embed.add_field(
            name="Python Version:", value=f"{platform.python_version()}", inline=True
        )
        embed.add_field(
            name="Prefix:",
            value=f"/ (Slash Commands) or {self.bot.config['prefix']} for normal commands",
            inline=False,
        )
        embed.set_footer(text=f"Requested by {context.author}")
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="serverinfo",
        description="Get some useful (or not) information about the server.",
    )
    async def serverinfo(self, context: Context) -> None:
        """
        Get some useful (or not) information about the server.

        :param context: The hybrid command context.
        """
        roles = [role.name for role in context.guild.roles]
        num_roles = len(roles)
        if num_roles > 50:
            roles = roles[:50]
            roles.append(f">>>> Displaying [50/{num_roles}] Roles")
        roles = ", ".join(roles)

        embed = discord.Embed(
            title="**Server Name:**", description=f"{context.guild}", color=0xBEBEFE
        )
        if context.guild.icon is not None:
            embed.set_thumbnail(url=context.guild.icon.url)
        embed.add_field(name="Server ID", value=context.guild.id)
        embed.add_field(name="Member Count", value=context.guild.member_count)
        embed.add_field(
            name="Text/Voice Channels", value=f"{len(context.guild.channels)}"
        )
        embed.add_field(name=f"Roles ({len(context.guild.roles)})", value=roles)
        embed.set_footer(text=f"Created at: {context.guild.created_at}")
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="ping",
        description="Check if the bot is alive.",
    )
    async def ping(self, context: Context) -> None:
        """
        Check if the bot is alive.

        :param context: The hybrid command context.
        """
        embed = discord.Embed(
            title="🏓 Pong!",
            description=f"The bot latency is {round(self.bot.latency * 1000)}ms.",
            color=0xBEBEFE,
        )
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="8ball",
        description="Ask any question to the bot.",
    )
    @app_commands.describe(question="The question you want to ask.")
    async def eight_ball(self, context: Context, *, question: str) -> None:
        """
        Ask any question to the bot.

        :param context: The hybrid command context.
        :param question: The question that should be asked by the user.
        """
        answers = [
            "It is certain.",
            "It is decidedly so.",
            "You may rely on it.",
            "Without a doubt.",
            "Yes - definitely.",
            "As I see, yes.",
            "Most likely.",
            "Outlook good.",
            "Yes.",
            "Signs point to yes.",
            "Reply hazy, try again.",
            "Ask again later.",
            "Better not tell you now.",
            "Cannot predict now.",
            "Concentrate and ask again later.",
            "Don't count on it.",
            "My reply is no.",
            "My sources say no.",
            "Outlook not so good.",
            "Very doubtful.",
        ]
        embed = discord.Embed(
            title="**My Answer:**",
            description=f"{random.choice(answers)}",
            color=0xBEBEFE,
        )
        embed.set_footer(text=f"The question was: {question}")
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="embed",
        description="The bot will say anything you want, but within embeds.",
    )
    async def embed(self, context: Context) -> None:
        """
        The bot will say anything you want, but using embeds.

        :param context: The hybrid command context.
        """
        if context.interaction is None:
            embed = discord.Embed(
                description="❌ This command only works as a slash command: `/embed`",
                color=0xE02B2B,
            )
            return await context.send(embed=embed)

        modal = EmbedModal(self, context.guild)
        await context.interaction.response.send_modal(modal)

class EmbedModal(discord.ui.Modal, title="Create an Embed"):
    def __init__(self, cog: 'General', guild: discord.Guild):
        super().__init__()
        self.cog = cog
        self.guild = guild

    embed_title = discord.ui.TextInput(
        label="Embed Title",
        placeholder="Great Embed Title",
        required=False,
        max_length=100,
    )

    discord_channel = discord.ui.TextInput(
        label="Discord Channel ID",
        placeholder="Channel ID where Embed will be send",
        required=False,
        max_length=20,
    )

    text = discord.ui.TextInput(
        label="Text",
        placeholder="Great Embed Text",
        required=True,
        max_length=2874,
    )

    color = discord.ui.TextInput(
        label="Color",
        placeholder="RGB Value of a Color, eg. E02B2B",
        required=False,
        max_length=6,
    )

    async def on_submit(self, interaction: discord.Interaction):
        channel_id = self.discord_channel.value.strip()
        if channel_id:
            try:
                channel = self.guild.get_channel(int(channel_id))
            except ValueError:
                channel = None

            if not isinstance(channel, discord.TextChannel):
                error = discord.Embed(
                    description="❌ The Discord channel ID is invalid.",
                    color=0xE02B2B,
                )
                return await interaction.response.send_message(
                    embed=error,
                    ephemeral=True,
                )
        else:
            channel = interaction.channel

        if not isinstance(channel, discord.TextChannel):
            error = discord.Embed(
                description="❌ The embed could not be sent to this channel.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(
                embed=error,
                ephemeral=True,
            )

        user_permissions = channel.permissions_for(interaction.user)
        if not user_permissions.view_channel or not user_permissions.send_messages:
            error = discord.Embed(
                description=f"❌ You are not allowed to write in {channel.mention}.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(
                embed=error,
                ephemeral=True,
            )

        bot_permissions = channel.permissions_for(self.guild.me)
        if not bot_permissions.view_channel or not bot_permissions.send_messages:
            error = discord.Embed(
                description=f"❌ I'm not allowed to write in {channel.mention}.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(
                embed=error,
                ephemeral=True,
            )

        color_value = self.color.value.strip()
        try:
            color = int(color_value, 16) if color_value else 0xBEBEFE
            if not 0 <= color <= 0xFFFFFF:
                raise ValueError
        except ValueError:
            error = discord.Embed(
                description="❌ The color must be a valid six-digit hex value.",
                color=0xE02B2B,
            )
            return await interaction.response.send_message(
                embed=error,
                ephemeral=True,
            )

        embed = discord.Embed(
            title=self.embed_title.value.strip() or None,
            description=self.text.value,
            color=color,
        )
        await channel.send(embed=embed)
        await interaction.response.send_message(
            f"✅ Embed sent to {channel.mention}.",
            ephemeral=True,
        )

        


async def setup(bot) -> None:
    await bot.add_cog(General(bot))
