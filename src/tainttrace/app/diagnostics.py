"""What a log may say about a failure: its kind and the place in this program.

A message, a value or a file path can hold source text, a password or the name of an account, so none
of them is read here. The names of this program's own modules, functions and lines are public.
"""

from collections import deque
from traceback import walk_tb

MAX_PLACES = 3  # The function that failed and the two that called it.


def describe(error: BaseException) -> str:
    """For example `KeyError after TimeoutError at app.worker._investigate:255 > app.jobs.wait:277`.

    Code of other packages is left out. An error that never passed through this program has no place.
    """
    places: deque[str] = deque(maxlen=MAX_PLACES)
    for frame, line in walk_tb(error.__traceback__):
        module = frame.f_globals.get("__name__", "")
        if module.startswith("tainttrace."):
            places.append(f"{module.removeprefix('tainttrace.')}.{frame.f_code.co_name}:{line}")
    cause = error.__cause__ or error.__context__
    text = type(error).__name__ + (f" after {type(cause).__name__}" if cause else "")
    return f"{text} at {' > '.join(places)}" if places else text
