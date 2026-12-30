"""Request and response shapes. FastAPI validates against these and documents them."""

import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .questions import MAX_ANSWER, MIN_ANSWER, QUESTIONS

EMOJI = ("🦊", "🐼", "🐙", "🦉", "🐝", "🐢", "🦁", "🐧", "🦄", "🐳", "🦔", "🐸")


def _visible_text(value: str) -> str:
    value = " ".join(value.split())
    if not value or any(unicodedata.category(ch).startswith("C") for ch in value):
        raise ValueError("must contain visible characters only")
    return value


def _known_emoji(value: str) -> str:
    if value not in EMOJI:
        raise ValueError("must be one of the offered emoji")
    return value


Nickname = Annotated[str, Field(max_length=24), AfterValidator(_visible_text)]
CircleName = Annotated[str, Field(max_length=40), AfterValidator(_visible_text)]
Answer = Annotated[int, Field(strict=True, ge=MIN_ANSWER, le=MAX_ANSWER)]
Answers = Annotated[list[Answer], Field(min_length=len(QUESTIONS), max_length=len(QUESTIONS))]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewCircle(Strict):
    name: CircleName


class NewMember(Strict):
    nickname: Nickname
    emoji: Annotated[str, AfterValidator(_known_emoji)]
    answers: Answers


class TryIt(Strict):
    answers: Answers


class Survey(BaseModel):
    questions: tuple[str, ...]
    emoji: tuple[str, ...]


class CircleCreated(BaseModel):
    code: str


class Circle(BaseModel):
    name: str
    member_count: int


class Joined(BaseModel):
    token: str


class Member(BaseModel):
    nickname: str
    emoji: str


class Match(Member):
    percent: int
    answers: list[int]


class Results(BaseModel):
    circle: str
    me: Member
    my_answers: list[int]
    matches: list[Match]
    groups: list[list[Member]]
