"""Errors with stable codes shared by TN-LX operations."""


class RequestError(Exception):
    """Report a stable error code across application boundaries."""


def require(condition, reason="invalid"):
    if not condition:
        raise RequestError(reason)
