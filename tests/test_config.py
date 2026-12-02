from clothosdb.config import Settings


def test_default_runtime_data_is_outside_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("CLOTHOSDB_DATA_DIR", "CLOTOSDB_DATA_DIR", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    assert not Settings.from_env().data_dir.is_relative_to(tmp_path)
