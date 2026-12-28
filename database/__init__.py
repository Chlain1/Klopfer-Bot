import aiosqlite

from database.migrate import import_legacy_json, run_migrations


class DatabaseManager:
    def __init__(self, *, connection: aiosqlite.Connection) -> None:
        self.connection = connection

    @classmethod
    async def open(cls, path: str) -> "DatabaseManager":
        """
        Opens the database, brings its schema up to date and imports old JSON files.

        :param path: The path of the SQLite file, or ":memory:".
        """
        connection = await aiosqlite.connect(path)
        try:
            await run_migrations(connection)
            await import_legacy_json(connection)
        except BaseException:
            await connection.close()
            raise
        return cls(connection=connection)

    async def close(self) -> None:
        await self.connection.close()

    async def _write(self, query: str, parameters: tuple) -> int:
        """Executes and commits a statement, returning the number of affected rows."""
        async with self.connection.execute(query, parameters) as cursor:
            await self.connection.commit()
            return cursor.rowcount

    async def _fetch(self, query: str, parameters: tuple) -> list[dict]:
        async with self.connection.execute(query, parameters) as cursor:
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in await cursor.fetchall()]

    async def add_warn(
        self, user_id: int, server_id: int, moderator_id: int, reason: str
    ) -> int:
        """
        This function will add a warn to the database.

        :param user_id: The ID of the user that should be warned.
        :param reason: The reason why the user should be warned.
        """
        rows = await self.connection.execute(
            "SELECT id FROM warns WHERE user_id=? AND server_id=? ORDER BY id DESC LIMIT 1",
            (
                user_id,
                server_id,
            ),
        )
        async with rows as cursor:
            result = await cursor.fetchone()
            warn_id = result[0] + 1 if result is not None else 1
            await self.connection.execute(
                "INSERT INTO warns(id, user_id, server_id, moderator_id, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    warn_id,
                    user_id,
                    server_id,
                    moderator_id,
                    reason,
                ),
            )
            await self.connection.commit()
            return warn_id

    async def remove_warn(self, warn_id: int, user_id: int, server_id: int) -> int:
        """
        This function will remove a warn from the database.

        :param warn_id: The ID of the warn.
        :param user_id: The ID of the user that was warned.
        :param server_id: The ID of the server where the user has been warned
        """
        await self.connection.execute(
            "DELETE FROM warns WHERE id=? AND user_id=? AND server_id=?",
            (
                warn_id,
                user_id,
                server_id,
            ),
        )
        await self.connection.commit()
        rows = await self.connection.execute(
            "SELECT COUNT(*) FROM warns WHERE user_id=? AND server_id=?",
            (
                user_id,
                server_id,
            ),
        )
        async with rows as cursor:
            result = await cursor.fetchone()
            return result[0] if result is not None else 0

    async def get_warnings(self, user_id: int, server_id: int) -> list:
        """
        This function will get all the warnings of a user.

        :param user_id: The ID of the user that should be checked.
        :param server_id: The ID of the server that should be checked.
        :return: A list of all the warnings of the user.
        """
        rows = await self.connection.execute(
            "SELECT user_id, server_id, moderator_id, reason, strftime('%s', created_at), id FROM warns WHERE user_id=? AND server_id=?",
            (
                user_id,
                server_id,
            ),
        )
        async with rows as cursor:
            result = await cursor.fetchall()
            result_list = []
            for row in result:
                result_list.append(row)
            return result_list

    # Server settings

    async def get_settings(self, guild_id: int) -> dict[str, str]:
        rows = await self._fetch(
            "SELECT key, value FROM guild_settings WHERE guild_id=?", (guild_id,)
        )
        return {row["key"]: row["value"] for row in rows}

    async def get_setting(self, guild_id: int, key: str) -> str | None:
        return (await self.get_settings(guild_id)).get(key)

    async def get_id_setting(self, guild_id: int, key: str) -> int | None:
        """Returns a setting that holds a role or channel ID."""
        value = await self.get_setting(guild_id, key)
        return int(value) if value is not None else None

    async def get_id_setting_by_guild(self, key: str) -> dict[int, int]:
        """Returns {server ID: role or channel ID} for all servers that set it."""
        rows = await self._fetch(
            "SELECT guild_id, value FROM guild_settings WHERE key=?", (key,)
        )
        return {row["guild_id"]: int(row["value"]) for row in rows}

    async def set_setting(self, guild_id: int, key: str, value: str | None) -> None:
        """Stores a setting, or removes it if the value is None."""
        if value is None:
            await self._write(
                "DELETE FROM guild_settings WHERE guild_id=? AND key=?",
                (guild_id, key),
            )
        else:
            await self._write(
                "INSERT INTO guild_settings(guild_id, key, value) VALUES (?, ?, ?) "
                "ON CONFLICT(guild_id, key) DO UPDATE SET value=excluded.value",
                (guild_id, key, value),
            )

    # Klopf leaderboard

    async def add_klopf(self, guild_id: int, user_id: int, correct: bool) -> None:
        await self._write(
            """
            INSERT INTO klopf_leaderboard(guild_id, user_id, correct_times, wrong_times)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
              correct_times = correct_times + excluded.correct_times,
              wrong_times = wrong_times + excluded.wrong_times
            """,
            (guild_id, user_id, int(correct), int(not correct)),
        )

    async def get_leaderboard(self, guild_id: int) -> list[dict]:
        """Returns the klopf statistics of a server, best score first."""
        return await self._fetch(
            """
            SELECT user_id, correct_times, wrong_times,
                   correct_times - 5 * wrong_times AS score
            FROM klopf_leaderboard WHERE guild_id=? ORDER BY score DESC
            """,
            (guild_id,),
        )

    # Self roles

    async def add_self_role(self, guild_id: int, role_id: int) -> None:
        await self._write(
            "INSERT OR IGNORE INTO self_roles(guild_id, role_id) VALUES (?, ?)",
            (guild_id, role_id),
        )

    async def get_self_roles(self, guild_id: int) -> list[int]:
        rows = await self._fetch(
            "SELECT role_id FROM self_roles WHERE guild_id=? ORDER BY rowid",
            (guild_id,),
        )
        return [row["role_id"] for row in rows]

    # Reaction roles

    async def add_reaction_roles(self, message_id: int, roles: dict[str, int]) -> None:
        """
        Stores which reaction of a message gives which role.

        :param roles: {emoji: role ID}, see 0003_reaction_roles.sql for the emoji.
        """
        await self.connection.executemany(
            "INSERT INTO reaction_roles(message_id, emoji, role_id) VALUES (?, ?, ?)",
            [(message_id, emoji, role_id) for emoji, role_id in roles.items()],
        )
        await self.connection.commit()

    async def get_reaction_role(self, message_id: int, emoji: str) -> int | None:
        rows = await self._fetch(
            "SELECT role_id FROM reaction_roles WHERE message_id=? AND emoji=?",
            (message_id, emoji),
        )
        return rows[0]["role_id"] if rows else None

    async def remove_reaction_roles(self, message_id: int) -> None:
        await self._write(
            "DELETE FROM reaction_roles WHERE message_id=?", (message_id,)
        )

    # YouTube subscriptions

    async def add_youtube_subscription(
        self,
        guild_id: int,
        youtube_channel: str,
        youtube_id: str,
        channel_id: int,
        role_id: int,
        last_published: str | None = None,
    ) -> None:
        await self._write(
            """
            INSERT OR IGNORE INTO youtube_subscriptions(
              guild_id, youtube_channel, youtube_id, channel_id, role_id, last_published
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                youtube_channel,
                youtube_id,
                channel_id,
                role_id,
                last_published,
            ),
        )

    async def get_youtube_subscriptions(self, guild_id: int) -> list[dict]:
        return await self._fetch(
            "SELECT * FROM youtube_subscriptions WHERE guild_id=? ORDER BY rowid",
            (guild_id,),
        )

    async def get_all_youtube_subscriptions(self) -> list[dict]:
        return await self._fetch(
            "SELECT * FROM youtube_subscriptions ORDER BY rowid", ()
        )

    async def update_youtube_subscription(
        self,
        guild_id: int,
        youtube_channel: str,
        youtube_id: str,
        last_published: str,
    ) -> None:
        await self._write(
            "UPDATE youtube_subscriptions SET youtube_id=?, last_published=? "
            "WHERE guild_id=? AND youtube_channel=?",
            (youtube_id, last_published, guild_id, youtube_channel),
        )

    async def remove_youtube_subscription(
        self, guild_id: int, youtube_channel: str
    ) -> bool:
        """Returns whether there was a subscription to remove."""
        return bool(
            await self._write(
                "DELETE FROM youtube_subscriptions "
                "WHERE guild_id=? AND youtube_channel=?",
                (guild_id, youtube_channel),
            )
        )

    # Birthdays

    async def set_birthday(
        self, guild_id: int, user_id: int, month: int, day: int
    ) -> None:
        # last_announced_year is kept on purpose: otherwise a user could get pinged
        # again and again by changing their birthday.
        await self._write(
            "INSERT INTO birthdays(guild_id, user_id, month, day) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET "
            "month=excluded.month, day=excluded.day",
            (guild_id, user_id, month, day),
        )

    async def remove_birthday(self, guild_id: int, user_id: int) -> bool:
        """Returns whether there was a birthday to remove."""
        return bool(
            await self._write(
                "DELETE FROM birthdays WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            )
        )

    async def get_birthdays(self, guild_id: int) -> list[dict]:
        return await self._fetch(
            "SELECT * FROM birthdays WHERE guild_id=? ORDER BY month, day",
            (guild_id,),
        )

    async def mark_birthday_announced(
        self, guild_id: int, user_id: int, year: int
    ) -> None:
        await self._write(
            "UPDATE birthdays SET last_announced_year=? WHERE guild_id=? AND user_id=?",
            (year, guild_id, user_id),
        )

    # Experience
    async def get_experience(
        self, guild_id: int, user_id: int
    ) -> list[int]:
        rows = await self._fetch(
            "SELECT experience FROM experience WHERE guild_id=? AND user_id=?", (guild_id, user_id),
        )
        return [row["experience"] for row in rows]


__all__ = ["DatabaseManager"]
