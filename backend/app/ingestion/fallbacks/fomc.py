"""Calendario de reuniones programadas del FOMC a partir de un JSON local."""

from datetime import date
from importlib.resources import files

from pydantic import TypeAdapter

from .models import FomcMeeting


def fomc_meetings(start: date, end: date) -> list[FomcMeeting]:
    """Devuelve las reuniones que se solapan con el intervalo inclusivo [start, end]."""
    if start > end:
        raise ValueError("start debe ser anterior o igual a end")

    calendar = files(__package__).joinpath("fomc_calendar.json").read_bytes()
    meetings = TypeAdapter(list[FomcMeeting]).validate_json(calendar)
    return [meeting for meeting in meetings if meeting.start <= end and meeting.end >= start]
