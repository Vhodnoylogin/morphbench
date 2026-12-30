class PpbError(ValueError):
    """Stable diagnostic for the CLI, SDK and translated editor."""

    def __init__(self, code, detail=""):
        self.code = code
        super().__init__(code + (" (" + str(detail) + ")" if detail else ""))
