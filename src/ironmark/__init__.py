"""ironmark: check-engine-light diagnostics for Volvos over an ELM327 USB adapter."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ironmark")
except PackageNotFoundError:  # running from a source checkout without install
    __version__ = "0.0.0"

__all__ = ["__version__"]
