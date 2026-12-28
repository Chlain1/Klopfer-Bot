import unittest
from functools import total_ordering
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from cogs.selfroles import ReactionRoleView, RoleView, Selfroles
from tests.helpers import (
    DummyContext,
    DummyGuild,
    DummyInteraction,
    DummyMember,
    DummyRole,
    open_database,
)


@total_ordering
class PositionedRole(DummyRole):
    def __init__(self, role_id, name, position, managed=False):
        super().__init__(role_id=role_id, name=name)
        self.position = position
        self.managed = managed
        self.mention = f"<@&{role_id}>"

    def is_default(self):
        return self.position == 0

    def __eq__(self, other):
        return self.id == other.id

    def __lt__(self, other):
        return self.position < other.position


class TestSelfrolesCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.cog = Selfroles(SimpleNamespace(database=self.database))
        self.roles = [PositionedRole(5, "a", 1), PositionedRole(6, "b", 2)]
        self.member = DummyMember(user_id=1, roles=[self.roles[1]])
        self.guild = DummyGuild(1, roles=self.roles, members=[self.member])
        self.member.top_role = PositionedRole(7, "mod", 5)
        self.guild.owner_id = 1000
        self.guild.me = SimpleNamespace(top_role=PositionedRole(8, "bot", 10))
        self.context = DummyContext(guild=self.guild, author=self.member)

    async def test_empty(self):
        for command in (self.cog.print_roles, self.cog.get_role):
            await command.callback(self.cog, self.context)
            self.assertIn("No self-assignable", self.context.send.call_args.args[0])

    async def test_add_and_toggle(self):
        for role in (*self.roles, self.roles[0]):
            await self.cog.add_roles.callback(self.cog, self.context, role)
        self.assertEqual(await self.database.get_self_roles(1), [5, 6])
        self.assertEqual(await self.database.get_self_roles(2), [])

        await self.cog.print_roles.callback(self.cog, self.context)
        embed = self.context.send.call_args.kwargs["embed"]
        self.assertEqual([field.name for field in embed.fields], ["a", "b"])

        await self.cog.get_role.callback(self.cog, self.context)
        view = self.context.send.call_args.kwargs["view"]
        view.select._values = ["5", "6"]
        interaction = DummyInteraction(user=self.member)
        interaction.guild = self.guild
        await view.select.callback(interaction)
        self.member.add_roles.assert_awaited_once_with(self.roles[0])
        self.member.remove_roles.assert_awaited_once_with(self.roles[1])

    async def test_admin_menu(self):
        view = RoleView(self.context, self.cog, mode="user", role_ids=[5])
        view.select.mode = "admin"
        view.select._values = ["5"]
        interaction = DummyInteraction(user=DummyMember(user_id=2))
        interaction.permissions = SimpleNamespace(manage_roles=True)
        interaction.guild = self.guild
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_self_roles(1), [])
        interaction.user = self.member
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_self_roles(1), [5])

    async def test_refuses_roles_not_below_author(self):
        admin = PositionedRole(9, "admin", 7)
        self.guild.roles.append(admin)
        await self.cog.add_roles.callback(self.cog, self.context, admin)
        self.assertEqual(await self.database.get_self_roles(1), [])

        view = RoleView(self.context, self.cog)
        self.assertEqual([o.value for o in view.select.options], ["6", "5"])

        # The hierarchy or the permissions changed while the menu was open
        interaction = DummyInteraction(user=self.member)
        interaction.guild = self.guild
        interaction.permissions = SimpleNamespace(manage_roles=True)
        view.select._values = ["9"]
        await view.select.callback(interaction)
        interaction.permissions.manage_roles = False
        view.select._values = ["5"]
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_self_roles(1), [])

        self.member.id = self.guild.owner_id
        await self.cog.add_roles.callback(self.cog, self.context, admin)
        self.assertEqual(await self.database.get_self_roles(1), [9])


class TestReactionRoles(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.roles = [PositionedRole(5, "a", 1), PositionedRole(6, "b", 2)]
        self.member = DummyMember(user_id=1)
        self.member.bot = False
        self.member.top_role = PositionedRole(7, "mod", 5)
        self.guild = DummyGuild(1, roles=self.roles, members=[self.member])
        self.guild.owner_id = 1000
        self.guild.me = SimpleNamespace(top_role=PositionedRole(8, "bot", 10))
        self.bot = SimpleNamespace(
            database=self.database,
            user=SimpleNamespace(id=99),
            get_guild=lambda guild_id: self.guild,
            wait_for=AsyncMock(),
            logger=MagicMock(),
        )
        self.cog = Selfroles(self.bot)
        self.context = DummyContext(guild=self.guild, author=self.member)
        self.context.send.return_value = SimpleNamespace(id=50)
        self.setup = SimpleNamespace(
            id=50, edit=AsyncMock(), delete=AsyncMock(), add_reaction=AsyncMock()
        )
        self.context.channel.get_partial_message = lambda message_id: self.setup
        self.message = SimpleNamespace(id=60, add_reaction=AsyncMock())
        self.context.channel.send.return_value = self.message

    def payload(self, emoji, message_id=60, user_id=1, member=None):
        return SimpleNamespace(
            guild_id=1,
            message_id=message_id,
            user_id=user_id,
            member=member,
            emoji=emoji,
        )

    async def run_command(self, roles):
        async def wait(view):
            view.roles = roles

        with patch.object(ReactionRoleView, "wait", wait):
            await self.cog.reaction_roles.callback(self.cog, self.context, text="Hi")

    async def test_setup(self):
        thumb = discord.PartialEmoji(name="👍")
        foreign = discord.PartialEmoji(name="foreign", id=122)
        custom = discord.PartialEmoji(name="custom", id=123)
        self.bot.wait_for.side_effect = [
            self.payload(emoji) for emoji in (thumb, thumb, foreign, custom)
        ]
        error = discord.HTTPException(MagicMock(status=400), "Unknown Emoji")
        self.setup.add_reaction.side_effect = [None, error, None]
        await self.run_command(self.roles)

        hints = [c.kwargs["embed"].description for c in self.setup.edit.call_args_list]
        self.assertEqual(len(hints), 4)
        self.assertIn("already taken", hints[2])
        self.assertIn("can't use", hints[3])
        self.setup.delete.assert_awaited_once()
        embed = self.context.channel.send.call_args.kwargs["embed"]
        self.assertEqual(
            embed.description, "Hi\n\n👍 <@&5>\n<:custom:123> <@&6>"
        )
        self.assertEqual(
            [c.args[0] for c in self.message.add_reaction.call_args_list],
            [thumb, custom],
        )
        self.assertEqual(await self.database.get_reaction_role(60, "👍"), 5)
        self.assertEqual(await self.database.get_reaction_role(60, "123"), 6)

        # Only reactions of the author to the setup message are answers
        check = self.bot.wait_for.call_args.kwargs["check"]
        self.assertTrue(check(self.payload(thumb, message_id=50)))
        self.assertFalse(check(self.payload(thumb, message_id=51)))
        self.assertFalse(check(self.payload(thumb, message_id=50, user_id=2)))

    async def test_setup_cancelled(self):
        await self.run_command([])
        self.bot.wait_for.side_effect = TimeoutError
        await self.run_command(self.roles)
        for call in (self.setup.edit.call_args_list[0], self.setup.edit.call_args):
            self.assertIn("Cancelled", call.kwargs["embed"].description)
        self.setup.edit.side_effect = discord.NotFound(MagicMock(status=404), "")
        await self.run_command(self.roles)
        self.context.channel.send.assert_not_awaited()

    async def test_role_menu(self):
        view = ReactionRoleView(self.member)
        interaction = DummyInteraction(user=DummyMember(user_id=2))
        interaction.guild = self.guild
        interaction.permissions = SimpleNamespace(manage_roles=True)
        interaction.response.defer = AsyncMock()
        choice = SimpleNamespace(values=self.roles)
        select = ReactionRoleView.select

        await select(view, interaction, choice)
        interaction.user = self.member
        interaction.permissions.manage_roles = False
        await select(view, interaction, choice)
        interaction.permissions.manage_roles = True
        choice.values = [self.roles[0], PositionedRole(9, "admin", 7)]
        await select(view, interaction, choice)
        self.assertEqual(interaction.response.send_message.await_count, 3)
        self.assertEqual(view.roles, [])
        self.assertFalse(view.is_finished())

        choice.values = self.roles
        await select(view, interaction, choice)
        self.assertEqual(view.roles, self.roles)
        self.assertTrue(view.is_finished())

    async def test_reactions(self):
        thumb = discord.PartialEmoji(name="👍")
        await self.database.add_reaction_roles(60, {"👍": 5, "123": 6})
        await self.database.add_reaction_roles(61, {"👍": 6})

        for ignored in (
            self.payload(discord.PartialEmoji(name="👎")),
            self.payload(thumb, message_id=62),
            self.payload(thumb, user_id=99, member=self.member),
        ):
            await self.cog.on_raw_reaction_add(ignored)
        self.member.add_roles.assert_not_awaited()

        await self.cog.on_raw_reaction_add(self.payload(thumb, member=self.member))
        self.assertEqual(self.member.add_roles.call_args.args, (self.roles[0],))
        # Custom emojis still work after they were renamed
        renamed = discord.PartialEmoji(name="renamed", id=123)
        await self.cog.on_raw_reaction_remove(self.payload(renamed))
        self.assertEqual(self.member.remove_roles.call_args.args, (self.roles[1],))

        self.member.add_roles.side_effect = discord.Forbidden(MagicMock(status=403), "")
        await self.cog.on_raw_reaction_add(self.payload(thumb, member=self.member))
        self.bot.logger.warning.assert_called_once()

        await self.cog.on_raw_message_delete(SimpleNamespace(message_id=60))
        self.assertIsNone(await self.database.get_reaction_role(60, "👍"))
        self.assertEqual(await self.database.get_reaction_role(61, "👍"), 6)
        await self.cog.on_raw_bulk_message_delete(SimpleNamespace(message_ids={61}))
        self.assertIsNone(await self.database.get_reaction_role(61, "👍"))
