import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from shinestacker.app.settings_dialog import SettingsDialog
from shinestacker.config.app_config import AppConfig
from shinestacker.config.constants import constants
from shinestacker.config.defaults import DEFAULTS
from shinestacker.config.settings import Settings
from shinestacker.gui.action_config_dialog import ActionConfigDialog
from shinestacker.gui.project_converter import ProjectConverter
from shinestacker.gui.project_model import ActionConfig


@pytest.fixture
def settings_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, '_instance', None)
    monkeypatch.setattr(Settings, '_observers', [])
    monkeypatch.setattr(AppConfig, '_instance', None)
    monkeypatch.setattr(Settings, 'get_config_dir', lambda self: str(tmp_path))
    return Settings.instance()


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    return QApplication.instance() or QApplication([])


def halo_parameters(dialog):
    return {param.key: param for group, params in dialog.project_parameters
            if group == 'Focus Stacking - Pyramid' for param in params}


def test_halo_settings_persist_and_reset(settings_environment, app):
    settings = settings_environment
    app_config = AppConfig.instance()
    dialog = SettingsDialog()
    fields = halo_parameters(dialog)
    assert 'may reduce detail' in fields['halo_reduction'].label
    assert 'may reduce detail' in fields['halo_reduction'].widget.toolTip()
    assert {key: field.get_value() for key, field in fields.items()} == {
        key: DEFAULTS['pyramid_params'][key] for key in fields}

    fields['halo_reduction'].set_value(True)
    fields['halo_min_level'].set_value(3)
    fields['halo_smoothing'].set_value(2.5)
    dialog.accept()
    expected = {'halo_reduction': True, 'halo_min_level': 3, 'halo_smoothing': 2.5}
    assert json.loads(Path(settings.get_file_path()).read_text(encoding='utf-8'))['settings'][
        'pyramid_params'] == expected
    assert all(app_config.config['pyramid_params'][key] == value
               for key, value in expected.items())

    Settings.reset_instance_only_for_testing()
    reloaded = Settings.instance()
    assert all(reloaded.get('pyramid_params')[key] == value for key, value in expected.items())
    reopened = SettingsDialog()
    fields = halo_parameters(reopened)
    assert {key: field.get_value() for key, field in fields.items()} == expected
    reopened.reset_to_defaults()
    assert {key: field.get_value() for key, field in fields.items()} == {
        key: DEFAULTS['pyramid_params'][key] for key in fields}
    reopened.accept()
    assert 'pyramid_params' not in json.loads(
        Path(reloaded.get_file_path()).read_text(encoding='utf-8'))['settings']


@pytest.mark.parametrize('action_type', [constants.ACTION_FOCUSSTACK,
                                         constants.ACTION_FOCUSSTACKBUNCH])
def test_halo_settings_apply_to_new_actions(settings_environment, action_type, app):
    settings = settings_environment
    config = AppConfig.instance()
    expected = {'halo_reduction': True, 'halo_min_level': 2, 'halo_smoothing': 4.5}
    settings.set('pyramid_params', {**settings.get('pyramid_params'), **expected})
    settings.update()
    action = ActionConfig(action_type, {'name': 'stack'})
    assert {key: action.params[f'pyramid_{key}'] for key in expected} == expected
    stack = ProjectConverter(None).action(action).stack_algo
    assert stack.halo_params == expected
    assert config.get('pyramid_params')['halo_reduction'] is True

    override = ActionConfig(action_type, {'pyramid_halo_reduction': False})
    assert override.params['pyramid_halo_reduction'] is False
    dialog = ActionConfigDialog(override, '.')
    fields = dialog.configurator.get_builder().fields
    assert 'may reduce detail' in fields['pyramid_halo_reduction']['label']
    assert 'may reduce detail' in fields['pyramid_halo_reduction']['widget'].toolTip()
    assert not fields['pyramid_halo_reduction']['widget'].isChecked()
    dialog.reset_to_defaults()
    assert fields['pyramid_halo_reduction']['widget'].isChecked()
    assert fields['pyramid_halo_min_level']['widget'].value() == 2
    assert fields['pyramid_halo_smoothing']['widget'].value() == 4.5
    old = ActionConfig.from_dict({'type_name': action_type, 'params': {'name': 'old'}}, 1)
    assert 'pyramid_halo_reduction' not in old.params
    assert 'pyramid_halo_reduction' not in old.clone().params
