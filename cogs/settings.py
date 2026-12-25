from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context

from guild_settings import CHANNEL_SETTINGS, MESSAGE_SETTINGS, ROLE_SETTINGS

RoleSetting = Literal[tuple(ROLE_SETTINGS)]
ChannelSetting = Literal[tuple(CHANNEL_SETTINGS)]
MessageSetting = Literal[tuple(MESSAGE_SETTINGS)]


def role_problem(
    guild: discord.Guild, author: discord.Member, role: discord.Role
) -> str | None:
    """
    Returns why the author can't let the bot hand out a role, or None if they can.

    The bot hands these roles out, so without the check of the author's own top role
    the bot could be used to obtain roles the author has no power over.
    """
    if role.is_default() or role.managed:
        return "This role can't be given to members."
    if role >= guild.me.top_role:
        return "This role is above my highest role, so I can't manage it."
    if author.id != guild.owner_id and role >= author.top_role:
        return "This role is not below your own highest role."
    return None


class Settings(commands.Cog, name="settings"):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def save(
        self, context: Context, key: str, value: str | None, shown: str
    ) -> None:
        await self.bot.database.set_setting(context.guild.id, key, value)
        await context.send(
            embed=discord.Embed(
                description=(
                    f"`{key}` has been reset."
                    if value is None
                    else f"`{key}` is now {shown}"
                ),
                color=0xBEBEFE,
            )
        )

    async def refuse(self, context: Context, reason: str) -> None:
        await context.send(embed=discord.Embed(description=reason, color=0xE02B2B))

    @commands.hybrid_group(
        name="settings",
        description="Show or change the settings of this server.",
        fallback="show",
        invoke_without_command=True,
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    async def settings(self, context: Context) -> None:
        """
        Show the settings of this server.

        :param context: The hybrid command context.
        """
        current = await self.bot.database.get_settings(context.guild.id)
        embed = discord.Embed(
            title="Settings",
            description="Change them with `/settings role`, `/settings channel` and "
            "`/settings message`. Leave out the value to reset a setting.",
            color=0xBEBEFE,
        )
        for key, description in ROLE_SETTINGS.items():
            value = f"<@&{current[key]}>" if key in current else "*not set*"
            embed.add_field(name=key, value=f"{description}\n{value}", inline=False)
        for key, description in CHANNEL_SETTINGS.items():
            value = f"<#{current[key]}>" if key in current else "*not set*"
            embed.add_field(name=key, value=f"{description}\n{value}", inline=False)
        for key, default in MESSAGE_SETTINGS.items():
            embed.add_field(name=key, value=current.get(key, default), inline=False)
        await context.send(embed=embed)

    @settings.command(name="role", description="Set or reset a role of this server.")
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True, manage_roles=True)
    @app_commands.describe(
        setting="What the role is used for.",
        role="The role to use. Leave empty to reset.",
    )
    async def set_role(
        self,
        context: Context,
        setting: RoleSetting,
        role: discord.Role | None = None,
    ) -> None:
        """
        Set or reset a role of this server.

        :param context: The hybrid command context.
        :param setting: One of ROLE_SETTINGS.
        :param role: The new role, or None to reset the setting.
        """
        if role is None:
            return await self.save(context, setting, None, "")
        problem = role_problem(context.guild, context.author, role)
        if problem:
            return await self.refuse(context, problem)
        await self.save(context, setting, str(role.id), role.mention)

    @settings.command(
        name="channel", description="Set or reset a channel of this server."
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(
        setting="What the channel is used for.",
        channel="The channel to use. Leave empty to reset.",
    )
    async def set_channel(
        self,
        context: Context,
        setting: ChannelSetting,
        channel: discord.TextChannel | None = None,
    ) -> None:
        """
        Set or reset a channel of this server.

        :param context: The hybrid command context.
        :param setting: One of CHANNEL_SETTINGS.
        :param channel: The new channel, or None to reset the setting.
        """
        if channel is None:
            return await self.save(context, setting, None, "")
        permissions = channel.permissions_for(context.guild.me)
        if not (permissions.view_channel and permissions.send_messages):
            return await self.refuse(
                context, f"I'm not allowed to write in {channel.mention}."
            )
        await self.save(context, setting, str(channel.id), channel.mention)

    @settings.command(
        name="message", description="Set or reset a message of this server."
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @app_commands.describe(
        setting="Which message to change.",
        text="The new text, {member} is replaced with the member. Leave empty to reset.",
    )
    async def set_message(
        self,
        context: Context,
        setting: MessageSetting,
        *,
        text: commands.Range[str, 1, 1000] | None = None,
    ) -> None:
        """
        Set or reset a message of this server.

        :param context: The hybrid command context.
        :param setting: One of MESSAGE_SETTINGS.
        :param text: The new text, or None to reset the setting.
        """
        await self.save(context, setting, text, f"\n{text}")


async def setup(bot) -> None:
    await bot.add_cog(Settings(bot))
