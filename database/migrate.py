"""Schema migrations and the one-time import of the old JSON storage files."""

import json
import logging
import os
from pathlib import Path

import aiosqlite

logger = logging.getLogger("discord_bot")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# The JSON leaderboard didn't store a server. Only this one had the klopf roles.
LEGACY_KLOPF_GUILD_ID = 746337211074478190


async def run_migrations(connection: aiosqlite.Connection) -> None:
    """
    Applies every migrations/NNNN_name.sql that is newer than the database.

    To change the schema, add a new file with the next number. Never edit a file
    that has already been deployed.
    """
    async with connection.execute("PRAGMA user_version") as cursor:
        current = (await cursor.fetchone())[0]

    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        version = int(path.name.split("_")[0])
        if version <= current:
            continue
        try:
            await connection.executescript(
                f"BEGIN;\n{path.read_text(encoding='utf-8')}\n;"
                f"PRAGMA user_version = {version};\nCOMMIT;"
            )
        except Exception:
            await connection.rollback()
            raise
        logger.info(f"Applied database migration {path.name}")


async def _import_leaderboard(connection: aiosqlite.Connection, data: dict) -> None:
    await connection.executemany(
        """
        INSERT INTO klopf_leaderboard(guild_id, user_id, correct_times, wrong_times)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(guild_id, user_id) DO UPDATE SET
          correct_times = correct_times + excluded.correct_times,
          wrong_times = wrong_times + excluded.wrong_times
        """,
        [
            (
                LEGACY_KLOPF_GUILD_ID,
                int(user_id),
                stats["correct_times"],
                stats["wrong_times"],
            )
            for user_id, stats in data.items()
        ],
    )


async def _import_self_roles(connection: aiosqlite.Connection, data: dict) -> None:
    await connection.executemany(
        "INSERT OR IGNORE INTO self_roles(guild_id, role_id) VALUES (?, ?)",
        [
            (int(guild_id), int(role_id))
            for guild_id, role_ids in data.items()
            for role_id in role_ids
        ],
    )


async def _import_youtube(connection: aiosqlite.Connection, data: dict) -> None:
    await connection.executemany(
        """
        INSERT OR IGNORE INTO youtube_subscriptions(
          guild_id, youtube_channel, youtube_id, channel_id, role_id, last_video_id
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                int(guild_id),
                sub["youtube_channel"],
                # Handles are resolved to an ID on the next update check.
                (
                    None
                    if sub["youtube_channel"].startswith("@")
                    else sub["youtube_channel"]
                ),
                int(sub["channel_id"]),
                int(sub["role_id"]),
                sub.get("last_video_id"),
            )
            for guild_id, subs in data.items()
            for sub in subs
        ],
    )


async def import_legacy_json(connection: aiosqlite.Connection) -> None:
    """
    Imports the JSON files older versions used as storage, each at most once.

    The files themselves are left alone, so they remain as a backup.
    """
    sources = {
        "leaderboard": (
            os.getenv("LEADERBOARD_PATH", "leaderboard/leaderboard.json"),
            _import_leaderboard,
        ),
        "self_roles": ("self_roles.json", _import_self_roles),
        "youtube_subscriptions": ("youtube_subscriptions.json", _import_youtube),
    }
    for source, (path, importer) in sources.items():
        if not os.path.isfile(path):
            continue
        async with connection.execute(
            "SELECT 1 FROM json_imports WHERE source=?", (source,)
        ) as cursor:
            if await cursor.fetchone():
                continue
        try:
            with open(path, encoding="utf-8") as file:
                data = json.load(file)
            await importer(connection, data)
            await connection.execute(
                "INSERT INTO json_imports(source) VALUES (?)", (source,)
            )
            await connection.commit()
            logger.info(f"Imported {path} into the database")
        except Exception as e:
            await connection.rollback()
            logger.error(f"Could not import {path}: {type(e).__name__}: {e}")
