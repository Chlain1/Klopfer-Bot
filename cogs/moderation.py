"""
Copyright © Krypton 2019-Present - https://github.com/kkrypt0nn (https://krypton.ninja)
Description:
🐍 A simple template to start to code your own and personalized Discord bot in Python

Version: 6.5.0
"""

import io
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context

# Discord deletes at most 100 messages per request
MAX_PURGE = 100
# Even 500 messages of the maximum length stay below Discord's upload limit
MAX_ARCHIVE = 500


class Moderation(commands.Cog, name="moderation"):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def refuse(self, context: Context, reason: str) -> None:
        await context.send(embed=discord.Embed(description=reason, color=0xE02B2B))

    @commands.hybrid_command(
        name="purge",
        description="Delete a number of messages.",
    )
    @commands.has_guild_permissions(manage_messages=True)
    @commands.bot_has_permissions(manage_messages=True)
    @app_commands.describe(amount=f"The amount of messages that should be deleted (1-{MAX_PURGE}).")
    async def purge(self, context: Context, amount: int) -> None:
        """
        Delete a number of messages.

        :param context: The hybrid command context.
        :param amount: The number of messages that should be deleted.
        """
        if not 1 <= amount <= MAX_PURGE:
            return await self.refuse(
                context, f"The amount must be between 1 and {MAX_PURGE}."
            )
        await context.send(
            "Deleting messages..."
        )  # Bit of a hacky way to make sure the bot responds to the interaction and doens't get a "Unknown Interaction" response
        purged_messages = await context.channel.purge(limit=amount + 1)
        embed = discord.Embed(
            description=f"**{context.author}** cleared **{len(purged_messages)-1}** messages!",
            color=0xBEBEFE,
        )
        await context.channel.send(embed=embed)

    @commands.hybrid_command(
        name="hackban",
        description="Bans a user without the user having to be in the server.",
    )
    @commands.has_permissions(ban_members=True)
    @commands.bot_has_permissions(ban_members=True)
    @app_commands.describe(
        user_id="The user ID that should be banned.",
        reason="The reason why the user should be banned.",
    )
    async def hackban(
        self, context: Context, user_id: str, *, reason: str = "Not specified"
    ) -> None:
        """
        Bans a user without the user having to be in the server.

        :param context: The hybrid command context.
        :param user_id: The ID of the user that should be banned.
        :param reason: The reason for the ban. Default is "Not specified".
        """
        try:
            target_id = int(user_id)
            guild = context.guild
            member = guild.get_member(target_id)
            if member is None:
                try:
                    member = await guild.fetch_member(target_id)
                except discord.NotFound:
                    pass  # Not in the server, so there are no roles to compare
            # Discord only compares the target with the bot, not with the author
            if member is not None and (
                member.id == guild.owner_id
                or (
                    context.author.id != guild.owner_id
                    and member.top_role >= context.author.top_role
                )
            ):
                return await self.refuse(
                    context, "You can only ban members below your own highest role."
                )
            await self.bot.http.ban(target_id, guild.id, reason=reason)
            user = self.bot.get_user(target_id) or await self.bot.fetch_user(target_id)
            embed = discord.Embed(
                description=f"**{user}** (ID: {target_id}) was banned by **{context.author}**!",
                color=0xBEBEFE,
            )
            embed.add_field(name="Reason:", value=reason)
            await context.send(embed=embed)
        except Exception:
            embed = discord.Embed(
                description="An error occurred while trying to ban the user. Make sure ID is an existing ID that belongs to a user.",
                color=0xE02B2B,
            )
            await context.send(embed=embed)

    @commands.hybrid_command(
        name="archive",
        description="Archives in a text file the last messages with a chosen limit of messages.",
    )
    @commands.has_permissions(manage_messages=True)
    @app_commands.describe(
        limit=f"The limit of messages that should be archived (1-{MAX_ARCHIVE}).",
    )
    async def archive(self, context: Context, limit: int = 10) -> None:
        """
        Archives in a text file the last messages with a chosen limit of messages. This command requires the MESSAGE_CONTENT intent to work properly.

        :param limit: The limit of messages that should be archived. Default is 10.
        """
        if not 1 <= limit <= MAX_ARCHIVE:
            return await self.refuse(
                context, f"The limit must be between 1 and {MAX_ARCHIVE}."
            )
        await context.defer()  # Loading many messages can take more than 3 seconds
        lines = [
            f'Archived messages from: #{context.channel} ({context.channel.id}) in the guild "{context.guild}" ({context.guild.id}) at {datetime.now().strftime("%d.%m.%Y %H:%M:%S")}\n'
        ]
        async for message in context.channel.history(
            limit=limit, before=context.message
        ):
            attachments = [attachment.url for attachment in message.attachments]
            attachments_text = (
                f"[Attached File{'s' if len(attachments) >= 2 else ''}: {', '.join(attachments)}]"
                if attachments
                else ""
            )
            lines.append(
                f"{message.created_at.strftime('%d.%m.%Y %H:%M:%S')} {message.author} {message.id}: {message.clean_content} {attachments_text}\n"
            )
        # Never written to disk: the content is up to the users, and a file could be
        # picked up by another program.
        content = io.BytesIO("".join(lines).encode("utf-8"))
        await context.send(
            file=discord.File(content, filename=f"{context.channel.id}.log")
        )


async def setup(bot) -> None:
    await bot.add_cog(Moderation(bot))
