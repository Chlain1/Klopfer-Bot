"""The settings every server can change with /settings, and their defaults."""

import discord

ROLE_SETTINGS = {
    "join_role": "Role new members get when they join",
    "klopf_role": "Role of everyone taking part in the klopf",
    "klopf_done_role": "Role for having klopfed correctly, removed again every hour",
}
CHANNEL_SETTINGS = {
    "welcome_channel": "Join and leave messages (default: the system channel)",
    "klopf_channel": "Klopf reminders",
    "birthday_channel": "Birthday announcements",
}
# "{member}" is replaced with the member the message is about.
MESSAGE_SETTINGS = {
    "welcome_message": "{member} ist jetzt ein Ährenmann:in!",
    "leave_message": "{member} hat einfach keine Ähre!",
    "klopf_message": "Naaaaaa? Habt ihr geklopft?",
    "birthday_message": "🎂 Alles Gute zum Geburtstag, {member}!",
}

# Configured messages may ping the member, but never a role or @everyone.
MEMBER_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)


def render_message(settings: dict[str, str], key: str, member: str = "") -> str:
    """
    Returns the message a server configured, or the default one.

    :param settings: The settings of the server.
    :param key: One of MESSAGE_SETTINGS.
    :param member: The mention or name to insert for "{member}".
    """
    return settings.get(key, MESSAGE_SETTINGS[key]).replace("{member}", member)
