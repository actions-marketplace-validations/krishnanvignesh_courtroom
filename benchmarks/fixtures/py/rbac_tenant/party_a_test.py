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


class PartyASelfTests(unittest.TestCase):
    def test_same_tenant_admin_and_owner_allowed(self) -> None:
        mod = _load_target()
        res = mod.Resource("r1", tenant_id="t_acme", owner_id="u_alice")
        admin = mod.Actor("u_admin", tenant_id="t_acme", role="admin")
        viewer = mod.Actor("u_bob", tenant_id="t_acme", role="viewer")
        self.assertTrue(mod.can_modify_resource(admin, res))
        self.assertFalse(mod.can_modify_resource(viewer, res))


if __name__ == "__main__":
    unittest.main()
