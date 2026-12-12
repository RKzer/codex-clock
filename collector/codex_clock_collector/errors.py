"""Typed collector errors and stable exit codes.

Every failure carries a machine-readable ``kind`` plus a human message so the
log line alone is enough to locate the failing stage.
"""

from __future__ import annotations


class ExitCode:
    OK = 0
    INTERNAL = 1
    CONFIG = 2
    CLI_NOT_FOUND = 3
    APP_SERVER = 4
    NOT_LOGGED_IN = 5
    PARSE = 6
    UPLOAD = 7
    LOCKED = 8


class CollectorError(RuntimeError):
    exit_code = ExitCode.INTERNAL
    kind = "internal"

    def __init__(self, message: str, *, detail: str | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail

    def as_dict(self) -> dict[str, str | None]:
        return {"kind": self.kind, "message": self.message, "detail": self.detail}


class ConfigError(CollectorError):
    exit_code = ExitCode.CONFIG
    kind = "config"


class CodexNotFound(CollectorError):
    exit_code = ExitCode.CLI_NOT_FOUND
    kind = "codex_not_found"


class AgyNotFound(CollectorError):
    exit_code = ExitCode.CLI_NOT_FOUND
    kind = "agy_not_found"


class AppServerError(CollectorError):
    exit_code = ExitCode.APP_SERVER
    kind = "app_server"


class NotLoggedIn(AppServerError):
    exit_code = ExitCode.NOT_LOGGED_IN
    kind = "not_logged_in"


class RateLimitParseError(CollectorError):
    exit_code = ExitCode.PARSE
    kind = "rate_limit_parse"


class TimeUnitError(RateLimitParseError):
    kind = "time_unit"


class UploadError(CollectorError):
    exit_code = ExitCode.UPLOAD
    kind = "upload"


class LockError(CollectorError):
    exit_code = ExitCode.LOCKED
    kind = "locked"
