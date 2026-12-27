"""Version and platform details, handy for bug reports."""
import sys

from pytube.version import __version__


def info() -> dict:
    """Return the platform, Python and pytube versions.

    :rtype: dict
    """
    return {
        "OS": sys.platform,
        "Python": sys.version,
        "Pytube": __version__,
    }
