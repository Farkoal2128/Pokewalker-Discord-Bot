"""D78 per-server gym berry feeding setting (owner request 2026-11-26) on real SQLite."""

from pathlib import Path
import shutil
import sqlite3
import unittest
from unittest.mock import patch

from content.balance import load_table
from pokewalker import db
from pokewalker.bot.walker import _Refused
import test_db
import test_gym_feed
import test_gym_screens
import test_gyms

HOUR = 3600


class FeedingMigrationTests(unittest.IsolatedAsyncioTestCase):
    scalar = test_db.DatabaseTests.scalar

    async def asyncSetUp(self):
        await test_db.DatabaseTests.asyncSetUp(self)

    async def test_0036_keeps_existing_servers_on_and_starts_new_ones_off(self):
        prior = Path(self.temp.name) / 'prior'
        prior.mkdir()
        for migration in db.MIGRATIONS.glob('[0-9][0-9][0-9][0-9]_*.sql'):
            if int(migration.name[:4]) <= 35:
                shutil.copyfile(migration, prior / migration.name)
        path = Path(self.temp.name) / 'old.sqlite3'
        with patch.object(db, 'MIGRATIONS', prior):
            old = await db.open_db(path)
        try:
            # Every other guild column holds a non-default value, so a stray rewrite shows.
            for row in (('old-a', 0, 12.5, 0, 1, 'chan-a', 1, 0, 99.0),
                        ('old-b', 0, 20.0, 0, 1, 'chan-b', 1, 0, 7.0)):
                await old.execute(
                    'INSERT INTO guilds(guild_id,enabled,created_at,sharing,raids_enabled,raid_channel_id,'
                    'gym_legendary_defenders,arena_enabled,force_raid_reset_at) VALUES (?,?,?,?,?,?,?,?,?)', row)
            before = [dict(row) for row in await old.execute_fetchall('SELECT * FROM guilds ORDER BY guild_id')]
        finally:
            await old.close()
        self.assertEqual(len(before), 2)
        upgraded = await db.open_db(path)
        try:
            after = [dict(row) for row in await upgraded.execute_fetchall('SELECT * FROM guilds ORDER BY guild_id')]
            for row in after:
                with self.subTest(guild=row['guild_id']):
                    self.assertEqual(row.get('gym_feeding'), 1)
            self.assertEqual([{key: value for key, value in row.items() if key != 'gym_feeding'} for row in after],
                             before)
            await upgraded.execute("INSERT INTO guilds(guild_id) VALUES ('new')")
            new = await upgraded.execute_fetchall("SELECT * FROM guilds WHERE guild_id='new'")
            self.assertEqual(dict(new[0]).get('gym_feeding'), 0)
            self.assertEqual(await self.scalar('PRAGMA user_version', conn=upgraded), 36)
            self.assertEqual(await upgraded.execute_fetchall('PRAGMA foreign_key_check'), [])
            with self.assertRaises(sqlite3.IntegrityError):
                await upgraded.execute("UPDATE guilds SET gym_feeding=2 WHERE guild_id='new'")
        finally:
            await upgraded.close()


class FeedingServiceTests(unittest.IsolatedAsyncioTestCase):
    scalar = test_gym_screens.GymScreenTests.scalar
    profile = test_gym_screens.GymScreenTests.profile
    pokemon = test_gym_screens.GymScreenTests.pokemon
    rows = test_gym_screens.GymScreenTests.rows
    snapshot = test_gym_screens.GymScreenTests.snapshot
    create = test_gym_screens.GymScreenTests.create
    deploy = test_gym_screens.GymScreenTests.deploy
    gyms = test_gym_screens.GymScreenTests.gyms
    berries = test_gym_feed.GymFeedTests.berries
    feed = test_gym_feed.GymFeedTests.feed
    stored = test_gym_feed.GymFeedTests.stored
    held = test_gym_feed.GymFeedTests.held

    async def asyncSetUp(self):
        # Guild 'g' is created after every migration ran, so feeding starts off there (D78).
        await test_gym_screens.GymScreenTests.asyncSetUp(self)
        self.rules = load_table('battle')['rules']
        self.dep = (await self.deploy(self.gym))['deployment']
        await self.berries(3)
        self.revision = 0

    async def switch(self, value):
        await self.conn.execute("UPDATE guilds SET gym_feeding=? WHERE guild_id='g'", (value,))

    async def allowed(self, guild_id):
        allowed = getattr(self.gyms(), 'feeding_allowed', None)
        self.assertIsNotNone(allowed, 'D78 feeding_allowed is absent')
        return await allowed(self.conn, guild_id)

    async def test_feed_while_off_is_disabled_and_spends_nothing(self):
        before = await self.snapshot()
        self.assertEqual(await self.feed(6 * HOUR), {'status': 'disabled'})
        self.assertEqual(await self.snapshot(), before)
        self.assertEqual(await self.held(), 3)
        self.assertFalse(await self.allowed('no-such-guild'))
        self.assertFalse(await self.allowed('g'))
        await self.switch(1)
        self.assertTrue(await self.allowed('g'))
        await self.switch(0)
        self.assertFalse(await self.allowed('g'))
        self.assertEqual(await self.feed(6 * HOUR), {'status': 'disabled'})
        self.assertEqual(await self.snapshot(), before)

    async def test_turning_off_keeps_healed_hp_and_replays_the_same_press(self):
        await self.switch(1)
        first = await self.feed(6 * HOUR, revision=5)
        self.assertEqual(first, {'status': 'fed', 'factor_x10': 19})
        healed = await self.stored()
        await self.switch(0)
        self.assertEqual(await self.stored(), healed)
        self.assertEqual(await self.feed(6 * HOUR + 5, revision=5), first)
        self.assertEqual(await self.feed(6 * HOUR + 600, revision=6), {'status': 'disabled'})
        self.assertEqual(await self.stored(), healed)
        self.assertEqual(await self.held(), 2)

    async def test_stale_and_excluded_come_before_disabled(self):
        # Order pin: feeding is off for 'g', yet ownership and exclusion still answer first.
        before = await self.snapshot()
        mismatch = {**self.session, 'profile_id': 'not-this-profile'}
        self.assertEqual(await self.feed(6 * HOUR, session=mismatch), {'status': 'stale'})
        await self.conn.execute("INSERT INTO restrictions(guild_id,user_id,excluded) VALUES ('g','u',1)")
        self.assertEqual(await self.feed(6 * HOUR), {'status': 'excluded'})
        self.assertEqual(await self.snapshot(), before)


class FeedingScreenTests(unittest.IsolatedAsyncioTestCase):
    scalar = test_gym_screens.GymScreenTests.scalar
    profile = test_gym_screens.GymScreenTests.profile
    pokemon = test_gym_screens.GymScreenTests.pokemon
    rows = test_gym_screens.GymScreenTests.rows
    snapshot = test_gym_screens.GymScreenTests.snapshot
    create = test_gym_screens.GymScreenTests.create
    deploy = test_gym_screens.GymScreenTests.deploy
    gyms = test_gym_screens.GymScreenTests.gyms
    click = test_gym_screens.GymScreenTests.click
    selected = test_gym_screens.GymScreenTests.selected
    view = test_gym_screens.GymScreenTests.view
    labels = staticmethod(test_gym_screens.GymScreenTests.labels)
    berries = test_gym_feed.GymFeedTests.berries
    switch = FeedingServiceTests.switch

    async def asyncSetUp(self):
        # Guild 'g' is created after every migration ran, so feeding starts off there (D78).
        await test_gym_screens.GymScreenTests.asyncSetUp(self)
        await self.deploy(self.gym)
        await self.berries(3)

    async def test_holder_view_shows_feed_only_while_on(self):
        self.assertEqual(self.labels(await self.view()), {'Recall', 'Rewards', 'Back'})
        await self.switch(1)
        self.assertEqual(self.labels(await self.view()), {'Feed Razz Berry', 'Recall', 'Rewards', 'Back'})

    async def test_feed_press_while_off_shows_notice_and_spends_nothing(self):
        await self.switch(1)
        self.now += 4 * HOUR
        self.assertIn('Feed Razz Berry', self.labels(await self.view()))
        await self.switch(0)
        before = await self.snapshot()
        try:
            shown = await self.click('gym_feed')
        except _Refused as error:
            self.fail(f'A gym_feed press while feeding is off was refused instead of re-rendered: {error}')
        self.assertIn('Gym feeding is turned off in this server.', shown['embed'].description)
        self.assertEqual(self.labels(shown), {'Recall', 'Rewards', 'Back'})
        self.assertEqual(await self.snapshot(), before)


class FeedingAdminTests(unittest.IsolatedAsyncioTestCase):
    scalar = test_gyms.GymTests.scalar
    profile = test_gyms.GymTests.profile
    pokemon = test_gyms.GymTests.pokemon
    rows = test_gyms.GymTests.rows
    snapshot = test_gyms.GymTests.snapshot
    create = test_gyms.GymTests.create
    deploy = test_gyms.GymTests.deploy
    gyms = test_gyms.GymTests.gyms
    admin = test_gyms.GymTests.admin
    admin_invoke = test_gyms.GymTests.admin_invoke

    async def asyncSetUp(self):
        await test_gyms.GymTests.asyncSetUp(self)
        self.admin()

    def command(self):
        command = self.admin_group.get_command('gyms').get_command('feeding')
        self.assertIsNotNone(command, 'D78 /walker-admin gyms feeding is absent')
        return command

    async def guild_state(self):
        return {'guilds': await self.rows('SELECT * FROM guilds ORDER BY guild_id'),
                'mod_audit': await self.rows('SELECT * FROM mod_audit ORDER BY rowid')}

    async def test_feeding_command_sets_audits_and_lists(self):
        self.assertEqual((await self.admin_invoke('list')).splitlines()[-1], 'Berry feeding: off')
        self.command()
        self.assertEqual(await self.admin_invoke('feeding', on='on', reason='  event week  '),
                         'Gym berry feeding is now on in this server.')
        self.assertEqual(await self.scalar("SELECT gym_feeding FROM guilds WHERE guild_id='g'"), 1)
        self.assertEqual((await self.admin_invoke('list')).splitlines()[-1], 'Berry feeding: on')
        self.assertEqual(await self.admin_invoke('feeding', on='off', reason='back to normal'),
                         'Gym berry feeding is now off in this server.')
        self.assertEqual(await self.scalar("SELECT gym_feeding FROM guilds WHERE guild_id='g'"), 0)
        self.assertEqual((await self.admin_invoke('list')).splitlines()[-1], 'Berry feeding: off')
        audit = await self.rows('SELECT guild_id,actor_id,target_kind,target_id,action,reason,created_at '
                                'FROM mod_audit ORDER BY rowid')
        self.assertEqual(audit, [dict(guild_id='g', actor_id='u', target_kind='guild', target_id='g',
                                      action=action, reason=reason, created_at=1000)
                                 for action, reason in (('gym_feeding_on', 'event week'),
                                                        ('gym_feeding_off', 'back to normal'))])
        self.assertEqual(await self.scalar("SELECT gym_legendary_defenders FROM guilds WHERE guild_id='g'"), 0)

    async def test_feeding_command_refusals_change_nothing(self):
        self.command()
        before = await self.guild_state()
        self.assertEqual(await self.admin_invoke('feeding', on='on', reason='   '), 'A reason is required.')
        self.interaction.user.guild_permissions.manage_guild = False
        self.assertIn('Manage Server', await self.admin_invoke('feeding', on='on', reason='x'))
        self.assertEqual(await self.guild_state(), before)

    async def test_feeding_command_creates_a_missing_guild_row(self):
        self.command()
        await self.conn.execute("UPDATE guilds SET gym_feeding=1 WHERE guild_id='h'")
        others = await self.rows('SELECT * FROM guilds ORDER BY guild_id')
        self.interaction.guild_id = 'fresh'
        self.assertEqual(await self.rows("SELECT * FROM guilds WHERE guild_id='fresh'"), [])
        self.assertEqual(await self.admin_invoke('feeding', on='on', reason='first day'),
                         'Gym berry feeding is now on in this server.')
        self.assertEqual(await self.scalar("SELECT gym_feeding FROM guilds WHERE guild_id='fresh'"), 1)
        self.assertEqual(await self.rows('SELECT guild_id,action,reason FROM mod_audit'),
                         [{'guild_id': 'fresh', 'action': 'gym_feeding_on', 'reason': 'first day'}])
        self.assertEqual(await self.rows("SELECT * FROM guilds WHERE guild_id!='fresh' ORDER BY guild_id"), others)


if __name__ == '__main__':
    unittest.main()
