# -*- coding: utf-8 -*-
"""Variable-trait skills (issue #487).

Craft skills are defined with trait="varies" in the core datapack. The
roll used to resolve that to starting_traits[-1] (the *starting*
Intelligence, ignoring purchased ranks), so the keep was stuck at 2.
Now the player picks the governing trait per character; until then the
roll uses the current Intelligence.
"""
__author__ = 'Daniele Simonetti'

import contextlib
import os
import tempfile
import unittest

import l5r.api as api
import l5r.api.character
import l5r.api.character.skills as skills
import l5r.api.data
import l5r.api.rules
from l5r.api.context import L5RCMContext, use
from l5r.models.advances import AttribAdv, SkillAdv
from l5r.models.chmodel import ATTRIBS, AdvancedPcModel

import l5rdal as dal
from l5rdal.skill import Skill

from l5r.tests.fakedata import *


def _make_skill(sid, trait):
    s = Skill()
    s.id = sid
    s.name = sid
    s.trait = trait
    s.type = test_skill_categ_1
    s.tags = ['craft']
    s.mastery_abilities = []
    s.desc = u""
    return s


class TestSkillTraits(unittest.TestCase):

    def setUp(self):
        self._stack = contextlib.ExitStack()
        self.addCleanup(self._stack.close)
        self._stack.enter_context(use(L5RCMContext()))

        data_ = dal.Data([], [])
        api.data.set_model(data_)
        data_.skcategs.append(test_skill_categ_1)
        data_.skills.append(test_skill_1)  # agility, fixed
        self.craft = _make_skill('craft_cartography', 'varies')
        data_.skills.append(self.craft)

        api.character.new()
        pc = api.character.model()
        pc.add_advancement(SkillAdv('craft_cartography', 1))
        # Intelligence 2 -> 4, Awareness 2 -> 3
        pc.add_advancement(AttribAdv(ATTRIBS.INTELLIGENCE, 12))
        pc.add_advancement(AttribAdv(ATTRIBS.INTELLIGENCE, 16))
        pc.add_advancement(AttribAdv(ATTRIBS.AWARENESS, 12))

    def _roll(self, skill_):
        pool = api.rules.calculate_base_skill_roll(api.character.model(), skill_)
        return str(pool)

    def test_variable_trait_detection(self):
        self.assertTrue(skills.has_variable_trait('craft_cartography'))
        self.assertFalse(skills.has_variable_trait('test_skill_1'))

    def test_default_uses_current_intelligence(self):
        """The bug: keep was the *starting* Intelligence (2)."""
        self.assertEqual('intelligence', skills.get_skill_trait('craft_cartography'))
        self.assertEqual('5k4', self._roll(self.craft))

    def test_chosen_trait_drives_the_roll(self):
        self.assertTrue(skills.set_skill_trait('craft_cartography', 'awareness'))
        self.assertTrue(api.character.model().is_dirty())
        self.assertEqual('awareness', skills.get_skill_trait('craft_cartography'))
        self.assertEqual('4k3', self._roll(self.craft))

    def test_clear_choice_falls_back_to_default(self):
        skills.set_skill_trait('craft_cartography', 'awareness')
        self.assertTrue(skills.set_skill_trait('craft_cartography', None))
        self.assertIsNone(skills.get_chosen_skill_trait('craft_cartography'))
        self.assertEqual('intelligence', skills.get_skill_trait('craft_cartography'))

    def test_fixed_trait_skill_cannot_be_changed(self):
        self.assertFalse(skills.set_skill_trait('test_skill_1', 'intelligence'))
        self.assertEqual('agility', skills.get_skill_trait('test_skill_1'))

    def test_invalid_trait_rejected(self):
        self.assertFalse(skills.set_skill_trait('craft_cartography', 'varies'))
        self.assertFalse(skills.set_skill_trait('craft_cartography', 'earth'))
        self.assertIsNone(skills.get_chosen_skill_trait('craft_cartography'))

    def test_choice_survives_save_and_load(self):
        skills.set_skill_trait('craft_cartography', 'awareness')
        fd, path = tempfile.mkstemp(suffix='.l5r')
        os.close(fd)
        self.addCleanup(os.remove, path)
        api.character.model().save_to(path)

        loaded = AdvancedPcModel()
        self.assertTrue(loaded.load_from(path))
        self.assertEqual({'craft_cartography': 'awareness'}, loaded.skill_traits)

    def test_old_save_without_field_loads(self):
        fd, path = tempfile.mkstemp(suffix='.l5r')
        os.close(fd)
        self.addCleanup(os.remove, path)
        pc = api.character.model()
        del pc.skill_traits
        pc.save_to(path)

        loaded = AdvancedPcModel()
        self.assertTrue(loaded.load_from(path))
        self.assertEqual({}, loaded.skill_traits)


if __name__ == '__main__':
    unittest.main()
