class GeneratorError(Exception):
    """Base for every error this package raises on purpose."""


class InvalidUrlError(GeneratorError):
    pass


class FetchError(GeneratorError):
    def __init__(self, url, reason, cause=None):
        super().__init__(f"{reason}: {url}" + (f" ({cause})" if cause else ""))
        self.url, self.reason, self.cause = url, reason, cause


class PageStructureError(GeneratorError):
    pass


class NotationError(GeneratorError):
    def __init__(self, reason, detail=""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason, self.detail = reason, detail


class RenderError(GeneratorError):
    pass


class AssemblyError(GeneratorError):
    pass
