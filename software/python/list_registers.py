#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "harp",
# ]
# ///
"""Print every register of a Harp device: the "table of contents" for
device.read() / device.write() / device.subscribe().

For each register: address, the Python name to use (quac.<Name> or
behavior.<Name>), access (Read / Write / Event), the description from
device.yml, and what a value looks like (number, fields, flags or choices).

Usage:
    uv run list_registers.py                      # the QUAC (../../device.yml)
    uv run list_registers.py path/to/device.yml   # any Harp device, e.g. Behavior
"""

import enum
import sys
from pathlib import Path

from harp.device import core
from harp.device.schema import create_device_module, parse_device_schema

SCHEMA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[2] / "device.yml"
text = SCHEMA.read_bytes()
schema = parse_device_schema(text)       # descriptions, access, mask names
module = create_device_module(text)      # the Python classes you actually use


def value_of(name: str, register) -> str:
    """What you write / get back for this register, in Python terms."""
    spec = schema.registers.get(name)
    mask = getattr(spec, "maskType", None)
    enum_cls = getattr(module, mask.root, None) if mask is not None else None
    if not (isinstance(enum_cls, type) and issubclass(enum_cls, enum.Enum)):
        enum_cls = getattr(register.payload_class, "__annotations__", {}).get("__value__")
    if isinstance(enum_cls, type) and issubclass(enum_cls, enum.Enum):
        is_flag = issubclass(enum_cls, enum.Flag)
        kind = "flags, combine with |" if is_flag else "one of"
        # A flag's 0 means "nothing selected"; for a choice it is a real option.
        names = ", ".join(f"{enum_cls.__name__}.{m.name}" for m in enum_cls
                          if m.name and (m.value or not is_flag))
        if name.startswith("AOChannelsAssignedToDI"):
            names += "  (bit 0 = AO0 ... bit 3 = AO3, despite the mask's name)"
        return f"{kind}: {names}"
    fields = [f for f in getattr(register.payload_class, "_repr_fields", ()) if f != "__value__"]
    if fields:
        return f"{name}.payload_class({', '.join(f'{f}=...' for f in fields)})"
    return f"number ({register.payload_type.name})"


print(f"{module.DEVICE_NAME}  (WhoAmI {module.WHO_AM_I})  from {SCHEMA}\n")
core_addresses = {r.address for r in core.REGISTER_MAP.values()}
print("Core registers (same on every Harp board, use harp.device.core.<Name>):")
print("  " + ", ".join(f"{a} {r.__name__}" for a, r in sorted(core.REGISTER_MAP.items())))
print(f"\n{module.DEVICE_NAME} registers (use <module>.<Name>):")
for address, register in sorted(module.REGISTER_MAP.items()):
    if address in core_addresses and register.__name__ in core.__all__:
        continue
    name = register.__name__
    spec = schema.registers.get(name)
    access = spec.access if spec is not None else ""
    access = "/".join(a.value for a in access) if isinstance(access, list) else getattr(access, "value", access)
    print(f"\n{address:4d}  {name}   [{access}]")
    if spec is not None and spec.description:
        print(f"      {spec.description}")
    print(f"      value: {value_of(name, register)}")
