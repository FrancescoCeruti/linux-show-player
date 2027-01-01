from lisp.core.collections.dotdict import DotDict


def migrate(config: DotDict):
    if "show.indexColumn" in config:
        config.pop("show.indexColumn")
