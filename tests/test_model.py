import copy
import unittest

from app.model import Problem, catalog, change, info, login, plan, register, state, title_fields, validate

FILM = dict(id='long', title='Фильм', kind='film', year=2001, minutes=120, episodes=1)
SERIES = dict(id='series', title='Сериал', kind='series', year=2020, minutes=24, episodes=8)
SHORT = dict(id='short', title='Короткий фильм', kind='film', year=2012, minutes=3, episodes=1)
TITLES = {t['id']: t for t in [FILM, SERIES, SHORT]}


class PlannerTests(unittest.TestCase):
    def plan(self, budget, watched=0):
        queue = [dict(id='long', watched=0), dict(id='series', watched=watched), dict(id='short', watched=0)]
        return plan(queue, TITLES, budget)

    def test_priority_beats_shorter_titles(self):
        self.assertEqual(self.plan(120)['slots'], [dict(id='long', first=1, last=1, minutes=120)])

    def test_skip_long_take_sequential_episodes_fill_tail(self):
        p = self.plan(75, 2)
        self.assertEqual(p['slots'], [dict(id='series', first=3, last=5, minutes=72),
                                      dict(id='short', first=1, last=1, minutes=3)])
        self.assertEqual((p['used'], p['left']), (75, 0))

    def test_final_episode_only(self):
        p = self.plan(75, 7)
        self.assertEqual(p['slots'][0], dict(id='series', first=8, last=8, minutes=24))
        self.assertEqual(p['left'], 48)

    def test_finished_series_is_skipped(self):
        self.assertEqual([s['id'] for s in self.plan(75, 8)['slots']], ['short'])

    def test_nothing_fits_and_empty_queue(self):
        self.assertEqual(self.plan(2)['used'], 0)
        self.assertEqual(plan([], TITLES, 13)['left'], 13)

    def test_invalid_budget(self):
        for value in [0, -1, 1441, True, '60', 2.5]:
            with self.subTest(value=value), self.assertRaises(Problem):
                self.plan(value)

    def test_budget_invariant_across_all_allowed_minutes(self):
        for budget in range(1, 1441):
            result = self.plan(budget)
            self.assertLessEqual(result['used'], budget)
            self.assertEqual(result['used'] + result['left'], budget)
            self.assertEqual(sum(i['minutes'] for i in result['slots']), result['used'])


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = dict(version=1, catalog=[FILM, SERIES, SHORT], users={})
        register(cls.template, dict(name='Анна', password='Пароль123'))

    def setUp(self):
        self.data = copy.deepcopy(self.template)
        self.user = self.data['users']['анна']

    def edit(self, action, **fields):
        change(self.data, self.user, action, dict(revision=self.user['revision'], **fields))

    def test_password_and_login_case(self):
        self.assertNotIn('Пароль123', str(self.user))
        self.assertEqual(login(self.data, dict(name='АННА', password='Пароль123')), 'анна')
        with self.assertRaises(Problem):
            login(self.data, dict(name='АННА', password='ЧужойПароль'))
        with self.assertRaises(Problem):
            register(self.data, dict(name='аННа', password='Пароль123'))

    def test_salt_is_unique(self):
        register(self.data, dict(name='Олег', password='Пароль123'))
        self.assertNotEqual(self.data['users']['олег']['password_hash'], self.user['password_hash'])

    def test_custom_title_private_and_complete_metadata(self):
        self.edit('create', title='Мой сериал', kind='series', year=2023, minutes=18, episodes=4)
        mine = self.user['titles'][0]
        self.assertEqual(info(mine)['duration_minutes'], 72)
        self.assertEqual(info(mine)['average_episode_minutes'], 18)
        self.assertEqual(self.user['queue'][0]['id'], mine['id'])
        self.assertNotIn(mine, catalog(self.data, None))
        self.assertIsNone(info(FILM)['average_episode_minutes'])
        validate(self.data)

    def test_invalid_metadata(self):
        for overrides in [dict(title=' '), dict(minutes=-3), dict(year='2020'), dict(kind='clip'), dict(episodes=0)]:
            with self.subTest(overrides=overrides), self.assertRaises(Problem):
                title_fields(dict(SERIES, **overrides))

    def test_duplicate_and_stale_update(self):
        self.edit('add', id='long')
        with self.assertRaises(Problem):
            self.edit('add', id='long')
        with self.assertRaises(Problem):
            change(self.data, self.user, 'add', dict(id='series', revision=0))
        self.assertEqual(len(self.user['queue']), 1)

    def test_reorder_around_completed_entry_and_remove(self):
        for key in ['long', 'series', 'short']:
            self.edit('add', id=key)
        self.edit('progress', id='series', watched=8)
        self.edit('move', id='short', step=-1)
        self.assertEqual([e['id'] for e in self.user['queue']], ['short', 'series', 'long'])
        self.edit('remove', id='long')
        self.assertEqual(len(self.user['queue']), 2)

    def test_progress_edit_and_plan_has_no_side_effect(self):
        self.edit('add', id='series')
        with self.assertRaises(Problem):
            self.edit('progress', id='series', watched=9)
        self.edit('progress', id='series', watched=5)
        self.edit('plan', budget=25)
        self.assertEqual(state(self.data, self.user)['plan']['slots'][0]['first'], 6)
        self.assertEqual(self.user['queue'][0]['watched'], 5)
        self.edit('progress', id='series', watched=2)
        self.assertEqual(self.user['queue'][0]['watched'], 2)
