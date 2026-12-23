class PipelineError(Exception):
    """An error whose message is meant to be shown to the client."""

    status = 502


class BadRequest(PipelineError):
    status = 400


class NotFound(PipelineError):
    status = 404


class Busy(PipelineError):
    status = 409


class Cancelled(Exception):
    """The job was cancelled while a subprocess was running."""
