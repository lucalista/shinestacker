from shinestacker.config.constants import constants
from shinestacker.algorithms.stack_framework import StackJob, CombinedActions
from shinestacker.algorithms.align import AlignFrames
from shinestacker.algorithms.balance import BalanceFrames


def test_hls_gamma():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg")
        job.add_action(
            CombinedActions(
                "align",
                [
                    AlignFrames(),
                    BalanceFrames(channel=constants.BALANCE_HLS, corr_map=constants.BALANCE_GAMMA),
                ],
                output_path="output/img-jpg-align-balance-ls",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_hsv():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg")
        job.add_action(
            CombinedActions(
                "align",
                [AlignFrames(), BalanceFrames(channel=constants.BALANCE_HSV)],
                output_path="output/img-jpg-align-balance-sv",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_rgb():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg")
        job.add_action(
            CombinedActions(
                "align",
                [AlignFrames(), BalanceFrames(channel=constants.BALANCE_RGB)],
                output_path="output/img-jpg-align-balance-rgb",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


def test_lumi():
    try:
        job = StackJob("job", "examples", input_path="input/img-jpg")
        job.add_action(
            CombinedActions(
                "align",
                [AlignFrames(), BalanceFrames(channel=constants.BALANCE_LUMI)],
                output_path="output/img-jpg-align-balance-lumi",
                delete_output_at_end=True,
            )
        )
        job.run()
    except Exception:
        assert False


if __name__ == '__main__':
    test_hls_gamma()
    test_hsv()
    test_rgb()
    test_lumi()
