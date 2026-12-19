import os
import re
import sqlite3
import json
import hashlib

VERSION_RE = re.compile(r'^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$')
PACKAGE_NAME_RE = re.compile(r'^[a-z0-9][a-z0-9-]{0,63}$')
ID_RE = re.compile(r'^[A-Za-z0-9_.:-]{1,64}$')

def validate_version(v_str):
    if not isinstance(v_str, str):
        raise ValueError(f"Invalid version type: {type(v_str)}")
    m = VERSION_RE.match(v_str)
    if not m:
        raise ValueError(f"Invalid version format: {v_str}")
    return tuple(int(x) for x in m.groups())

def compare_versions(v1_str, v2_str):
    t1 = validate_version(v1_str)
    t2 = validate_version(v2_str)
    if t1 < t2:
        return -1
    elif t1 > t2:
        return 1
    else:
        return 0

def validate_package_name(name):
    if not isinstance(name, str) or not PACKAGE_NAME_RE.match(name):
        raise ValueError(f"Invalid package name: {name}")
    return name

def validate_id(id_str):
    if not isinstance(id_str, str) or not ID_RE.match(id_str):
        raise ValueError(f"Invalid ID: {id_str}")
    return id_str

class VersionRange:
    def __init__(self, introduced, fixed):
        if introduced is not None:
            validate_version(introduced)
        if fixed is not None:
            validate_version(fixed)
        if introduced is not None and fixed is not None:
            if compare_versions(introduced, fixed) >= 0:
                raise ValueError("Introduced version must be older than fixed version")
        self.introduced = introduced
        self.fixed = fixed

    def contains(self, v_str):
        validate_version(v_str)
        if self.introduced is not None:
            if compare_versions(v_str, self.introduced) < 0:
                return False
        if self.fixed is not None:
            if compare_versions(v_str, self.fixed) >= 0:
                return False
        return True

    def to_dict(self):
        return {"introduced": self.introduced, "fixed": self.fixed}
