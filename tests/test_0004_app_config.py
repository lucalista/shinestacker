import pytest
from unittest.mock import patch
import tempfile
from shinestacker.config.app_config import AppConfig
from shinestacker.config.constants import constants
from shinestacker.config.settings import Settings
from shinestacker.gui.project_model import ActionConfig


def test_singleton_instance():
    AppConfig._instance = None
    Settings._instance = None
    first = AppConfig.instance()
    second = AppConfig.instance()
    assert first is second


def test_direct_instantiation_raises_error():
    AppConfig._instance = None
    Settings._instance = None
    AppConfig.instance()
    with pytest.raises(RuntimeError):
        AppConfig()


def test_get_with_default():
    AppConfig._instance = None
    Settings._instance = None
    result = AppConfig.get("nonexistent_key", "default_value")
    assert result == "default_value"


def test_set_and_get():
    AppConfig._instance = None
    Settings._instance = None
    AppConfig.set("test_key", "test_value")
    result = AppConfig.get("test_key")
    assert result == "test_value"


def test_loads_defaults():
    with tempfile.TemporaryDirectory() as temp_dir:
        with patch('shinestacker.config.settings.QStandardPaths') as MockQStandardPaths, \
             patch('shinestacker.config.constants.constants') as mock_constants, \
             patch('shinestacker.config.gui_constants.gui_constants') as mock_gui_constants:
            MockQStandardPaths.writableLocation.return_value = temp_dir
            mock_constants.DEFAULT_EXPERT_OPTIONS = True
            mock_constants.DEFAULT_VIEW_STRATEGY = "default_view"
            mock_constants.DEFAULT_MAX_FWK_THREADS = 4
            mock_constants.DEFAULT_ALIGN_MAX_THREADS = 2
            mock_constants.DEFAULT_PY_MAX_THREADS = 1
            mock_gui_constants.DEFAULT_PAINT_REFRESH_TIME = 100
            mock_gui_constants.DEFAULT_DISPLAY_REFRESH_TIME = 200
            mock_gui_constants.DEFAULT_CURSOR_UPDATE_TIME = 50
            mock_gui_constants.DEFAULT_MIN_MOUSE_STEP_BRUSH_FRACTION = 0.1
            AppConfig._instance = None
            Settings._instance = None
            instance = AppConfig.instance()
            settings = Settings.instance()
            assert instance.config == settings.settings


@pytest.mark.parametrize("action_type", [constants.ACTION_FOCUSSTACK,
                                         constants.ACTION_FOCUSSTACKBUNCH])
def test_halo_defaults_for_new_actions(tmp_path, monkeypatch, action_type):
    monkeypatch.setattr(Settings, '_instance', None)
    monkeypatch.setattr(Settings, '_observers', [])
    monkeypatch.setattr(AppConfig, '_instance', None)
    monkeypatch.setattr(Settings, 'get_config_dir', lambda self: str(tmp_path))
    settings = Settings.instance()
    AppConfig.instance()
    expected = {'halo_reduction': True, 'halo_min_level': 2, 'halo_smoothing': 4.5}
    settings.set('pyramid_params', {**settings.get('pyramid_params'), **expected})
    settings.update()

    action = ActionConfig(action_type, {'name': 'stack'})
    assert {key: action.params[f'pyramid_{key}'] for key in expected} == expected
    override = ActionConfig(action_type, {'pyramid_halo_reduction': False})
    assert override.params['pyramid_halo_reduction'] is False
    old = ActionConfig.from_dict({'type_name': action_type, 'params': {'name': 'old'}}, 1)
    assert 'pyramid_halo_reduction' not in old.params
    assert 'pyramid_halo_reduction' not in old.clone().params

    Settings.reset_instance_only_for_testing()
    reloaded = Settings.instance()
    assert all(reloaded.get('pyramid_params')[key] == value for key, value in expected.items())
