import itertools
import random

import pytest

from friendfinder.matching import (
    EXACT_PAIRING_LIMIT,
    MAX_DISTANCE,
    Person,
    compatibility,
    distance,
    pair_up,
    rank,
)


def person(i: int, *answers: int) -> Person:
    return Person(i, answers or (3,) * 10)


def random_people(n: int, seed: int) -> list[Person]:
    rng = random.Random(seed)
    return [Person(i, tuple(rng.randint(1, 5) for _ in range(10))) for i in range(n)]


def test_distance_is_the_sum_of_absolute_differences() -> None:
    assert distance([5, 1, 4], [3, 2, 4]) == 3
    assert distance([3, 2, 4], [5, 1, 4]) == 3


def test_distance_rejects_different_lengths() -> None:
    with pytest.raises(ValueError):
        distance([1, 2], [1])


def test_compatibility_spans_0_to_100() -> None:
    assert MAX_DISTANCE == 40
    assert compatibility([3] * 10, [3] * 10) == 100
    assert compatibility([1] * 10, [5] * 10) == 0


def test_rank_orders_by_distance_then_join_order_and_skips_me() -> None:
    me = person(1, *[3] * 10)
    far, near_late, near_early = (
        person(2, *[5] * 10),
        person(9, *[4] + [3] * 9),
        person(4, *[2] + [3] * 9),
    )
    assert [p.id for p, _ in rank(me, [far, near_late, me, near_early])] == [4, 9, 2]


def test_nobody_to_pair() -> None:
    assert pair_up([]) == []
    assert pair_up([person(1)]) == []


def test_odd_group_makes_a_trio_with_the_closest_pair() -> None:
    low, high = [1] * 10, [5] * 10
    people = [
        person(1, *low),
        person(2, *low),
        person(3, *high),
        person(4, *high),
        person(5, *high),
    ]
    assert sorted(sorted(g) for g in pair_up(people)) == [[1, 2], [3, 4, 5]]


@pytest.mark.parametrize("n", [2, 7, 12, 13, 30, 31])
def test_everyone_is_placed_exactly_once(n: int) -> None:
    groups = pair_up(random_people(n, seed=n))
    assert sorted(itertools.chain.from_iterable(groups)) == list(range(n))
    assert all(len(g) == 2 for g in groups[1:]) or n % 2 == 1
    assert sum(len(g) == 3 for g in groups) == n % 2


def brute_force(people: list[Person]) -> int:
    def best(ids: tuple[int, ...]) -> int:
        if not ids:
            return 0
        a, rest = ids[0], ids[1:]
        return min(
            distance(people[a].answers, people[b].answers) + best(tuple(i for i in rest if i != b))
            for b in rest
        )

    return best(tuple(range(len(people))))


@pytest.mark.parametrize("seed", range(20))
def test_exact_pairing_matches_brute_force(seed: int) -> None:
    people = random_people(8, seed)
    total = sum(distance(people[a].answers, people[b].answers) for a, b in pair_up(people))
    assert total == brute_force(people)


def test_exact_limit_stays_small_enough_for_a_request() -> None:
    assert EXACT_PAIRING_LIMIT <= 14
