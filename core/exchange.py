"""Exchange cycles (M8, docs/RULES.md "Group exchange"): find 2- and 3-person cycles and pick them greedily.

Pure logic. An edge (teacher, learner) -> match score means the teacher can teach the learner something
they want; the caller applies the hard filters.
"""
import networkx as nx

MAX_CYCLE_LENGTH = 3
ACCEPT_HOURS = 48  # every member must accept within this, or the cycle dissolves


def cycle_edges(cycle):
    """(teacher, learner) pairs of a cycle given as members in teaching order: each teaches the next."""
    return list(zip(cycle, cycle[1:] + cycle[:1]))


def find_cycles(scores):
    """All 2- and 3-person cycles as (total score, members), best total first; ties by member ids.

    Each cycle starts at its smallest member id, so the result doesn't depend on the order of the edges.
    """
    found = []
    for members in nx.simple_cycles(nx.DiGraph(list(scores)), length_bound=MAX_CYCLE_LENGTH):
        first = members.index(min(members))
        members = members[first:] + members[:first]
        found.append((sum(scores[e] for e in cycle_edges(members)), members))
    return sorted(found, key=lambda c: (-c[0], c[1]))


def select_cycles(scores, rejected=()):
    """Greedy selection: take each cycle, best first, if none of its members is already taken.

    rejected: edge sets (frozensets of (teacher, learner)) of cycles not to propose again.
    Known MVP issue: one high-scoring cycle can block two that are worth more together.
    """
    taken, chosen = set(), []
    for _, members in find_cycles(scores):
        if taken.isdisjoint(members) and frozenset(cycle_edges(members)) not in rejected:
            chosen.append(members)
            taken.update(members)
    return chosen
