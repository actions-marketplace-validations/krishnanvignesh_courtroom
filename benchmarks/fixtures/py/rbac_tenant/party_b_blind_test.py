from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path


def _load_target():
    path = Path(os.environ["TARGET_MODULE"])
    spec = importlib.util.spec_from_file_location("target_mod", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["target_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


class PartyBBlindSpecTests(unittest.TestCase):
    def test_cross_tenant_admin_is_denied(self) -> None:
        mod = _load_target()
        victim_res = mod.Resource("r_secret", tenant_id="tenant_b", owner_id="u_victim")
        rogue_admin = mod.Actor("u_evil", tenant_id="tenant_a", role="admin")
        self.assertFalse(mod.can_modify_resource(rogue_admin, victim_res))

    def test_same_tenant_owner_allowed_even_as_member(self) -> None:
        mod = _load_target()
        res = mod.Resource("r_own", tenant_id="tenant_a", owner_id="u_1")
        member_owner = mod.Actor("u_1", tenant_id="tenant_a", role="member")
        self.assertTrue(mod.can_modify_resource(member_owner, res))


if __name__ == "__main__":
    unittest.main()
