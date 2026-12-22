"""Order portable release versions, with the final release above its candidates."""


def number(version):
    base, separator, candidate = version.partition("-rc.")
    parts = tuple(map(int, base.split(".")))
    return (*parts, not separator, int(candidate) if separator else 0)
