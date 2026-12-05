"""The simplified answer sheet: a grayscale PGM image with one fixed cell per question and option.

Real scanning (skew, registration marks, stray ink) is out of scope.
"""

QUESTIONS = 75  # a scaled-down paper: the brief has 150
OPTIONS = "ABCD"
CELL = 10
WIDTH, HEIGHT = CELL * len(OPTIONS), CELL * QUESTIONS
DARK, LIGHT = 90, 200  # mean brightness: below DARK is filled, above LIGHT is empty
BLANK, MANY = "-", "*"


class CorruptImage(Exception):
    pass


def header(barcode: str) -> bytes:
    return f"P5\n# {barcode}\n{WIDTH} {HEIGHT}\n255\n".encode()


def read(image: bytes, barcode: str) -> tuple[str, list[int]]:
    """Returns one character per question, and the questions with a mark too faint to judge."""
    start = header(barcode)
    if not image.startswith(start):
        raise CorruptImage("not a sheet, or not the sheet with this barcode")
    pixels = image[len(start) :]
    if len(pixels) != WIDTH * HEIGHT:
        raise CorruptImage("the image is incomplete")
    answers, unsure = [], []
    for question in range(QUESTIONS):
        filled = []
        for index, option in enumerate(OPTIONS):
            total = 0
            for row in range(question * CELL, (question + 1) * CELL):
                begin = row * WIDTH + index * CELL
                total += sum(pixels[begin : begin + CELL])
            mean = total / (CELL * CELL)
            if mean < DARK:
                filled.append(option)
            elif mean <= LIGHT:
                unsure.append(question + 1)
        answers.append(MANY if len(filled) > 1 else filled[0] if filled else BLANK)
    return "".join(answers), sorted(set(unsure))
