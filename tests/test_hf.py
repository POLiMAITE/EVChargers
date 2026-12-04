"""HFStorage con un API falso: comprueba el agrupado en commits y el estado reconstruido."""
from datetime import datetime, timezone
from core import cdc
from core.storage import HFStorage


class FakeApi:
    def __init__(self): self.commits = []
    def create_commit(self, repo, ops, repo_type, commit_message): self.commits.append(ops)
    def list_repo_tree(self, *a, **k): return iter(())


def test_one_commit_per_flush_and_chunking():
    api = FakeApi(); st = HFStorage("u/r", "t", api=api)
    for i in range(170): st.put(f"a/{i}.bin", b"x")
    st.delete("a/0.bin")
    st.flush()
    assert [len(c) for c in api.commits] == [80, 80, 10]
    assert st.pending == {}


def test_state_reconstructed_from_keyframe_and_events():
    api = FakeApi(); st = HFStorage("u/r", "t", api=api)
    st._download = lambda k: None  # nada en el repo remoto
    t = lambda m: datetime(2026, 12, 4, 0, m, tzinfo=timezone.utc)
    assert cdc.write_cycle(st, "x", "NL", {"a": (1, "AVAILABLE"), "b": (1, "AVAILABLE")}, "r1", t(0)) == 2
    assert cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING"), "b": (1, "AVAILABLE")}, "r2", t(15)) == 1
    assert cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING"), "b": (1, "AVAILABLE")}, "r3", t(30)) == 0
    assert cdc.write_cycle(st, "x", "NL", {"a": (1, "AVAILABLE"), "b": (1, "AVAILABLE")}, "r4", t(45)) == 1
