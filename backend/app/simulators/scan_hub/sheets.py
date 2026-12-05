"""Draws seeded answer sheets, as a district scanning hub would send them."""

import random

from app.services.exam.sheet_image import BLANK, CELL, MANY, OPTIONS, QUESTIONS, WIDTH, header

PAPER, INK, FAINT = 255, 20, 150


def random_answers(rng: random.Random) -> str:
    choices = [*OPTIONS, BLANK, MANY]
    return "".join(rng.choices(choices, weights=[22, 22, 22, 22, 10, 2], k=QUESTIONS))


def draw(barcode: str, answers: str, faint: tuple[int, ...] = ()) -> bytes:
    """`faint` lists questions (from 1) that get an extra half-hearted mark on option A."""
    pixels = bytearray([PAPER]) * (WIDTH * CELL * QUESTIONS)

    def fill(question: int, option: int, shade: int) -> None:
        for row in range(question * CELL, (question + 1) * CELL):
            begin = row * WIDTH + option * CELL
            pixels[begin : begin + CELL] = bytes([shade]) * CELL

    for question, answer in enumerate(answers):
        if answer == MANY:
            fill(question, 1, INK)
            fill(question, 2, INK)
        elif answer != BLANK:
            fill(question, OPTIONS.index(answer), INK)
    for question in faint:
        fill(question - 1, 0, FAINT)
    return header(barcode) + bytes(pixels)
