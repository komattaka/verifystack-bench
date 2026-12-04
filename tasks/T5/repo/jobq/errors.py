"""Exceptions raised by jobq."""


class JobqError(Exception):
    """Base class of every jobq error."""


class UnknownJob(JobqError):
    """No job with the given id."""


class StateError(JobqError):
    """Persisted queue state cannot be used."""
