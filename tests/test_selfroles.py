import unittest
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


class TestSelfrolesCog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.database = await open_database()
        self.addAsyncCleanup(self.database.close)
        self.cog = Selfroles(SimpleNamespace(database=self.database))
        self.roles = [DummyRole(role_id=5, name="a"), DummyRole(role_id=6, name="b")]
        for role in self.roles:
            role.mention = f"<@&{role.id}>"
        self.member = DummyMember(user_id=1, roles=[self.roles[1]])
        self.guild = DummyGuild(1, roles=self.roles, members=[self.member])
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
        interaction.guild = self.guild
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_self_roles(1), [])
        interaction.user = self.member
        await view.select.callback(interaction)
        self.assertEqual(await self.database.get_self_roles(1), [5])
