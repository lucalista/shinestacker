import pytest
import numpy as np
import cv2
from unittest.mock import MagicMock, patch
from shinestacker.config.constants import constants
from shinestacker.core.exceptions import InvalidOptionError
from shinestacker.algorithms.transform_estimate import (
    find_transform,
    rescale_transform,
    TransformationExtractor,
    warp_perspective,
    warp_perspective_channelwise,
    find_transform_phase_correlation,
    plot_matches,
    check_homography_distortion,
    decompose_affine_matrix,
    AFFINE_THRESHOLDS,
    HOMOGRAPHY_THRESHOLDS,
    refit_irls,
)


def test_find_transform_invalid_method():
    src_pts = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    dst_pts = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    subsample = 1
    with pytest.raises(InvalidOptionError):
        find_transform(src_pts, dst_pts, subsample, method='INVALID_METHOD')


def test_find_transform_invalid_transform():
    src_pts = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    dst_pts = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    subsample = 1
    with pytest.raises(InvalidOptionError):
        find_transform(src_pts, dst_pts, subsample, transform='INVALID_TRANSFORM')


def test_rescale_transform_invalid_type():
    m = np.eye(3)
    result = rescale_transform(m, 100, 100, 50, 50, 2, 'INVALID_TYPE')
    assert result == 0


def test_apply_alignment_transform_invalid_border_mode():
    align_config = {'border_mode': 'INVALID_MODE', 'transform': 'rigid', 'border_value': 0}
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.ones((100, 100, 3), dtype=np.uint8)
    img_ref = np.ones((100, 100, 3), dtype=np.uint8)
    m = np.float32([[1, 0, 0], [0, 1, 0]])
    with pytest.raises(InvalidOptionError):
        extractor.apply_alignment_transform(img_0, img_ref, m)


def test_extract_transformation_insufficient_matches_no_fallback():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': False,
        'abort_abnormal': False,
    }
    extractor = TransformationExtractor(alignment_config, None, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = False
    match_result.n_good_matches.return_value = 5
    callbacks = {'warning': MagicMock()}
    result = extractor.extract_transformation(match_result, None, None, 1, (100, 100), callbacks)
    assert result[0] is None
    callbacks['warning'].assert_called_once()


def test_extract_transformation_phase_correlation_fallback():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': False,
    }
    extractor = TransformationExtractor(alignment_config, None, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = False
    match_result.n_good_matches.return_value = 5
    callbacks = {'warning': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch(
        'shinestacker.algorithms.transform_estimate.find_transform_phase_correlation'
    ) as mock_phase:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            mock_phase.return_value = np.float32([[1, 0, 0], [0, 1, 0]])
            mock_check.return_value = (True, "Valid", None)
            result = extractor.extract_transformation(
                match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
            )
    assert result[1]
    callbacks['warning'].assert_called_once_with(
        "only 5 < 10 matches found, using phase correlation as fallback"
    )


def test_extract_transformation_valid_phase_correlation():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': False,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = False
    match_result.n_good_matches.return_value = 5
    callbacks = {'warning': MagicMock(), 'matches_message': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch(
        'shinestacker.algorithms.transform_estimate.find_transform_phase_correlation'
    ) as mock_phase:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            mock_phase.return_value = np.float32([[1, 0, 0], [0, 1, 0]])
            mock_check.return_value = (True, "Valid", None)
            result = extractor.extract_transformation(
                match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
            )
    assert result[0] is not None
    assert result[1]
    callbacks['warning'].assert_called_once_with(
        "only 5 < 10 matches found, using phase correlation as fallback"
    )


def test_extract_transformation_phase_correlation_fails():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': False,
    }
    extractor = TransformationExtractor(alignment_config, None, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = False
    match_result.n_good_matches.return_value = 5
    callbacks = {'warning': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch(
        'shinestacker.algorithms.transform_estimate.find_transform_phase_correlation'
    ) as mock_phase:
        mock_phase.return_value = None
        result = extractor.extract_transformation(
            match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
        )
    assert result[0] is None
    assert result[1]
    assert callbacks['warning'].call_count == 2


def test_extract_transformation_valid_matches():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': False,
        'align_method': 'RANSAC',
        'rans_threshold': 3.0,
        'max_iters': 1000,
        'align_confidence': 95,
        'refine_iters': 10,
        'compute_rans_quality': False,
        'rans_inlier_fraction_threshold': 0.9,
        'rans_avg_error_threshold': 0.2,
        'rans_max_error_threshold': 3,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = True
    match_result.n_good_matches.return_value = 15
    match_result.get_src_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    match_result.get_dst_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    callbacks = {'warning': MagicMock(), 'matches_message': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch('shinestacker.algorithms.transform_estimate.find_transform') as mock_find:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            mock_find.return_value = (np.float32([[1, 0, 0], [0, 1, 0]]), np.array([1, 1, 1]), {})
            mock_check.return_value = (True, "Valid", None)
            result = extractor.extract_transformation(
                match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
            )
    assert result[0] is not None
    callbacks['matches_message'].assert_called_once_with(15)


def test_extract_transformation_invalid_transform():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': False,
        'align_method': 'RANSAC',
        'rans_threshold': 3.0,
        'max_iters': 1000,
        'align_confidence': 95,
        'refine_iters': 10,
        'compute_rans_quality': False,
        'rans_inlier_fraction_threshold': 0.9,
        'rans_avg_error_threshold': 0.2,
        'rans_max_error_threshold': 3,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = True
    match_result.n_good_matches.return_value = 15
    match_result.get_src_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    match_result.get_dst_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    callbacks = {'warning': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch('shinestacker.algorithms.transform_estimate.find_transform') as mock_find:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            mock_find.return_value = (np.float32([[2, 0, 0], [0, 2, 0]]), np.array([1, 1, 1]), {})
            mock_check.return_value = (False, "Invalid transform", None)
            result = extractor.extract_transformation(
                match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
            )
    assert result[0] is None
    callbacks['warning'].assert_called_once_with(
        "invalid transformation: Invalid transform, alignment failed"
    )


def test_apply_alignment_transform_invalid_matrix_shapes():
    align_config = {
        'border_mode': constants.BORDER_CONSTANT,
        'transform': constants.ALIGN_RIGID,
        'border_value': 0,
        'border_blur': 5,
    }
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.ones((100, 100, 3), dtype=np.uint8)
    img_ref = np.ones((100, 100, 3), dtype=np.uint8)
    m_wrong_rigid = np.eye(3)
    callbacks = {'warning': MagicMock()}
    result = extractor.apply_alignment_transform(img_0, img_ref, m_wrong_rigid, callbacks)
    assert result is None
    callbacks['warning'].assert_called_once()


def test_extract_transformation_abort_abnormal():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': True,
        'abort_abnormal': True,
        'align_method': 'RANSAC',
        'rans_threshold': 3.0,
        'max_iters': 1000,
        'align_confidence': 95,
        'refine_iters': 10,
        'compute_rans_quality': False,
        'rans_inlier_fraction_threshold': 0.9,
        'rans_avg_error_threshold': 0.2,
        'rans_max_error_threshold': 3,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = True
    match_result.n_good_matches.return_value = 15
    match_result.get_src_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    match_result.get_dst_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    callbacks = {'warning': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    with patch('shinestacker.algorithms.transform_estimate.find_transform') as mock_find:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            mock_find.return_value = (np.float32([[2, 0, 0], [0, 2, 0]]), np.array([1, 1, 1]), {})
            mock_check.return_value = (False, "Invalid transform", None)
            with pytest.raises(RuntimeError):
                extractor.extract_transformation(
                    match_result, img_ref_sub, img_0_sub, 1, (100, 100), callbacks
                )


def test_extract_transformation_with_plot_path():
    alignment_config = {
        'transform': 'rigid',
        'min_good_matches': 10,
        'phase_corr_fallback': False,
        'abort_abnormal': False,
        'align_method': 'RANSAC',
        'rans_threshold': 3.0,
        'max_iters': 1000,
        'align_confidence': 95,
        'refine_iters': 10,
        'compute_rans_quality': False,
        'rans_inlier_fraction_threshold': 0.9,
        'rans_avg_error_threshold': 0.2,
        'rans_max_error_threshold': 3,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, None)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = True
    match_result.n_good_matches.return_value = 15
    match_result.get_src_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    match_result.get_dst_points.return_value = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
    match_result.kp_ref = []
    match_result.kp_0 = []
    match_result.good_matches = []
    callbacks = {'warning': MagicMock(), 'save_plot': MagicMock()}
    img_ref_sub = np.ones((50, 50, 3), dtype=np.uint8)
    img_0_sub = np.ones((50, 50, 3), dtype=np.uint8)
    plot_manager = MagicMock()
    with patch('shinestacker.algorithms.transform_estimate.find_transform') as mock_find:
        with patch('shinestacker.algorithms.transform_estimate.check_transform') as mock_check:
            with patch('shinestacker.algorithms.transform_estimate.plot_matches') as mock_plot:
                mock_find.return_value = (
                    np.float32([[1, 0, 0], [0, 1, 0]]),
                    np.array([1, 1, 1]),
                    {},
                )
                mock_check.return_value = (True, "Valid", None)
                extractor.extract_transformation(
                    match_result,
                    img_ref_sub,
                    img_0_sub,
                    1,
                    (100, 100),
                    callbacks,
                    "test_plot.png",
                    plot_manager,
                )
                mock_plot.assert_called_once()
                callbacks['save_plot'].assert_called_once_with("test_plot.png", tag="matches")


def test_find_transform_phase_correlation_identical_images():
    img_ref = np.random.randint(0, 256, (100, 100), dtype=np.uint8)
    img_0 = img_ref.copy()
    m = find_transform_phase_correlation(img_ref, img_0)
    assert m is not None
    assert m.shape == (2, 3)
    assert abs(m[0, 0] - 1.0) < 0.01
    assert abs(m[1, 1] - 1.0) < 0.01
    assert abs(m[0, 2]) < 1.0
    assert abs(m[1, 2]) < 1.0


def test_find_transform_phase_correlation_color_images():
    img_ref = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    img_0 = img_ref.copy()
    m = find_transform_phase_correlation(img_ref, img_0)
    assert m is not None
    assert m.shape == (2, 3)
    assert abs(m[0, 0] - 1.0) < 0.01
    assert abs(m[1, 1] - 1.0) < 0.01
    assert abs(m[0, 2]) < 1.0
    assert abs(m[1, 2]) < 1.0


def test_rescale_transform_rigid():
    m = np.array([[1.0, 0.0, 10.0], [0.0, 1.0, 5.0]], dtype=np.float32)
    result = rescale_transform(m, 200, 200, 100, 100, 2, constants.ALIGN_RIGID)
    assert result is not None
    assert result.shape == (2, 3)
    assert abs(result[0, 2] - 20.0) < 0.001
    assert abs(result[1, 2] - 10.0) < 0.001


def test_plot_matches():
    msk = np.array([1, 1, 0], dtype=np.uint8)
    img_ref_sub = np.random.randint(0, 256, (50, 50, 3), dtype=np.uint8)
    img_0_sub = np.random.randint(0, 256, (50, 50, 3), dtype=np.uint8)
    kp_ref = [cv2.KeyPoint(10, 10, 5), cv2.KeyPoint(20, 20, 5), cv2.KeyPoint(30, 30, 5)]
    kp_0 = [cv2.KeyPoint(15, 15, 5), cv2.KeyPoint(25, 25, 5), cv2.KeyPoint(35, 35, 5)]
    good_matches = [cv2.DMatch(0, 0, 0, 0), cv2.DMatch(1, 1, 0, 0), cv2.DMatch(2, 2, 0, 0)]
    plot_path = "test_plot.png"
    plot_manager = MagicMock()
    plot_matches(msk, img_ref_sub, img_0_sub, kp_ref, kp_0, good_matches, plot_path, plot_manager)
    plot_manager.save_plot.assert_called_once()
    plot_matches(msk, img_ref_sub, img_0_sub, kp_ref, kp_0, good_matches, plot_path, None)
    plot_matches(msk, img_ref_sub, img_0_sub, kp_ref, kp_0, [], plot_path, plot_manager)
    with patch('cv2.drawMatches') as mock_draw:
        mock_draw.return_value = None
        plot_matches(
            msk, img_ref_sub, img_0_sub, kp_ref, kp_0, good_matches, plot_path, plot_manager
        )


def test_apply_alignment_transform_rigid_valid():
    align_config = {
        'border_mode': constants.BORDER_CONSTANT,
        'transform': constants.ALIGN_RIGID,
        'border_value': 0,
        'border_blur': 5,
    }
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    img_ref = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    m = np.float32([[1, 0, 10], [0, 1, 5]])
    result = extractor.apply_alignment_transform(img_0, img_ref, m)
    assert result is not None
    assert result.shape == img_ref.shape


def test_apply_alignment_transform_homography_valid():
    align_config = {
        'border_mode': constants.BORDER_CONSTANT,
        'transform': constants.ALIGN_HOMOGRAPHY,
        'border_value': 0,
        'border_blur': 5,
    }
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    img_ref = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    m = np.eye(3, dtype=np.float32)
    result = extractor.apply_alignment_transform(img_0, img_ref, m)
    assert result is not None
    assert result.shape == img_ref.shape


def test_apply_alignment_transform_border_replicate_blur():
    align_config = {
        'border_mode': constants.BORDER_REPLICATE_BLUR,
        'transform': constants.ALIGN_RIGID,
        'border_value': 0,
        'border_blur': 5,
    }
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    img_ref = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    m = np.float32([[1, 0, 10], [0, 1, 5]])
    callbacks = {'blur_message': MagicMock()}
    result = extractor.apply_alignment_transform(img_0, img_ref, m, callbacks)
    assert result is not None
    assert result.shape == img_ref.shape
    callbacks['blur_message'].assert_called_once()


def test_apply_alignment_transform_estimation_message():
    align_config = {
        'border_mode': constants.BORDER_CONSTANT,
        'transform': constants.ALIGN_RIGID,
        'border_value': 0,
        'border_blur': 5,
    }
    extractor = TransformationExtractor(align_config, None, None)
    img_0 = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    img_ref = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)
    m = np.float32([[1, 0, 10], [0, 1, 5]])
    callbacks = {'estimation_message': MagicMock()}
    result = extractor.apply_alignment_transform(img_0, img_ref, m, callbacks)
    assert result is not None
    callbacks['estimation_message'].assert_called_once()


def test_decompose_affine_matrix_complex():
    angle = 30
    scale_x, scale_y = 1.5, 0.8
    tx, ty = 25.0, -15.0
    angle_rad = np.radians(angle)
    cos_a = np.cos(angle_rad)
    sin_a = np.sin(angle_rad)
    m = np.array(
        [[scale_x * cos_a, scale_x * sin_a, tx], [-scale_y * sin_a, scale_y * cos_a, ty]],
        dtype=np.float64,
    )
    scales, rotation, shear, translation = decompose_affine_matrix(m)
    assert abs(scales[0] - scale_x) < 1e-10
    assert abs(scales[1] - scale_y) < 1e-10
    assert abs(rotation - angle) < 1e-10
    assert abs(shear) < 1e-10
    assert abs(translation[0] - tx) < 1e-10
    assert abs(translation[1] - ty) < 1e-10


def test_check_homography_distortion_complex():
    m = np.array([[1.0, 0.2, 10.0], [0.1, 0.9, 5.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    img_shape = (100, 100)
    is_valid, reason, result = check_homography_distortion(m, img_shape, HOMOGRAPHY_THRESHOLDS)
    assert is_valid is not None
    assert reason is not None
    if result is not None:
        assert len(result) == 3


def test_apply_alignment_transform_interpolation():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 65536, (64, 64, 3), dtype=np.uint16)
    m = np.float32([[1, 0, 0.5], [0, 1, 0.5]])
    detail = {}
    for interpolation in constants.VALID_INTERPOLATIONS:
        align_config = {
            'border_mode': constants.BORDER_REPLICATE,
            'transform': constants.ALIGN_RIGID,
            'border_value': 0,
            'interpolation': interpolation,
        }
        extractor = TransformationExtractor(align_config, None, None)
        result = extractor.apply_alignment_transform(img, img, m)
        assert result.shape == img.shape and result.dtype == img.dtype
        gray = cv2.cvtColor(result, cv2.COLOR_BGR2GRAY).astype(np.float64)
        detail[interpolation] = np.abs(cv2.Laplacian(gray, cv2.CV_64F))[8:-8, 8:-8].mean()
    assert detail[constants.INTER_CUBIC] > 1.2 * detail[constants.INTER_LINEAR]
    assert detail[constants.INTER_LANCZOS4] > detail[constants.INTER_CUBIC]


def test_apply_alignment_transform_invalid_interpolation():
    align_config = {
        'border_mode': constants.BORDER_CONSTANT,
        'transform': constants.ALIGN_RIGID,
        'border_value': 0,
        'interpolation': 'INVALID',
    }
    extractor = TransformationExtractor(align_config, None, None)
    img = np.ones((10, 10, 3), dtype=np.uint8)
    with pytest.raises(InvalidOptionError):
        extractor.apply_alignment_transform(img, img, np.float32([[1, 0, 0], [0, 1, 0]]))


def _rigid_matches(seed, n=400):
    rng = np.random.default_rng(seed)
    m_true = cv2.getRotationMatrix2D((250, 200), 0.2, 1.001)
    m_true[:, 2] += (1.3, -0.7)
    src = rng.uniform(0, [500, 400], (n, 2))
    dst = src @ m_true[:, :2].T + m_true[:, 2] + rng.normal(0, 0.15, (n, 2))
    poor = rng.random(n) < 0.25  # poor matches, mostly inside the RANSAC threshold
    dst[poor] += rng.normal(0, 1.2, (poor.sum(), 2))
    wrong = rng.random(n) < 0.15
    dst[wrong] += rng.uniform(-40, 40, (wrong.sum(), 2))
    return (
        src.astype(np.float32).reshape(-1, 1, 2),
        dst.astype(np.float32).reshape(-1, 1, 2),
        m_true,
    )


def _corner_error(m, m_true, w=500, h=400):
    pts = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1], [w / 2, h / 2, 1]]).T
    return np.abs(m @ pts - m_true @ pts).max()


def test_find_transform_irls_refit_lowers_error():
    errors = {constants.REFIT_NONE: [], constants.REFIT_IRLS: []}
    for seed in range(5):
        src, dst, m_true = _rigid_matches(seed)
        for refit, err in errors.items():
            cv2.setRNGSeed(seed)
            m, _, _ = find_transform(src, dst, 1, constants.ALIGN_RIGID, refit=refit)
            err.append(_corner_error(m, m_true))
    assert np.mean(errors[constants.REFIT_IRLS]) < 0.5 * np.mean(errors[constants.REFIT_NONE])


def test_find_transform_refit_none_is_default():
    src, dst, _ = _rigid_matches(0)
    cv2.setRNGSeed(0)
    m_default, _, _ = find_transform(src, dst, 1, constants.ALIGN_RIGID)
    cv2.setRNGSeed(0)
    m_none, _, _ = find_transform(src, dst, 1, constants.ALIGN_RIGID, refit=constants.REFIT_NONE)
    np.testing.assert_array_equal(m_default, m_none)


def test_refit_irls_keeps_estimate_with_few_matches():
    src, dst, m_true = _rigid_matches(0, n=8)
    m = m_true + 0.01
    assert refit_irls(src, dst, m, 1.0) is m


def test_refit_irls_keeps_estimate_on_degenerate_points():
    src = np.tile([[100.0, 50.0]], (12, 1))
    m = np.array([[1.0, 0.0, 2.0], [0.0, 1.0, -1.0]])
    assert refit_irls(src, src + (2.0, -1.0), m, 1.5, max_iters=1) is m


def test_refit_irls_keeps_estimate_on_non_finite_points():
    src, dst, m_true = _rigid_matches(0)
    src = np.array(src, dtype=np.float64).reshape(-1, 2)
    src[0] = np.nan
    assert refit_irls(src, dst, m_true, 1.5) is m_true


@pytest.mark.parametrize('threshold', [0.0, -1.0, float('nan'), float('inf')])
def test_find_transform_invalid_refit_threshold(threshold):
    src, dst, _ = _rigid_matches(0)
    with pytest.raises(InvalidOptionError):
        find_transform(
            src,
            dst,
            1,
            constants.ALIGN_RIGID,
            refit=constants.REFIT_IRLS,
            refit_threshold=threshold,
        )


def test_find_transform_refit_rejected_by_validator_keeps_estimate():
    src, dst, _ = _rigid_matches(0)
    cv2.setRNGSeed(0)
    m_none, _, _ = find_transform(src, dst, 1, constants.ALIGN_RIGID, refit=constants.REFIT_NONE)
    cv2.setRNGSeed(0)
    m, _, _ = find_transform(
        src,
        dst,
        1,
        constants.ALIGN_RIGID,
        refit=constants.REFIT_IRLS,
        refit_validate=lambda m: False,
    )
    np.testing.assert_array_equal(m, m_none)


def test_extract_transformation_keeps_estimate_if_refit_is_invalid():
    src, dst, _ = _rigid_matches(0)
    alignment_config = {
        'transform': constants.ALIGN_RIGID,
        'min_good_matches': 10,
        'phase_corr_fallback': False,
        'abort_abnormal': False,
        'align_method': 'RANSAC',
        'rans_threshold': 3.0,
        'max_iters': 2000,
        'align_confidence': 99.9,
        'refine_iters': 100,
        'compute_rans_quality': False,
        'rans_inlier_fraction_threshold': 0.75,
        'rans_avg_error_threshold': 1.0,
        'rans_max_error_threshold': 30,
        'refit': constants.REFIT_IRLS,
        'refit_threshold': 1.5,
    }
    extractor = TransformationExtractor(alignment_config, AFFINE_THRESHOLDS, HOMOGRAPHY_THRESHOLDS)
    match_result = MagicMock()
    match_result.has_sufficient_matches.return_value = True
    match_result.n_good_matches.return_value = len(src)
    match_result.get_src_points.return_value = src
    match_result.get_dst_points.return_value = dst
    img_sub = np.ones((400, 500, 3), dtype=np.uint8)
    invalid = np.array([[3.0, 0.0, 0.0], [0.0, 3.0, 0.0]])  # scale far beyond the limits
    cv2.setRNGSeed(0)
    m_none, _, _ = find_transform(src, dst, 1, constants.ALIGN_RIGID)
    with patch('shinestacker.algorithms.transform_estimate.refit_irls', return_value=invalid):
        cv2.setRNGSeed(0)
        m, _, _, _ = extractor.extract_transformation(match_result, img_sub, img_sub, 1, (400, 500))
    assert m is not None
    np.testing.assert_allclose(m, m_none)


def test_refit_irls_keeps_estimate_if_cluster_tilts_frame():
    rng = np.random.default_rng(0)
    centre = np.array([1000.0, 1000.0])
    rot = cv2.getRotationMatrix2D(tuple(centre), 0.5, 1.0)
    cluster = centre + rng.uniform(-10, 10, (12, 2))
    spread = rng.uniform(0, 2000, (200, 2))
    angle = rng.uniform(0, 2 * np.pi, 200)
    src = np.vstack([cluster, spread])
    dst = np.vstack(
        [
            cluster @ rot[:, :2].T + rot[:, 2],
            spread + rng.uniform(2, 4, (200, 1)) * np.c_[np.cos(angle), np.sin(angle)],
        ]
    )
    m = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    assert np.abs(refit_irls(src, dst, m, 1.5) - m).max() > 1e-3  # without the bound it tilts
    assert refit_irls(src, dst, m, 1.5, max_move=3.0) is m


def test_find_transform_homography_ignores_refit_settings():
    src, dst, _ = _rigid_matches(0)
    m, _, _ = find_transform(
        src, dst, 1, constants.ALIGN_HOMOGRAPHY, refit=constants.REFIT_IRLS, refit_threshold=0
    )
    assert m is not None and m.shape == (3, 3)


def test_find_transform_invalid_refit():
    src, dst, _ = _rigid_matches(0)
    with pytest.raises(InvalidOptionError):
        find_transform(src, dst, 1, constants.ALIGN_RIGID, refit='INVALID_REFIT')


def _reference_warp_with_blurred_border(img, img_ref, m, config):
    homography = config['transform'] == constants.ALIGN_HOMOGRAPHY
    warp = cv2.warpPerspective if homography else cv2.warpAffine
    size = (img_ref.shape[1], img_ref.shape[0])
    interpolation = {
        constants.INTER_LINEAR: cv2.INTER_LINEAR,
        constants.INTER_CUBIC: cv2.INTER_CUBIC,
    }[config['interpolation']]
    if (
        homography
        and img.dtype == np.uint16
        and img.shape[2] == 4
        and interpolation == cv2.INTER_LINEAR
    ):
        # OpenCV 4.14 fails on this combination: one channel at a time
        out = cv2.merge(
            [
                warp(
                    np.ascontiguousarray(img[..., c]),
                    m,
                    size,
                    flags=interpolation,
                    borderMode=cv2.BORDER_REPLICATE,
                )
                for c in range(4)
            ]
        )
    else:
        out = warp(
            img,
            m,
            size,
            flags=interpolation,
            borderMode=cv2.BORDER_REPLICATE,
            borderValue=config['border_value'],
        )
    mask = warp(
        np.ones_like(img, dtype=np.uint8), m, size, borderMode=cv2.BORDER_CONSTANT, borderValue=0
    )
    mask = cv2.cvtColor(mask[..., :3], cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(out, (21, 21), sigmaX=config['border_blur'])
    out[mask == 0] = blurred[mask == 0]
    if out.shape[2] == 4:
        coverage = warp(
            np.ones(img.shape[:2], dtype=np.uint8),
            m,
            size,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        out[..., 3][coverage == 0] = 0
    return out


@pytest.mark.parametrize('dtype', [np.uint8, np.uint16])
@pytest.mark.parametrize('channels', [3, 4])
@pytest.mark.parametrize('interpolation', [constants.INTER_LINEAR, constants.INTER_CUBIC])
@pytest.mark.parametrize('transform', [constants.ALIGN_RIGID, constants.ALIGN_HOMOGRAPHY])
def test_apply_alignment_transform_blurred_border_matches_full_mask(
    dtype, channels, interpolation, transform
):
    rng = np.random.default_rng(7)
    img = rng.integers(0, np.iinfo(dtype).max, (60, 80, channels), dtype=dtype)
    img_ref = np.zeros((50, 90, channels), dtype=dtype)  # another size: part is not covered
    m = cv2.getRotationMatrix2D((40, 30), 1.5, 1.0)
    m[:, 2] += (6.5, -4.5)
    if transform == constants.ALIGN_HOMOGRAPHY:
        m = np.vstack([m, [1e-5, 2e-5, 1.0]])
    config = {
        'border_mode': constants.BORDER_REPLICATE_BLUR,
        'transform': transform,
        'interpolation': interpolation,
        'border_value': [0] * 4,
        'border_blur': 20,
    }
    expected = _reference_warp_with_blurred_border(img.copy(), img_ref, m, config)
    extractor = TransformationExtractor(config, None, None)
    result = extractor.apply_alignment_transform(img.copy(), img_ref, m)
    assert result.shape == img_ref.shape and result.dtype == dtype
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize('transform', [constants.ALIGN_RIGID, constants.ALIGN_HOMOGRAPHY])
def test_apply_alignment_transform_blurred_border_grayscale(transform):
    img = np.random.default_rng(7).integers(0, 65535, (60, 80), dtype=np.uint16)
    img_ref = np.zeros((50, 90), dtype=np.uint16)
    m = cv2.getRotationMatrix2D((40, 30), 1.5, 1.0)
    m[:, 2] += (6.5, -4.5)
    warp = cv2.warpAffine
    if transform == constants.ALIGN_HOMOGRAPHY:
        m = np.vstack([m, [1e-5, 2e-5, 1.0]])
        warp = cv2.warpPerspective
    config = {
        'border_mode': constants.BORDER_REPLICATE_BLUR,
        'transform': transform,
        'interpolation': constants.INTER_LINEAR,
        'border_value': 0,
        'border_blur': 20,
    }
    extractor = TransformationExtractor(config, None, None)
    result = extractor.apply_alignment_transform(img.copy(), img_ref, m)
    expected = warp(img, m, (90, 50), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    outside = (
        warp(
            np.ones_like(img, dtype=np.uint8),
            m,
            (90, 50),
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        == 0
    )
    blurred = cv2.GaussianBlur(expected, (21, 21), sigmaX=20)
    expected[outside] = blurred[outside]
    assert outside.any()
    np.testing.assert_array_equal(result, expected)


def _homography(dx=6.5, dy=-4.5):
    m = np.vstack([cv2.getRotationMatrix2D((40, 30), 1.5, 1.0), [1e-5, 2e-5, 1.0]])
    m[:2, 2] += (dx, dy)
    return m


@pytest.mark.parametrize('dtype, channels', [(np.uint8, 4), (np.uint16, 3), (np.uint16, 4)])
def test_warp_perspective_channelwise_is_close_to_the_multichannel_warp(dtype, channels):
    img = np.random.default_rng(3).integers(0, np.iinfo(dtype).max, (60, 80, channels), dtype=dtype)
    args = ((90, 50), cv2.INTER_CUBIC, cv2.BORDER_CONSTANT, [7, 20, 33, 41])
    native = cv2.warpPerspective(
        img, _homography(), args[0], flags=args[1], borderMode=args[2], borderValue=args[3]
    )
    channelwise = warp_perspective_channelwise(img, _homography(), *args)
    assert channelwise.shape == native.shape and channelwise.dtype == native.dtype
    assert np.abs(channelwise.astype(np.int64) - native).max() <= 1


def test_warp_perspective_uint16_rgba_linear():
    # OpenCV 4.14 raises for this combination; it is warped channel by channel then
    img = np.random.default_rng(3).integers(0, 65535, (60, 80, 4), dtype=np.uint16)
    m = _homography()
    args = ((90, 50), cv2.INTER_LINEAR, cv2.BORDER_REPLICATE, [0] * 4)
    result = warp_perspective(img, m, *args)
    assert result.shape == (50, 90, 4) and result.dtype == np.uint16
    rgb = cv2.warpPerspective(img[..., :3].copy(), m, args[0], flags=args[1], borderMode=args[2])
    alpha = cv2.warpPerspective(img[..., 3].copy(), m, args[0], flags=args[1], borderMode=args[2])
    assert np.abs(result[..., :3].astype(np.int64) - rgb).max() <= 1
    assert np.abs(result[..., 3].astype(np.int64) - alpha).max() <= 1


@pytest.mark.parametrize(
    'dtype, channels, interpolation',
    [
        (np.uint8, 4, cv2.INTER_LINEAR),
        (np.uint16, 3, cv2.INTER_LINEAR),
        (np.uint16, 4, cv2.INTER_CUBIC),
        (np.float32, 4, cv2.INTER_LINEAR),
    ],
)
def test_warp_perspective_is_cv2_for_the_other_images(dtype, channels, interpolation):
    img = np.random.default_rng(3).integers(0, 255, (60, 80, channels)).astype(dtype)
    args = ((90, 50), interpolation, cv2.BORDER_REPLICATE, [0] * 4)
    expected = cv2.warpPerspective(
        img, _homography(), args[0], flags=args[1], borderMode=args[2], borderValue=args[3]
    )
    np.testing.assert_array_equal(warp_perspective(img, _homography(), *args), expected)
