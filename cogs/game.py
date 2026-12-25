import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context

class Game(commands.Cog, name="game"):
    def __init__(self, bot) -> None:
        self.bot = bot
    
    @commands.hybrid_command(
        name="xp",
        description="Prints how much experience an user has."
    )
    async def xp(self, context: Context, user: discord.User | None = None) -> None:
        """
        This is the command that prints how much experience an user has.
        :param context: The application command context
        """

        embed = discord.Embed(
            title="Experience:",
            colour=0xC0DC04
        )
        if user == None:
            user = context.author
        experience = await self.bot.database.get_experience(context.guild.id, user.id)
        if len(experience) == 1:
            embed.description = f"{user.name}: {experience[0]}"
        elif len(experience) == 0:
            embed.description = f"{user.name}: 0"
        else:
            self.bot.logger.error(f"Table experience has more one value of experience for User {user.id} in guild {context.guild.id}!")
            await context.send("Datenbank fehler")
            return

        await context.send(embed=embed)


async def setup(bot) -> None: 
    await bot.add_cog(Game(bot))



