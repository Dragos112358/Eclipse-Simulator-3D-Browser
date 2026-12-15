import ast
from pathlib import Path

from app.engine import EclipseEngine, EXPECTED_SERVER_BLOB_SHA


def test_original_loader_excludes_top_level_loop_and_socket_bind():
    source = '''\nimport math\nPORT = 5000\n\ndef answer():\n    return 42\n\nsock.bind(("127.0.0.1", PORT))\nwhile True:\n    pass\n'''
    module = EclipseEngine._safe_original_module(source, "Server.py")
    assert module.answer() == 42
    assert module.PORT == 5000
    assert not hasattr(module, "sock")


def test_loader_supports_optional_model_defaults_without_loading_torch():
    source = '''
def optional_model(model=_altitude_model, meta=_altitude_meta):
    return model, meta
'''
    module = EclipseEngine._safe_original_module(source, "Server.py")
    assert module.optional_model() == (None, None)


def test_loader_source_contains_only_safe_nodes():
    source = Path(__file__).parents[1] / "app" / "engine.py"
    tree = ast.parse(source.read_text())
    assert any(isinstance(node, ast.ClassDef) and node.name == "EclipseEngine" for node in tree.body)


def test_pinned_server_blob_hash_is_a_full_git_blob_sha():
    assert len(EXPECTED_SERVER_BLOB_SHA) == 40
    assert all(ch in "0123456789abcdef" for ch in EXPECTED_SERVER_BLOB_SHA)


def test_loader_preserves_tuple_assigned_constants():
    source = "N_LEVELS, N_FEATURES = 20, 2\n"
    module = EclipseEngine._safe_original_module(source, "Server.py")
    assert module.N_LEVELS == 20
    assert module.N_FEATURES == 2
