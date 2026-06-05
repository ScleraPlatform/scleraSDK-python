def normalize_sync_opts(opts=None):
    return {"sync": opts.get("sync", True) is not False if opts else True}


def normalize_register_opts(opts=None):
    if not opts:
        return {"sync": True, "replace": True}
    return {
        "sync": opts.get("sync", True) is not False,
        "replace": opts.get("replace", True) is not False,
    }
