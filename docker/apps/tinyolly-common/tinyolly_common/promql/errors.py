class PromQLError(Exception):
    """Bad query. `error_type` follows the Prometheus HTTP API (`bad_data`, `execution`, `timeout`)."""

    error_type = "bad_data"


class UnsupportedError(PromQLError):
    """Valid PromQL that this subset does not implement."""

    def __init__(self, what: str):
        super().__init__(f"unsupported: {what}")


class ExecutionError(PromQLError):
    error_type = "execution"


class QueryTimeout(PromQLError):
    error_type = "timeout"
