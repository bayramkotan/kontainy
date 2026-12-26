"""Why a page has nothing on it — in words, with the thing that fixes it.

An empty table is the most common thing kontainy shows a new user, and
until now it was also the least informative: the table simply stayed
blank and the reason lived in the log. A working application with no
containers in it looks exactly like a machine that has none, and telling
those two apart is the entire question somebody opens this page with.

There are four different nothings, and they want four different answers:

  nothing installed   there is no engine here at all          → install
  nothing running     an engine is installed but not answering → start it
  nothing stored      every engine answered and holds nothing  → create one
  nothing matched     rows exist, the filter hid them          → clear it

⚠️ The third is the one that is easy to get wrong, and getting it wrong
is expensive: "Docker holds no images" and "we could not ask Docker" are
opposite facts, and a page that prints the first when the second is true
has told the user their disk is clean when it may be full.
"""

from __future__ import annotations

from .plainerror import plain

from dataclasses import dataclass, field


#: The four shapes, as a verb for the page to act on.
INSTALL = "install"
START = "start"
CREATE = "create"
CLEAR = "clear"


@dataclass
class Emptiness:
    """What to put on an empty page."""

    kind: str = CREATE
    title: str = ""
    body: str = ""
    hint: str = ""
    action: str = ""
    #: Sources that answered, so the body can say what WAS asked.
    answered: list = field(default_factory=list)
    #: (where, first line) for every source that could not be read.
    problems: list = field(default_factory=list)

    @property
    def partial(self) -> bool:
        """Some sources answered and some did not.

        ⚠️ The page still has rows in this case, so it is not empty — but
        it is INCOMPLETE, and a complete-looking table that is missing an
        engine is worse than an empty one, because nothing on screen
        disagrees with the assumption that this is everything.
        """
        return bool(self.answered) and bool(self.problems)


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _listed(names: list) -> str:
    names = [n for n in names if n]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def describe(noun: str, *, installed: list, answered: list, problems: list,
             rows: int, filtered: int = -1, filter_text: str = "") -> Emptiness:
    """Say why a page is empty, and name the one thing that would change it.

    `installed`  engines present on this machine at all
    `answered`   the sources that replied, as readable names
    `problems`   (where, error) for the sources that did not
    `rows`       how many rows the sweep found in total
    `filtered`   how many survive the current filter (-1 when there is none)
    """
    if filtered >= 0 and rows and not filtered:
        return Emptiness(
            kind=CLEAR,
            title=f"No {noun} match this filter",
            body=(f"{rows} {noun} were found, and the filter "
                  f"“{filter_text}” hides all of them."
                  if filter_text else
                  f"{rows} {noun} were found; the current filter hides them."),
            action="Clear the filter",
            answered=list(answered), problems=list(problems))

    if not installed:
        return Emptiness(
            kind=INSTALL,
            title="Nothing to manage on this machine yet",
            body=("No container engine or hypervisor is installed here. "
                  "kontainy can set one up and keep its settings in one "
                  "place."),
            action="Open Install",
            answered=list(answered), problems=list(problems))

    if problems and not answered:
        where, error = problems[0]
        # "Docker · default is installed, but did not answer" names the
        # context twice over. The engine is what the sentence is about;
        # which of its targets failed belongs in the line underneath.
        where = where.split(" \u00b7 ")[0]
        extra = (f" {len(problems) - 1} other source could not be read either."
                 if len(problems) == 2 else
                 f" {len(problems) - 1} other sources could not be read "
                 f"either." if len(problems) > 2 else "")
        return Emptiness(
            kind=START,
            title=f"{where} is installed, but did not answer",
            body=("Nothing could be listed, so this page is empty because "
                  "the question could not be asked — not because there "
                  f"is nothing here.{extra}"),
            hint=_first_line(error),
            action=f"Start {where}",
            answered=list(answered), problems=list(problems))

    where = _listed([name for name in answered])
    return Emptiness(
        kind=CREATE,
        title=f"No {noun} here yet",
        body=(f"{where} answered and {'hold' if len(answered) > 1 else 'holds'}"
              f" no {noun}." if where else f"Nothing holds any {noun} yet."),
        action="",
        answered=list(answered), problems=list(problems))


def incomplete_note(problems: list) -> str:
    """One line for a table that IS showing rows but is missing a source.

    ⚠️ Shown beside a populated table. Without it the page looks complete,
    and a user deletes "the last image" that is in fact one of four.
    """
    if not problems:
        return ""
    where = _listed([name for name, _ in problems])
    verb = "is" if len(problems) == 1 else "are"
    return (f"{where} {verb} missing from this list. "
            f"{plain(problems[0][1])}")
