import matplotlib

matplotlib.use('Agg')
import numpy as np
import pytest
from shinestacker.config.constants import constants
from shinestacker.algorithms.stack_framework import StackJob, CombinedActions
from shinestacker.algorithms.balance import BalanceFrames, LABCorrection
from shinestacker.algorithms.utils import bgr_to_lab


def test_tif_rgb_match():
    try:
        job = StackJob("job", "examples", input_path="input/img-tif", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_RGB,
                        corr_map=constants.BALANCE_MATCH_HIST,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-tif-balance-rgb-match",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_jpg_lumi():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_LUMI,
                        corr_map=constants.BALANCE_LINEAR,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-jpg-balance-lumi",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_tif_lumi():
    try:
        job = StackJob("job", "examples", input_path="input/img-tif", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_LUMI,
                        corr_map=constants.BALANCE_GAMMA,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-tif-balance-lumi",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_jpg_rgb():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_RGB,
                        corr_map=constants.BALANCE_LINEAR,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-jpg-balance-rgb",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_jpg_hsv():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_HSV,
                        corr_map=constants.BALANCE_LINEAR,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-jpg-balance-sv",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_jpg_hls():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_HLS,
                        corr_map=constants.BALANCE_LINEAR,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-jpg-balance-ls",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_jpg_lab():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg", callbacks='tqdm')
        job.add_action(
            CombinedActions(
                "balance",
                [
                    BalanceFrames(
                        channel=constants.BALANCE_LAB,
                        corr_map=constants.BALANCE_LINEAR,
                        plot_histograms=True,
                        plot_summary=True,
                    )
                ],
                output_path="output/img-jpg-balance-ls",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


@pytest.mark.parametrize(
    "corr_map",
    [
        constants.BALANCE_LINEAR,
        constants.BALANCE_GAMMA,
        constants.BALANCE_MATCH_HIST,
    ],
)
@pytest.mark.parametrize(
    "dtype,dark_range,ref_range,neutral_ab",
    [
        (np.uint8, (40, 120), (80, 200), 128),
        (np.uint16, (10000, 30000), (20000, 50000), 32768),
    ],
)
def test_lab_balance_preserves_chroma(corr_map, dtype, dark_range, ref_range, neutral_ab):
    class _DummyProcess:
        ref_idx = 0

    ramp_ref = np.linspace(ref_range[0], ref_range[1], 64, dtype=np.float64)
    ramp_dark = np.linspace(dark_range[0], dark_range[1], 64, dtype=np.float64)
    ref = np.broadcast_to(np.rint(ramp_ref).astype(dtype)[None, :, None], (64, 64, 3)).copy()
    dark = np.broadcast_to(np.rint(ramp_dark).astype(dtype)[None, :, None], (64, 64, 3)).copy()

    corr = LABCorrection(name="test", corr_map=corr_map, subsample=1)
    corr.process = _DummyProcess()
    corr.begin(ref, 2, 0)

    out = corr.apply_correction(1, dark)
    lab_ref = bgr_to_lab(ref)
    lab_out = bgr_to_lab(out)
    assert np.all(np.abs(lab_out[..., 1].astype(int) - neutral_ab) <= 1)
    assert np.all(np.abs(lab_out[..., 2].astype(int) - neutral_ab) <= 1)
    tol = 2.0 if dtype == np.uint8 else 512.0
    assert abs(float(lab_out[..., 0].mean()) - float(lab_ref[..., 0].mean())) <= tol
    assert corr.histogrammer.channels == 1


if __name__ == '__main__':
    test_tif_rgb_match()
    test_jpg_lumi()
    test_tif_lumi()
    test_jpg_rgb()
    test_jpg_hsv()
    test_jpg_hls()
    test_jpg_lab()
