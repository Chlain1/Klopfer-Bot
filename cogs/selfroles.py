import discord
from discord.ext import commands
from discord.ext.commands import Context

from cogs.settings import role_problem

# Discord allows at most this many different reactions on a message
MAX_REACTIONS = 20
SETUP_TIMEOUT = 300


def emoji_key(emoji: discord.PartialEmoji) -> str:
    """Returns how an emoji is stored in the database."""
    return str(emoji.id or emoji.name)


class Selfroles(commands.Cog, name="selfroles"):
    def __init__(self, bot):
        self.bot = bot

    @commands.hybrid_command(
        name="print_roles",
        description="This prints all the roles that can be selected",
    )
    async def print_roles(self, context: Context):
        if not context.guild:
            return await context.send("Use this in a server.")
        role_ids = await self.bot.database.get_self_roles(context.guild.id)
        if not role_ids:
            return await context.send("No self-assignable roles configured yet.")

        embed = discord.Embed(title="Roles:", colour=0xFF00DC)
        for role_id in role_ids:
            role = context.guild.get_role(role_id)
            if role:
                embed.add_field(
                    name=role.name,
                    value=f"<@&{role.id}>",
                    inline=False,
                )
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="add_role",
        description="Open a dropdown to pick roles that should be self-assignable",
    )
    @commands.has_guild_permissions(manage_roles=True)
    @commands.bot_has_permissions(manage_roles=True)
    async def add_roles(self, context: Context, role: discord.Role | None = None):
        if not context.guild:
            return await context.send("Use this in a server.")

        # Optional: allow adding one role directly via argument
        if role is not None:
            problem = role_problem(context.guild, context.author, role)
            if problem:
                return await context.send(problem)
            await self.bot.database.add_self_role(context.guild.id, role.id)
            return await context.send(f"Added {role.mention} as self-assignable.")

        embed = discord.Embed(
            title="Role Selector",
            description="Select the roles that should be Self-Roles",
            colour=0xFF00DC,
        )
        view = RoleView(context, self, mode="admin")
        if not view.select.options:
            return await context.send(
                "No assignable roles found (excludes @everyone, managed roles, and roles that aren't below both my and your top role)."
            )
        await context.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="get_role",
        description="Opens a dropdown to pick the roles you can assign yourself",
    )
    @commands.bot_has_guild_permissions(manage_roles=True)
    async def get_role(self, context: Context):
        if not context.guild:
            return await context.send("Use this in a server.")

        role_ids = await self.bot.database.get_self_roles(context.guild.id)

        if not role_ids:
            return await context.send("No self-assignable roles configured yet.")
        
        embed = discord.Embed(
            title="Self Role Selection",
            description="Choose which roles you want to assign/remove from yourself",
            colour=0xFF00DC,
        )
        view = RoleView(context, self, mode="user", role_ids=role_ids)
        
        if not view.select.options:
            return await context.send("No valid self-assignable roles found.")
        
        await context.send(embed=embed, view=view)

    @commands.hybrid_command(
        name="reaction_roles",
        description="Post a message here that gives everyone who reacts to it a role",
    )
    @commands.guild_only()
    @commands.has_guild_permissions(manage_roles=True)
    @commands.bot_has_guild_permissions(manage_roles=True)
    @commands.bot_has_permissions(
        view_channel=True,
        send_messages=True,
        embed_links=True,
        add_reactions=True,
        read_message_history=True,
    )
    async def reaction_roles(
        self,
        context: Context,
        *,
        text: commands.Range[str, 1, 1000] = "React to get a role:",
    ):
        """
        :param text: The text above the list of roles.
        """
        view = ReactionRoleView(context.author)
        sent = await context.send(
            embed=self.setup_embed("Which roles should be available?"), view=view
        )
        # Slash command responses can only be edited for 15 minutes, normal messages forever
        setup = context.channel.get_partial_message(sent.id)

        try:
            await view.wait()
            choices = await self.ask_emojis(context, setup, view.roles)
            if not choices:
                return await setup.edit(
                    embed=self.setup_embed("Cancelled, that took too long."), view=None
                )
            await setup.delete()
        except discord.NotFound:
            return  # Somebody deleted the setup message, which cancels the setup

        lines = [f"{emoji} {role.mention}" for emoji, role in choices]
        message = await context.channel.send(
            embed=discord.Embed(
                description="\n".join([text, "", *lines]), colour=0xFF00DC
            )
        )
        await self.bot.database.add_reaction_roles(
            message.id, {emoji_key(emoji): role.id for emoji, role in choices}
        )
        for emoji, _ in choices:
            await message.add_reaction(emoji)

    @staticmethod
    def setup_embed(description: str) -> discord.Embed:
        return discord.Embed(
            title="Reaction Role Setup", description=description, colour=0xFF00DC
        )

    async def ask_emojis(
        self,
        context: Context,
        setup: discord.PartialMessage,
        roles: list[discord.Role],
    ) -> list[tuple[discord.PartialEmoji, discord.Role]] | None:
        """
        Asks the author to react to the setup message once for every role.

        :return: The emoji of every role, or None if the author took too long.
        """

        def is_answer(payload: discord.RawReactionActionEvent) -> bool:
            return (
                payload.message_id == setup.id and payload.user_id == context.author.id
            )

        choices = []
        for role in roles:
            hint = ""
            while True:
                question = (
                    f"({len(choices) + 1}/{len(roles)}) React to this message with the "
                    f"emoji for {role.mention}."
                )
                await setup.edit(embed=self.setup_embed(hint + question), view=None)
                try:
                    payload = await self.bot.wait_for(
                        "raw_reaction_add", check=is_answer, timeout=SETUP_TIMEOUT
                    )
                except TimeoutError:
                    return None

                emoji = payload.emoji
                if emoji_key(emoji) in [emoji_key(used) for used, _ in choices]:
                    hint = f"{emoji} is already taken, please choose another one.\n\n"
                    continue
                try:
                    # Fails for custom emojis of servers the bot isn't in
                    await setup.add_reaction(emoji)
                except discord.NotFound:
                    raise
                except discord.HTTPException:
                    hint = "I can't use that emoji, please choose another one.\n\n"
                    continue
                choices.append((emoji, role))
                break
        return choices

    async def update_reaction_role(
        self, payload: discord.RawReactionActionEvent, add: bool
    ) -> None:
        """Gives or takes the role behind a reaction, if there is one."""
        if payload.guild_id is None or payload.user_id == self.bot.user.id:
            return
        role_id = await self.bot.database.get_reaction_role(
            payload.message_id, emoji_key(payload.emoji)
        )
        guild = self.bot.get_guild(payload.guild_id)
        if role_id is None or guild is None:
            return
        role = guild.get_role(role_id)
        # payload.member is only set when a reaction was added
        member = payload.member or guild.get_member(payload.user_id)
        if role is None or member is None or member.bot:
            return
        try:
            if add:
                await member.add_roles(role, reason="Reaction role")
            else:
                await member.remove_roles(role, reason="Reaction role")
        except discord.HTTPException as e:
            self.bot.logger.warning(
                f"Could not update reaction role {role.name} of {member.name}: {e}"
            )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        await self.update_reaction_role(payload, add=True)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        await self.update_reaction_role(payload, add=False)

    @commands.Cog.listener()
    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        await self.bot.database.remove_reaction_roles(payload.message_id)

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(
        self, payload: discord.RawBulkMessageDeleteEvent
    ):
        for message_id in payload.message_ids:
            await self.bot.database.remove_reaction_roles(message_id)


class ReactionRoleView(discord.ui.View):
    """Lets the author choose the roles of a reaction role message."""

    def __init__(self, author: discord.Member):
        super().__init__(timeout=SETUP_TIMEOUT)
        self.author = author
        self.roles: list[discord.Role] = []

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="Choose the role(s)",
        max_values=MAX_REACTIONS,
    )
    async def select(
        self, interaction: discord.Interaction, select: discord.ui.RoleSelect
    ):
        if interaction.user.id != self.author.id:
            return await interaction.response.send_message(
                "Not your menu.", ephemeral=True
            )
        # Checked again, the menu stays open for minutes
        if not interaction.permissions.manage_roles:
            return await interaction.response.send_message(
                "You are not allowed to do that.", ephemeral=True
            )
        problems = []
        for role in select.values:
            problem = role_problem(interaction.guild, interaction.user, role)
            if problem:
                problems.append(f"{role.mention}: {problem}")
        if problems:
            return await interaction.response.send_message(
                "\n".join(problems), ephemeral=True
            )
        self.roles = list(select.values)
        await interaction.response.defer()
        self.stop()


class RoleView(discord.ui.View):
    def __init__(self, ctx: Context, cog: Selfroles, mode: str = "admin", role_ids: list[int] | None = None):
        super().__init__(timeout=300)
        self.ctx = ctx
        self.cog = cog
        self.mode = mode
        self.select = RoleSelect(ctx, cog, mode, role_ids)
        self.add_item(self.select)

    async def on_timeout(self):
        for item in self.children:
            item.disabled = True


class RoleSelect(discord.ui.Select):
    def __init__(self, ctx: Context, cog: Selfroles, mode: str = "admin", role_ids: list[int] | None = None):
        self.ctx = ctx
        self.cog = cog
        self.mode = mode

        guild = ctx.guild
        
        if mode == "admin":
            # Admin mode: show all roles the author may hand out
            roles = [r for r in guild.roles if role_problem(guild, ctx.author, r) is None]
            roles = sorted(roles, key=lambda r: r.position, reverse=True)[:25]
            options = [
                discord.SelectOption(label=r.name[:100], value=str(r.id))
                for r in roles
            ]
            placeholder = "Choose role(s) for Self Roles"
        else:
            # User mode: show only self-assignable roles from the database
            options = []
            for role_id in role_ids or []:
                role = guild.get_role(role_id)
                if role:
                    options.append(
                        discord.SelectOption(
                            label=role.name[:100],
                            value=str(role.id),
                            description=f"Toggle {role.name}"
                        )
                    )
            options = options[:25]
            placeholder = "Choose role(s) to toggle"

        super().__init__(
            placeholder=placeholder,
            min_values=1 if options else 0,
            max_values=min(len(options), 25) if options else 1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction):
        if self.mode == "admin":
            # Admin mode: add roles to the database
            if interaction.user.id != self.ctx.author.id:
                return await interaction.response.send_message("Not your menu.", ephemeral=True)

            # Checked again, the menu stays open for minutes
            if not interaction.permissions.manage_roles:
                return await interaction.response.send_message("You are not allowed to do that.", ephemeral=True)

            names = []
            for rid in self.values:
                r = interaction.guild.get_role(int(rid))
                if r is None or role_problem(interaction.guild, interaction.user, r):
                    continue
                await self.cog.bot.database.add_self_role(interaction.guild.id, r.id)
                names.append(r.name)

            await interaction.response.send_message(
                f"Added as self-assignable: {', '.join(names)}" if names else "No roles added.",
                ephemeral=True,
            )
        else:
            # User mode: toggle roles on member
            member = interaction.guild.get_member(interaction.user.id)
            if not member:
                return await interaction.response.send_message(
                    "Could not find you in this server.", ephemeral=True
                )

            added = []
            removed = []
            
            for role_id in self.values:
                role = interaction.guild.get_role(int(role_id))
                if not role:
                    continue
                
                if role in member.roles:
                    try:
                        await member.remove_roles(role)
                        removed.append(role.name)
                    except discord.Forbidden:
                        pass
                else:
                    try:
                        await member.add_roles(role)
                        added.append(role.name)
                    except discord.Forbidden:
                        pass

            response_parts = []
            if added:
                response_parts.append(f"✅ Added: {', '.join(added)}")
            if removed:
                response_parts.append(f"❌ Removed: {', '.join(removed)}")
            
            message = "\n".join(response_parts) if response_parts else "No changes made."
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(Selfroles(bot))
