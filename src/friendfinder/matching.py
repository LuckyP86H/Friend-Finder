"""Pure matching logic: no I/O, so it is easy to test and to reason about.

The score is the original assignment's rule. Compare two people question by question and add
up the absolute differences (the Manhattan, or L1, distance). Smaller means more alike.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache

from .questions import MAX_ANSWER, MIN_ANSWER, QUESTIONS

MAX_DISTANCE = (MAX_ANSWER - MIN_ANSWER) * len(QUESTIONS)

# The exact pairing below visits every subset of members: about n * 2**(n - 1) steps.
# 12 people is roughly 25 thousand steps; 20 would be 10 million, far too slow per request.
EXACT_PAIRING_LIMIT = 12


@dataclass(frozen=True)
class Person:
    id: int
    answers: tuple[int, ...]


def distance(a: Sequence[int], b: Sequence[int]) -> int:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def compatibility(a: Sequence[int], b: Sequence[int]) -> int:
    """Distance as a percentage: 100 is identical, 0 is opposite on every question."""
    return round(100 * (1 - distance(a, b) / MAX_DISTANCE))


def rank(me: Person, others: Sequence[Person]) -> list[tuple[Person, int]]:
    """Everyone but `me`, closest first. Ties go to whoever joined first (the lower id)."""
    scored = [(p, distance(me.answers, p.answers)) for p in others if p.id != me.id]
    return sorted(scored, key=lambda pair: (pair[1], pair[0].id))


def pair_up(people: Sequence[Person]) -> list[list[int]]:
    """Split a group into pairs with the smallest total distance.

    With an odd number, one person joins the pair they are closest to, making a trio. An even
    group of up to EXACT_PAIRING_LIMIT people gets the best possible pairs. Larger groups, and
    the choice of who makes up a trio, are good approximations.
    """
    if len(people) < 2:
        return []
    cost = [[distance(a.answers, b.answers) for b in people] for a in people]
    pairs, spare = (_exact if len(people) <= EXACT_PAIRING_LIMIT else _greedy)(cost)
    groups = [list(pair) for pair in pairs]
    if spare is not None:
        closest = min(groups, key=lambda g: sum(cost[spare][i] for i in g))
        closest.append(spare)
    return [[people[i].id for i in group] for group in groups]


Cost = list[list[int]]
Pairing = tuple[list[tuple[int, int]], int | None]


def _exact(cost: Cost) -> Pairing:
    """Dynamic programming over subsets: `best(mask)` is the cheapest way to pair up `mask`."""
    n = len(cost)

    @cache
    def best(mask: int, may_skip: bool) -> tuple[int, tuple[tuple[int, int], ...], int | None]:
        if not mask:
            return 0, (), None
        first = (mask & -mask).bit_length() - 1  # lowest set bit: must be paired or skipped
        rest = mask & ~(1 << first)
        options: list[tuple[int, tuple[tuple[int, int], ...], int | None]] = []
        if may_skip:
            total, pairs, _ = best(rest, False)
            # Charge the spare what it costs to stand next to their nearest neighbour.
            nearest = min(cost[first][j] for j in range(n) if j != first)
            options.append((total + nearest, pairs, first))
        others = rest
        while others:
            partner = (others & -others).bit_length() - 1
            others &= others - 1
            total, pairs, spare = best(rest & ~(1 << partner), may_skip)
            options.append((total + cost[first][partner], ((first, partner), *pairs), spare))
        return min(options, key=lambda option: option[0])

    _, pairs, spare = best((1 << n) - 1, n % 2 == 1)
    return list(pairs), spare


def _greedy(cost: Cost) -> Pairing:
    """Take the closest free pair repeatedly, then swap partners while that lowers the total."""
    n = len(cost)
    free = set(range(n))
    pairs: list[tuple[int, int]] = []
    candidates = sorted((cost[a][b], a, b) for a in range(n) for b in range(a + 1, n))
    for _, i, j in candidates:
        if i in free and j in free:
            pairs.append((i, j))
            free -= {i, j}

    improved = True
    while improved:
        improved = False
        for x in range(len(pairs)):
            for y in range(x + 1, len(pairs)):
                (a, b), (c, d) = pairs[x], pairs[y]
                for p, q in (((a, c), (b, d)), ((a, d), (b, c))):
                    new = cost[p[0]][p[1]] + cost[q[0]][q[1]]
                    if new < cost[a][b] + cost[c][d]:
                        pairs[x], pairs[y] = p, q
                        (a, b), (c, d) = p, q
                        improved = True
    return pairs, next(iter(free), None)
