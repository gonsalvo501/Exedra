import pytest


@pytest.fixture(autouse=True)
def _isolate_umbral_data_dir(tmp_path, monkeypatch):
    """Ensure no test ever writes dummy games/settings to the user's live Umbral data folder."""
    monkeypatch.setenv("UMBRAL_DATA_DIR", str(tmp_path / "umbral_test_data"))
