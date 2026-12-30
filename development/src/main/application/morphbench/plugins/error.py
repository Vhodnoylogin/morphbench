class AddonError(ValueError):
    """An actionable registry error with a stable machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
