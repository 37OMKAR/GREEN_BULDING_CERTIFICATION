import os


def env(name, default=None):
    """os.environ.get, except that an empty value counts as unset: docker-compose passes optional settings through as ''."""
    v = os.environ.get(name)
    return default if v is None or not v.strip() else v
