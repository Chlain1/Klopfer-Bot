"""
Copyright © Krypton 2019-Present - https://github.com/kkrypt0nn (https://krypton.ninja)
Description:
🐍 A simple template to start to code your own and personalized Discord bot in Python

Version: 6.5.0
"""

import asyncio
import io
import math
import random

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context
from PIL import Image

JIGGLE_SIZE = 160
JIGGLE_FRAMES = 40
JIGGLE_FRAME_MS = 40


def render_jiggle(image_bytes: bytes) -> bytes:
    """
    Turns an image into a GIF of it wobbling like jelly: every row is a damped
    spring that is fixed at the bottom and swings further the higher up it is.

    :param image_bytes: The image, in any format Pillow can read.
    :return: The animated GIF.
    """
    size = JIGGLE_SIZE
    margin = size // 5
    source = Image.open(io.BytesIO(image_bytes)).convert("RGBA").resize((size, size))

    frames = []
    for index in range(JIGGLE_FRAMES):
        time = index / JIGGLE_FRAMES
        frame = Image.new("RGBA", (size + 2 * margin, size))
        for y in range(size):
            height = 1 - y / size
            swing = math.exp(-4 * time) * math.sin(8 * math.pi * time - 1.5 * height)
            # Ease in, otherwise the lag of the upper rows makes the loop jump
            offset = margin * height * swing * min(1, 8 * time)
            row = source.crop((0, y, size, y + 1))
            frame.paste(row, (margin + round(offset), y))
        frames.append(frame)

    output = io.BytesIO()
    frames[0].save(
        output,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=JIGGLE_FRAME_MS,
        loop=0,
        disposal=2,
    )
    return output.getvalue()


class Choice(discord.ui.View):
    def __init__(self, user_id: int) -> None:
        super().__init__()
        self.user_id = user_id
        self.value = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message("Not your coin.", ephemeral=True)
        return False

    @discord.ui.button(label="Heads", style=discord.ButtonStyle.blurple)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()  # The command edits the message
        self.value = "heads"
        self.stop()

    @discord.ui.button(label="Tails", style=discord.ButtonStyle.blurple)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await interaction.response.defer()
        self.value = "tails"
        self.stop()


class RockPaperScissors(discord.ui.Select):
    def __init__(self) -> None:
        options = [
            discord.SelectOption(
                label="Scissors", description="You choose scissors.", emoji="✂"
            ),
            discord.SelectOption(
                label="Rock", description="You choose rock.", emoji="🪨"
            ),
            discord.SelectOption(
                label="Paper", description="You choose paper.", emoji="🧻"
            ),
        ]
        super().__init__(
            placeholder="Choose...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        choices = {
            "rock": 0,
            "paper": 1,
            "scissors": 2,
        }
        user_choice = self.values[0].lower()
        user_choice_index = choices[user_choice]

        bot_choice = random.choice(list(choices.keys()))
        bot_choice_index = choices[bot_choice]

        result_embed = discord.Embed(color=0xBEBEFE)
        result_embed.set_author(
            name=interaction.user.name, icon_url=interaction.user.display_avatar.url
        )

        winner = (3 + user_choice_index - bot_choice_index) % 3
        if winner == 0:
            result_embed.description = f"**That's a draw!**\nYou've chosen {user_choice} and I've chosen {bot_choice}."
            result_embed.colour = 0xF59E42
        elif winner == 1:
            result_embed.description = f"**You won!**\nYou've chosen {user_choice} and I've chosen {bot_choice}."
            result_embed.colour = 0x57F287
        else:
            result_embed.description = f"**You lost!**\nYou've chosen {user_choice} and I've chosen {bot_choice}."
            result_embed.colour = 0xE02B2B

        await interaction.response.edit_message(
            embed=result_embed, content=None, view=None
        )


class RockPaperScissorsView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__()
        self.add_item(RockPaperScissors())


class Fun(commands.Cog, name="fun"):
    def __init__(self, bot) -> None:
        self.bot = bot

    @commands.hybrid_command(name="randomfact", description="Get a random fact.")
    async def randomfact(self, context: Context) -> None:
        """
        Get a random fact.

        :param context: The hybrid command context.
        """
        # This will prevent your bot from stopping everything when doing a web request - see: https://discordpy.readthedocs.io/en/stable/faq.html#how-do-i-make-a-web-request
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://uselessfacts.jsph.pl/random.json?language=en"
            ) as request:
                if request.status == 200:
                    data = await request.json()
                    embed = discord.Embed(description=data["text"], color=0xD75BF4)
                else:
                    embed = discord.Embed(
                        title="Error!",
                        description="There is something wrong with the API, please try again later",
                        color=0xE02B2B,
                    )
                await context.send(embed=embed)

    @commands.hybrid_command(
        name="coinflip", description="Make a coin flip, but give your bet before."
    )
    async def coinflip(self, context: Context) -> None:
        """
        Make a coin flip, but give your bet before.

        :param context: The hybrid command context.
        """
        buttons = Choice(context.author.id)
        embed = discord.Embed(description="What is your bet?", color=0xBEBEFE)
        message = await context.send(embed=embed, view=buttons)
        await buttons.wait()  # We wait for the user to click a button.
        result = random.choice(["heads", "tails"])
        if buttons.value is None:
            embed = discord.Embed(
                description="You didn't place a bet in time.", color=0xE02B2B
            )
        elif buttons.value == result:
            embed = discord.Embed(
                description=f"Correct! You guessed `{buttons.value}` and I flipped the coin to `{result}`.",
                color=0xBEBEFE,
            )
        else:
            embed = discord.Embed(
                description=f"Woops! You guessed `{buttons.value}` and I flipped the coin to `{result}`, better luck next time!",
                color=0xE02B2B,
            )
        await message.edit(embed=embed, view=None, content=None)

    @commands.hybrid_command(
        name="rps", description="Play the rock paper scissors game against the bot."
    )
    async def rock_paper_scissors(self, context: Context) -> None:
        """
        Play the rock paper scissors game against the bot.

        :param context: The hybrid command context.
        """
        view = RockPaperScissorsView()
        await context.send("Please make your choice", view=view)

    @commands.hybrid_command(
        name="jiggle", description="Give the bot or someone else a little push."
    )
    @commands.cooldown(1, 10, commands.BucketType.user)
    @app_commands.describe(user="Whose avatar to jiggle. Leave empty for the bot.")
    async def jiggle(self, context: Context, user: discord.User | None = None) -> None:
        """
        Sends the avatar of a user, or of the bot, with jiggle physics.

        :param context: The hybrid command context.
        :param user: The user whose avatar should jiggle. Default is the bot.
        """
        await context.defer()
        target = user or self.bot.user
        avatar = target.display_avatar.replace(size=256, static_format="png")
        gif = await asyncio.to_thread(render_jiggle, await avatar.read())
        await context.send(file=discord.File(io.BytesIO(gif), filename="jiggle.gif"))


async def setup(bot) -> None:
    await bot.add_cog(Fun(bot))
