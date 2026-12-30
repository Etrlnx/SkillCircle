"""Skill tree rules (docs/RULES.md "Profiles and skill tree").

Skills form a prerequisite DAG. Readiness for a skill is the learner's lowest mastery among its
prerequisites; a skill is mastered at MASTERED. Pure logic: the app passes plain dicts in.
"""
from graphlib import CycleError, TopologicalSorter

MASTERED = 0.85  # one threshold: can teach the skill, and graduates from learning it


class SkillTree:
    """Prerequisite graph. Raises ValueError on unknown prerequisites or loops."""

    def __init__(self, prereqs):
        """prereqs: {skill_id: [prerequisite skill_id, ...]} for every skill."""
        unknown = {p for ps in prereqs.values() for p in ps} - prereqs.keys()
        if unknown:
            raise ValueError(f"unknown prerequisites: {sorted(unknown)}")
        self.prereqs = {skill: list(ps) for skill, ps in prereqs.items()}
        try:
            self.order = list(TopologicalSorter(self.prereqs).static_order())  # prerequisites first
        except CycleError as e:
            raise ValueError(f"prerequisite loop: {' -> '.join(e.args[1])}") from None

    def depth(self):
        """Longest prerequisite chain below each skill (0 = no prerequisites). Used to lay the tree out."""
        d = {}
        for skill in self.order:
            d[skill] = max((d[p] + 1 for p in self.prereqs[skill]), default=0)
        return d

    def readiness(self, skill, mastery):
        """Lowest mastery among the skill's direct prerequisites; 1.0 if it has none."""
        return min((mastery.get(p, 0.0) for p in self.prereqs[skill]), default=1.0)

    def missing(self, skill, mastery):
        """Direct prerequisites the learner has not mastered yet."""
        return [p for p in self.prereqs[skill] if mastery.get(p, 0.0) < MASTERED]

    def learning_path(self, goal, mastery):
        """Every unmastered skill needed to reach goal (goal included), prerequisites first."""
        needed, stack = set(), [goal]
        while stack:
            skill = stack.pop()
            if skill in needed or mastery.get(skill, 0.0) >= MASTERED:
                continue  # a mastered skill covers everything beneath it
            needed.add(skill)
            stack.extend(self.prereqs[skill])
        return [s for s in self.order if s in needed]
