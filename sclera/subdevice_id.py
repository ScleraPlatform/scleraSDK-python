SUBDEVICE_ID_SEP = ":"


def build_subdevice_public_id(parent_id, external_id):
    return f"{parent_id}{SUBDEVICE_ID_SEP}{external_id}"
