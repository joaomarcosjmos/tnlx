"""Identity of a tunnel within a catalog."""


def tunnel_key(row):
    return row["group"], row["service"]
