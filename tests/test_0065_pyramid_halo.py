# pylint: disable=C0114, C0116, E1101
import glob
import logging
import os
from unittest.mock import MagicMock
import cv2
import numpy as np
import pytest
from shinestacker.config.defaults import DEFAULTS
from shinestacker.algorithms.pyramid import PyramidStack
from shinestacker.algorithms.pyramid_tiles import PyramidTilesStack
from shinestacker.algorithms.pyramid_auto import PyramidAutoStack


def prepare(stack, paths):
    stack.process = MagicMock()
    stack.print_message = MagicMock()
    stack.check_running = MagicMock()
    stack.init(paths)
    if isinstance(stack, PyramidTilesStack):
        stack.check_disk_space_before_processing = MagicMock()
        stack._check_disk_space = MagicMock()
    return stack


def write_frames(tmp_path, frames):
    paths = []
    for i, frame in enumerate(frames):
        path = str(tmp_path / f"frame{i}.tif")
        assert cv2.imwrite(path, frame)
        paths.append(path)
    return paths


def defocus_stack(shape=(96, 112), dtype=np.uint16, sharp_index=2, n_frames=4):
    rng = np.random.default_rng(3)
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    disk = (np.hypot(yy - h / 2, xx - w / 2) < min(h, w) / 4).astype(np.float32)
    texture = rng.uniform(0.6, 1.0, (h, w)).astype(np.float32)
    scale = np.iinfo(dtype).max
    sharp = (0.1 + 0.8 * disk * texture) * scale
    sharp = np.repeat(sharp[..., None], 3, axis=2)
    frames = []
    for i in range(n_frames):
        sigma = 0.5 + 2.5 * abs(i - sharp_index)
        frame = sharp if i == sharp_index else cv2.GaussianBlur(sharp, (0, 0), sigma)
        frames.append(np.clip(np.rint(frame), 0, scale).astype(dtype))
    return frames


def test_halo_defaults():
    params = DEFAULTS['pyramid_params']
    assert params['halo_reduction'] is False
    stack = PyramidStack()
    assert stack.halo_reduction is False
    assert stack.halo_min_level == params['halo_min_level']
    assert stack.halo_smoothing == params['halo_smoothing']


@pytest.mark.parametrize("channels", [1, 3, 4])
def test_fuse_by_support_takes_highest_support_first_on_ties(channels):
    rng = np.random.default_rng(0)
    shape = (9, 11) if channels == 1 else (9, 11, channels)
    images = [rng.normal(size=shape).astype(np.float32) for _ in range(3)]
    supports = [rng.integers(0, 3, (9, 11)).astype(np.float32) for _ in range(3)]
    fused = PyramidStack.fuse_by_support(images, supports)
    best = np.argmax(np.stack(supports), axis=0)  # argmax: first index on ties
    expected = np.stack(images)[best, np.arange(9)[:, None], np.arange(11)]
    np.testing.assert_array_equal(fused, expected)
    assert fused.dtype == images[0].dtype


@pytest.mark.parametrize("min_level", [0, 1, 3])
def test_focus_support_pyramid_levels_and_shapes(min_level):
    stack = PyramidStack(halo_reduction=True, halo_min_level=min_level)
    img = np.random.default_rng(1).uniform(0, 255, (67, 81, 3)).astype(np.float32)
    laplacian = stack.single_image_laplacian(img, 4)[::-1]
    support = stack.focus_support_pyramid(laplacian)
    assert sorted(support) == list(range(min_level, len(laplacian)))
    for level, sup in support.items():
        assert sup.shape == laplacian[level].shape[:2]
        assert sup.dtype == np.float32
        assert np.all(sup >= 0)


def test_halo_off_uses_energy_selection_on_all_levels(tmp_path):
    paths = write_frames(tmp_path, defocus_stack())
    stack = prepare(PyramidStack(min_size=16, halo_reduction=False), paths)
    stack.fuse_by_support = MagicMock(side_effect=AssertionError("support fusion used"))
    stack.focus_support_pyramid = MagicMock(side_effect=AssertionError("support computed"))
    stack.focus_stack()


def test_halo_enabled_changes_coarse_selection(tmp_path):
    paths = write_frames(tmp_path, defocus_stack())
    stack = prepare(PyramidStack(min_size=16, halo_reduction=True), paths)
    stack.fuse_by_support = MagicMock(wraps=stack.fuse_by_support)
    stack.focus_stack()
    assert stack.fuse_by_support.called


@pytest.mark.parametrize("stack_class", [PyramidStack, PyramidTilesStack])
@pytest.mark.parametrize("enabled", [False, True])
def test_halo_reduction_warning(tmp_path, stack_class, enabled):
    paths = write_frames(tmp_path, defocus_stack(n_frames=2, sharp_index=1))
    stack = prepare(stack_class(min_size=16, halo_reduction=enabled), paths)
    stack.focus_stack()
    warnings = [call for call in stack.print_message.call_args_list
                if call.kwargs.get('level') == logging.WARNING
                and 'may reduce detail' in call.args[0]]
    assert len(warnings) == int(enabled)


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16])
def test_halo_reduction_reproduces_sharp_frame(tmp_path, dtype):
    frames = defocus_stack(dtype=dtype)
    paths = write_frames(tmp_path, frames)
    stack = prepare(PyramidStack(min_size=16, halo_reduction=True), paths)
    result = stack.focus_stack().astype(np.float64)
    sharp = frames[2].astype(np.float64)
    scale = np.iinfo(dtype).max
    assert result.shape == sharp.shape and result.dtype == np.float64
    assert np.abs(result - sharp).mean() < 0.01 * scale


@pytest.mark.parametrize("tiled_levels", [1, 2, 10])
@pytest.mark.parametrize("threads", [1, 2])
@pytest.mark.parametrize("min_level", [0, 1, 2])
def test_tiled_halo_reduction_matches_memory(tmp_path, tiled_levels, threads, min_level):
    rng = np.random.default_rng(5)
    frames = [rng.integers(0, 65536, (71, 83, 3), dtype=np.uint16) for _ in range(3)]
    paths = write_frames(tmp_path, frames)
    kwargs = {'min_size': 16, 'halo_reduction': True, 'halo_min_level': min_level}
    memory = prepare(PyramidStack(**kwargs), paths)
    tiled = PyramidTilesStack(tile_size=19, n_tiled_layers=tiled_levels,
                              max_threads=threads, **kwargs)
    tiled.num_threads = threads
    tiled.temp_dir_path = str(tmp_path / "tiles")
    os.makedirs(tiled.temp_dir_path)
    tiled.temp_dir_manager = None
    prepare(tiled, paths)
    np.testing.assert_array_equal(tiled.focus_stack(), memory.focus_stack())
    assert glob.glob(os.path.join(tiled.temp_dir_path, '*.npy')) == []


def test_halo_reduction_supports_alpha(tmp_path):
    rgb = defocus_stack(dtype=np.uint8)
    frames = [np.concatenate([f, np.full(f.shape[:2] + (1,), 255, np.uint8)], axis=2)
              for f in rgb]
    paths = []
    for i, frame in enumerate(frames):
        path = str(tmp_path / f"frame{i}.png")
        assert cv2.imwrite(path, frame)
        paths.append(path)
    stack = prepare(PyramidStack(min_size=16, halo_reduction=True), paths)
    result = stack.focus_stack()
    assert result.shape == frames[0].shape
    assert np.all(result[..., 3] == 255)


def test_auto_stack_passes_halo_parameters():
    auto = PyramidAutoStack(halo_reduction=True, halo_min_level=2, halo_smoothing=3.0)
    assert auto.halo_params == {
        'halo_reduction': True, 'halo_min_level': 2, 'halo_smoothing': 3.0}


def test_tiled_disk_estimate_includes_support_maps(tmp_path):
    def estimate(halo):
        pts = PyramidTilesStack(tile_size=16, n_tiled_layers=2, halo_reduction=halo)
        pts.shape = (129, 135)
        pts.n_levels = 3
        pts.filenames = ['first', 'second']
        pts.temp_dir_path = str(tmp_path)
        pts.print_message = MagicMock()
        return pts.calculate_max_disk_space_required()
    assert estimate(True) > estimate(False)
