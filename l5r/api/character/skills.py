# Copyright (C) 2014-2022 Daniele Simonetti
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 675 Mass Ave, Cambridge, MA 02139, USA.
__author__ = 'Daniele'

import l5r.api as api
import l5r.models
from l5r.models import SkillAdv

import l5r.api.data.schools
import l5r.api.data.skills
import l5r.api.signals

from l5r.api import get_context
from l5r.util import log

from asq.initiators import query
from asq.selectors import a_


def get_all():
    """return all character skills"""
    if not get_context().pc:
        return []

    return query(get_starting() + get_learned() + get_acquired()).distinct().to_list()


def get_learned():
    """return all the learned ( not starting ) skills"""
    if not get_context().pc:
        return []
    return query(get_context().pc.advans).where(
        lambda x: x.type == 'skill').select(
        lambda x: x.skill).distinct().to_list()


def get_acquired():
    """returns skills acquired in other ways"""

    acquired_ = []

    # add a rank in Craft (Explosives), for free
    if api.character.has_rule('fk_gaijin_pepper'):
        acquired_.append("craft_explosives")

    # add a rank in Lore (Gozoku), for free
    if api.character.has_rule('fk_gozoku'):
        acquired_.append("lore_gozoku")

    # add a rank in Lore (Kolat), for free
    if api.character.has_rule('fk_kolat'):
        acquired_.append("lore_kolat")

    # add a rank in Lore (Lying Darkness), for free
    if api.character.has_rule('fk_lying_darkness'):
        acquired_.append("lore_lying_darkness")

    # add a rank in Lore (Maho), for free
    if api.character.has_rule('fk_maho'):
        acquired_.append("lore_maho")

    return acquired_


def get_starting():
    """get character starting skills"""
    # get first rank advancement
    rank_ = api.character.rankadv.get(1)
    if not rank_:
        return []

    return query(rank_.skills).distinct().to_list()


def is_starter(skill_id):
    """returns True if the skill is from the starting ones"""
    return skill_id in get_starting()


def get_skill_rank(skill_id):
    """return the character skill rank"""
    if not get_context().pc:
        return 0

    sk_rank_ = 0
    for r in api.character.rankadv.get_all():
        sk_rank_ += query(r.skills).where(lambda x: x == skill_id).count()

    sk_rank_ += query(get_context().pc.advans).where(
        lambda x: x.type == 'skill' and x.skill == skill_id).count()

    if skill_id in get_acquired():
        sk_rank_ += 1

    return sk_rank_


# Skills whose governing trait depends on the task at hand (every Craft
# skill in the core book) are tagged trait="varies" in the datapack. The
# player picks the trait per character (issue #487); until then the roll
# falls back to Intelligence.
VARIABLE_TRAIT = 'varies'
DEFAULT_VARIABLE_TRAIT = 'intelligence'


def is_valid_skill_trait(trait_id):
    """True if `trait_id` can govern a skill roll (a trait or void)."""
    if not trait_id:
        return False
    return trait_id == 'void' or l5r.models.attrib_from_name(trait_id) >= 0


def has_variable_trait(skill_id):
    """True if the skill's governing trait is not fixed by the datapack."""
    skill_ = api.data.skills.get(skill_id)
    if not skill_:
        return False
    return not is_valid_skill_trait(skill_.trait)


def get_chosen_skill_trait(skill_id):
    """The trait the player picked for a variable-trait skill, or None."""
    pc = get_context().pc
    if not pc:
        return None
    chosen_ = (getattr(pc, 'skill_traits', None) or {}).get(skill_id)
    return chosen_ if is_valid_skill_trait(chosen_) else None


def get_skill_trait(skill_id):
    """The trait id governing rolls for `skill_id`: the datapack trait,
    or for variable-trait skills the player's choice (Intelligence by
    default). Always returns a valid trait id or 'void'."""
    skill_ = api.data.skills.get(skill_id)
    if skill_ and is_valid_skill_trait(skill_.trait):
        return skill_.trait
    return get_chosen_skill_trait(skill_id) or DEFAULT_VARIABLE_TRAIT


def set_skill_trait(skill_id, trait_id):
    """Pick the governing trait of a variable-trait skill. A falsy
    `trait_id` clears the choice (back to the default). Returns True on
    success, False if the skill's trait is fixed or the trait is unknown."""
    pc = get_context().pc
    if not pc or not has_variable_trait(skill_id):
        return False
    if trait_id and not is_valid_skill_trait(trait_id):
        log.api.error(u"set_skill_trait: invalid trait %r", trait_id)
        return False

    traits_ = dict(getattr(pc, 'skill_traits', None) or {})
    if trait_id:
        if traits_.get(skill_id) == trait_id:
            return True
        traits_[skill_id] = trait_id
    else:
        if skill_id not in traits_:
            return True
        del traits_[skill_id]
    pc.skill_traits = traits_
    api.character.set_dirty_flag(True)
    l5r.api.signals.bus().skill_traits_changed.emit()
    return True


def get_skill_emphases(skill_id):
    """return the emphases for a skill"""
    sk_emph_list = []
    for r in api.character.rankadv.get_all():
        if skill_id not in r.emphases:
            continue
        sk_emph_list += r.emphases[skill_id]

    sk_emph_list += query(get_context().pc.advans).where(
        lambda x: x.type == 'emph' and x.skill == skill_id).select(a_('text')).to_list()

    return sk_emph_list


def purchase_skill_rank(skill_id):
    log.api.info(u"purchase skill rank: %s", skill_id)

    skill_ = api.data.skills.get(skill_id)
    if not skill_:
        log.api.error(u"skill not found")
        return api.data.CMErrors.INTERNAL_ERROR

    cur_value = get_skill_rank(skill_id)
    new_value = cur_value + 1

    cost = api.rules.get_skill_rank_cost(skill_id, new_value)

    mastery_ability_rank = api.data.skills.get_mastery_ability(skill_id, new_value)

    adv = SkillAdv(skill_id, cost)
    if mastery_ability_rank:
        adv.rule = mastery_ability_rank.rule
    adv.desc = (api.tr('{0}, Rank {1} to {2}. Cost: {3} xp')
                .format(skill_.name, cur_value, new_value, adv.cost))

    return api.character.purchase_advancement(adv)


def add_starting_skill(skill_id, rank=0, emph=None):
    """add a starting skill"""

    skill_ = api.data.skills.get(skill_id)
    if not skill_:
        log.api.error(u"skill not found: %s", skill_id)
        return False

    # get first rank advancement
    rank_ = api.character.rankadv.get(1)

    if not rank_:
        log.api.error(u"add_starting_skill. first rank advancement not found")
        return False

    for i in range(0, rank):
        rank_.skills.append(skill_id)

    if emph:
        skill_emphases = rank_.emphases[skill_id] if skill_id in rank_.emphases else []
        skill_emphases.append(emph)
        rank_.emphases[skill_id] = skill_emphases

    return True
