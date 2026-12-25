import unittest
from functools import total_ordering
from types import SimpleNamespace

from cogs.selfroles import RoleView, Selfroles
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
