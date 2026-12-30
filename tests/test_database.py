import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import aiosqlite

from database import DatabaseManager
from database.migrate import LEGACY_KLOPF_GUILD_ID, MIGRATIONS_DIR
from tests.helpers import open_database


class TestDatabaseManager(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.manager = await open_database()

    async def asyncTearDown(self):
        await self.manager.close()

    async def test_add_warn_increments_id(self):
        warn_id_1 = await self.manager.add_warn(1, 2, 3, "first")
        warn_id_2 = await self.manager.add_warn(1, 2, 3, "second")
        self.assertEqual(warn_id_1, 1)
        self.assertEqual(warn_id_2, 2)

    async def test_remove_warn_and_count(self):
        await self.manager.add_warn(1, 2, 3, "first")
        await self.manager.add_warn(1, 2, 3, "second")
        remaining = await self.manager.remove_warn(1, 1, 2)
        self.assertEqual(remaining, 1)

    async def test_get_warnings(self):
        await self.manager.add_warn(10, 20, 30, "reason")
        warnings = await self.manager.get_warnings(10, 20)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(str(warnings[0][0]), "10")
        self.assertEqual(str(warnings[0][1]), "20")

    async def test_settings(self):
        await self.manager.set_setting(1, "join_role", "5")
        await self.manager.set_setting(1, "join_role", "6")
        await self.manager.set_setting(2, "join_role", "7")
        self.assertEqual(await self.manager.get_id_setting(1, "join_role"), 6)
        by_guild = await self.manager.get_id_setting_by_guild("join_role")
        self.assertEqual((by_guild[1], by_guild[2]), (6, 7))
        await self.manager.set_setting(1, "join_role", None)
        self.assertIsNone(await self.manager.get_id_setting(1, "join_role"))


class TestMigration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        self.path = os.path.join(directory.name, "test.db")

    async def open(self):
        manager = await DatabaseManager.open(self.path)
        self.addAsyncCleanup(manager.close)
        return manager

    def write_json(self):
        Path("leaderboard").mkdir()
        Path("leaderboard/leaderboard.json").write_text(
            json.dumps({"7": {"correct_times": 3, "wrong_times": 1}})
        )
        Path("self_roles.json").write_text(json.dumps({"1": ["10", "11"]}))
        sub = {"channel_id": "5", "role_id": "1", "last_video_id": "v"}
        Path("youtube_subscriptions.json").write_text(
            json.dumps(
                {
                    "1": [
                        {"youtube_channel": "UCx", **sub},
                        {"youtube_channel": "@handle", **sub},
                    ]
                }
            )
        )

    async def test_database_of_previous_version_is_upgraded(self):
        async with aiosqlite.connect(self.path) as old:
            await old.executescript((MIGRATIONS_DIR / "0001_warns.sql").read_text())
            await old.execute(
                "INSERT INTO warns(id, user_id, server_id, moderator_id, reason) "
                "VALUES (1, 2, 3, 4, 'old')"
            )
            await old.commit()
        manager = await self.open()
        self.assertEqual(len(await manager.get_warnings(2, 3)), 1)

    async def test_version_3_database_without_experience_table_is_upgraded(self):
        async with aiosqlite.connect(self.path) as old:
            await old.execute("PRAGMA user_version = 3")
            await old.commit()

        manager = await self.open()
        self.assertEqual(await manager.get_experience(1, 2), [])

    async def test_hardcoded_ids_are_carried_over_once(self):
        manager = await self.open()
        settings = await manager.get_settings(746337211074478190)
        self.assertEqual(
            settings,
            {
                "join_role": "746355774409670657",
                "klopf_role": "778977339660697630",
                "klopf_done_role": "1225212871462355034",
                "klopf_channel": "778976736296566814",
            },
        )
        await manager.set_setting(746337211074478190, "join_role", None)
        reopened = await self.open()
        self.assertNotIn(
            "join_role", await reopened.get_settings(746337211074478190)
        )

    async def test_json_files_are_imported_once(self):
        self.write_json()
        with patch.dict(os.environ):
            os.environ.pop("LEADERBOARD_PATH", None)
            await self.open()
            manager = await self.open()
        self.assertEqual(
            await manager.get_leaderboard(LEGACY_KLOPF_GUILD_ID),
            [{"user_id": 7, "correct_times": 3, "wrong_times": 1, "score": -2}],
        )
        self.assertEqual(await manager.get_self_roles(1), [10, 11])
        subs = await manager.get_youtube_subscriptions(1)
        self.assertEqual([sub["youtube_id"] for sub in subs], ["UCx", None])
        self.assertTrue(os.path.exists("self_roles.json"))

    async def test_broken_json_is_imported_after_it_was_fixed(self):
        # The second role is invalid, so nothing of this file may be stored
        Path("self_roles.json").write_text(json.dumps({"1": ["10", "x"]}))
        manager = await self.open()
        self.assertEqual(await manager.get_self_roles(1), [])
        Path("self_roles.json").write_text(json.dumps({"1": ["10"]}))
        manager = await self.open()
        self.assertEqual(await manager.get_self_roles(1), [10])

    async def test_failed_migration_changes_nothing(self):
        migrations = Path("migrations")
        migrations.mkdir()
        (migrations / "0001_a.sql").write_text("CREATE TABLE a (x); INVALID;")
        with patch("database.migrate.MIGRATIONS_DIR", migrations):
            with self.assertRaises(aiosqlite.OperationalError):
                await self.open()
        async with aiosqlite.connect(self.path) as connection:
            async with connection.execute("SELECT * FROM sqlite_master") as cursor:
                self.assertEqual(await cursor.fetchall(), [])
