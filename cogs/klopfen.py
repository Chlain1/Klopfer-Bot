import discord
from discord.ext import commands
from discord.ext.commands import Context

from guild_settings import local_now


# Discord doesn't allow more fields in one embed
MAX_EMBED_FIELDS = 25

# Here we name the cog and create a new class for the cog.
class Klopf(commands.Cog, name="klopf"):
    def __init__(self, bot) -> None:
        self.bot = bot

    async def get_klopf_role(self, context: Context, key: str) -> discord.Role | None:
        """
        Returns the role configured for the server, or tells the user that it's missing

        :param context: The application command context
        :param key: The setting, either klopf_role or klopf_done_role
        """
        role_id = await self.bot.database.get_id_setting(context.guild.id, key)
        role = context.guild.get_role(role_id) if role_id is not None else None
        if role is None:
            embed = discord.Embed(
                description=f'Klopfen ist hier noch nicht eingerichtet. Ein Admin muss erst `/settings role {key}` setzen.',
                color=0xE02B2B
            )
            await context.send(embed=embed)
        return role

    @commands.hybrid_command(
        name="leaderboard",
        description="This prints the leaderboard of the Klopf"
    )
    @commands.guild_only()
    async def leaderboard(self, context: Context) -> None:
        """
        This is the command that prints the leaderboard
        :param context: The application command context
        """

        embed = discord.Embed(
            title="Leaderboard:",
            colour=0xC0DC04
        )

        for stats in await self.bot.database.get_leaderboard(context.guild.id):
            user = context.guild.get_member(stats['user_id'])
            if user and len(embed.fields) < MAX_EMBED_FIELDS:
                embed.add_field(
                    name=user.name,
                    value=f"Correct Times: {stats['correct_times']}, Wrong Times: {stats['wrong_times']}, Score: {stats['score']} ",
                    inline=False)
        await context.send(embed=embed)



    @commands.hybrid_command(
        name="klopf",
        description="This is the klopf",
    )
    @commands.guild_only()
    async def klopf(self, context: Context) -> None:
        """
        This is the klopf command

        :param context: The application command context.
        """

        '''a person is doing the klopf'''

        klopf_role = await self.get_klopf_role(context, "klopf_role")
        if klopf_role is None:
            return
        done_role = await self.get_klopf_role(context, "klopf_done_role")
        if done_role is None:
            return

        member = context.author
        if klopf_role in member.roles:
            settings = await self.bot.database.get_settings(context.guild.id)
            currentTime = local_now(settings)
            hour = currentTime.hour
            minute = currentTime.minute
            hourStr = str(hour).zfill(2)
            minuteStr = str(minute).zfill(2)
            if hour == minute and done_role not in member.roles:
                await self.bot.database.add_klopf(context.guild.id, member.id, correct=True)
                embed = discord.Embed(
                    description='Gut gemacht! Du hast um ' + hourStr + ':' + minuteStr + ' richtig geklopft',
                    colour=0x00FF00
                )
                await member.add_roles(done_role)
                await context.send(embed=embed)

            else:
                await self.bot.database.add_klopf(context.guild.id, member.id, correct=False)
                embed = discord.Embed(
                    description='Duu H***, was ist an ' + hourStr + ':' + minuteStr + ' richtig? Du hast obviously falsch geklopft! Aber ich will mal nicht so sein, du weist ja, keep yourself safe!',
                    color=0xFF0000
                )
                await context.send(embed=embed)
        else:
            embed = discord.Embed(
                description='Du nimmst noch nicht teil, nimm teil mit kjoin um Klopfen zu können.'
            )
            await context.send(embed=embed)

    @commands.hybrid_command(
        name="kjoin",
        description="With this command you join the klopf",
    )
    @commands.guild_only()
    async def kjoin(self, context: Context) -> None:
        """
        This is a command with which the users can join the klopf

        :param context: The application command context.
        """

        role = await self.get_klopf_role(context, "klopf_role")
        if role is None:
            return

        member = context.author
        if role in member.roles:
            embed = discord.Embed(
                description='Du nimmst doch schon teil, wasn dein Problem.'
            )
            await context.send(embed=embed)
        else:
            await member.add_roles(role)
            embed = discord.Embed(
                description='Du nimmst nun Teil'
            )
            await context.send(embed=embed)


    @commands.hybrid_command(
        name="kleave",
        description="With this command you leave the klopf",
    )
    @commands.guild_only()
    async def kleave(self, context: Context) -> None:
        """
        This is a command with which the users can join the klopf

        :param context: The application command context.
        """

        role = await self.get_klopf_role(context, "klopf_role")
        if role is None:
            return

        member = context.author
        if role in member.roles:
            await member.remove_roles(role)
            embed = discord.Embed(
                description='Du nimmst nun nicht mehr Teil'
            )
            await context.send(embed=embed)
        else:
            embed = discord.Embed(
                description='Du nimmst doch schon nicht teil, wasn dein Problem.'
            )
            await context.send(embed=embed)


# And then we finally add the cog to the bot so that it can load, unload, reload and use it's content.
async def setup(bot) -> None:
    await bot.add_cog(Klopf(bot))
