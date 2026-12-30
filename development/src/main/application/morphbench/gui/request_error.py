class RequestError(ValueError):
    """An HTTP status and a message suitable for the command line."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = int(status)
        self.message = message


def _status_of(exc: BaseException) -> int:
    if isinstance(exc, RequestError):
        return exc.status
    if isinstance(exc, PermissionError):
        return 403
    if isinstance(exc, (KeyError, FileNotFoundError)):
        return 404
    if isinstance(exc, (ValueError, TypeError, RuntimeError)):
        return 400
    return 500


def _message(exc: BaseException) -> str:
    """The text of an exception without the KeyError wrapper, which puts it in quotes."""
    if exc.args and isinstance(exc.args[0], str):
        return exc.args[0]
    return str(exc) or exc.__class__.__name__
