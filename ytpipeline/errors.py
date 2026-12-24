class PipelineError(Exception):
    """An error whose message is meant to be shown to the client.

    The message is English. code and params let the web UI translate it (see
    static/i18n, "error.<code>"); errors without a code are shown as they are.
    """

    status = 502

    def __init__(self, message: str, code: str | None = None, **params):
        super().__init__(message)
        self.code = code
        self.params = params

    def to_dict(self) -> dict:
        return {"error": str(self), "error_code": self.code, "error_params": self.params}


class BadRequest(PipelineError):
    status = 400


class NotFound(PipelineError):
    status = 404


class Busy(PipelineError):
    status = 409


class Cancelled(Exception):
    """The job was cancelled while a subprocess was running."""
