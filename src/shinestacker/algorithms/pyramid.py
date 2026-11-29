# pylint: disable=E1101, R0913, R0917, R0902
import os
import traceback
import logging
import numpy as np
import cv2
from .. config.constants import constants
from .. config.defaults import DEFAULTS
from .. core.colors import color_str
from .utils import read_and_validate_img
from .base_stack_algo import BaseStackAlgo

FUSION_CHUNK_ROWS = 64


class PyramidBase(BaseStackAlgo):
    def __init__(self, name, **kwargs):
        default_params = DEFAULTS['pyramid_params']
        float_type = kwargs.get('float_type', default_params['float_type'])
        super().__init__(name, 1, float_type)
        self.min_size = kwargs.get('min_size', default_params['min_size'])
        kernel_size = kwargs.get('kernel_size', default_params['kernel_size'])
        self.pad_amount = (kernel_size - 1) // 2
        gen_kernel = kwargs.get('gen_kernel', default_params['gen_kernel'])
        kernel = np.array([0.25 - gen_kernel / 2.0, 0.25,
                           gen_kernel, 0.25, 0.25 - gen_kernel / 2.0])
        self.gen_kernel_1d = kernel
        self.halo_reduction = kwargs.get('halo_reduction', default_params['halo_reduction'])
        self.halo_min_level = max(0, int(kwargs.get(
            'halo_min_level', default_params['halo_min_level'])))
        self.halo_smoothing = float(kwargs.get(
            'halo_smoothing', default_params['halo_smoothing']))
        self.dtype = None
        self.num_pixel_values = None
        self.max_pixel_value = None
        self.n_levels = 0
        self.n_frames = 0

    def init(self, filenames):
        super().init(filenames)
        self.n_levels = int(np.log2(min(self.shape) / self.min_size))

    def total_steps(self, n_frames):
        self.n_frames = n_frames
        return super().total_steps(n_frames) + self.n_levels

    def convolve(self, image):
        return cv2.sepFilter2D(image, -1, self.gen_kernel_1d, self.gen_kernel_1d,
                               borderType=cv2.BORDER_REFLECT101)

    def reduce_layer(self, layer):
        if len(layer.shape) == 2:
            return self.convolve(layer)[::2, ::2]
        convolved = self.convolve(layer)
        return convolved[::2, ::2, :]

    def expand_layer(self, layer):
        if len(layer.shape) == 2:
            h, w = layer.shape
            expand = np.zeros((2 * h, 2 * w), dtype=layer.dtype)
            expand[::2, ::2] = layer
            return 4. * self.convolve(expand)
        h, w, c = layer.shape
        expand = np.zeros((2 * h, 2 * w, c), dtype=layer.dtype)
        expand[::2, ::2, :] = layer
        return 4. * self.convolve(expand)

    def collapse(self, pyramid):
        self.print_message(': collapsing pyramid')
        img = pyramid[-1]
        for layer in pyramid[-2::-1]:
            expanded = self.expand_layer(img)
            if expanded.shape != layer.shape:
                expanded = expanded[:layer.shape[0], :layer.shape[1]]
            img = expanded + layer
        return np.clip(np.abs(img), 0, self.max_pixel_value)

    def window_sum(self, image):
        size = 2 * self.pad_amount + 1
        return cv2.boxFilter(image, -1, (size, size), normalize=False,
                             borderType=cv2.BORDER_REFLECT101)

    def entropy(self, image):
        image = image.astype(self.dtype)
        levels, inverse, counts = np.unique(image, return_inverse=True, return_counts=True)
        weights = levels.astype(np.float64) * np.log(counts / counts.sum())
        return (-self.window_sum(weights[inverse].reshape(image.shape))).astype(self.float_type)

    def deviation(self, image):
        image = image.astype(np.float64)
        size = 2 * self.pad_amount + 1
        mean = self.window_sum(image) / size ** 2
        mean_sq = self.window_sum(image * image) / size ** 2
        return np.maximum(mean_sq - mean * mean, 0).astype(self.float_type)

    def get_fused_base(self, laplacians):
        images = np.stack(laplacians, axis=0)
        layers = images.shape[0]
        entropies = np.zeros(images.shape[:3], dtype=self.float_type)
        deviations = np.copy(entropies)
        gray_images = np.array([cv2.cvtColor(
            images[layer][..., :3] if self.float_type == np.float32 else
            images[layer][..., :3].astype(np.float32),
            cv2.COLOR_BGR2GRAY).astype(self.dtype) for layer in range(layers)])
        entropies = np.array([self.entropy(img) for img in gray_images])
        deviations = np.array([self.deviation(img) for img in gray_images])
        best_e = np.argmax(entropies, axis=0)
        best_d = np.argmax(deviations, axis=0)
        fused = np.zeros(images.shape[1:], dtype=self.float_type)
        for layer in range(layers):
            img = images[layer]
            fused += np.where(best_e[:, :, np.newaxis] == layer, img, 0)
            fused += np.where(best_d[:, :, np.newaxis] == layer, img, 0)
        return (fused / 2).astype(images.dtype)

    def single_image_laplacian(self, img, levels):
        pyramid = [img.astype(self.float_type)]
        for _ in range(levels):
            next_layer = self.reduce_layer(pyramid[-1])
            if min(next_layer.shape[:2]) < 4:
                break
            pyramid.append(next_layer)
        laplacian = [pyramid[-1]]
        for level in range(len(pyramid) - 1, 0, -1):
            expanded = self.expand_layer(pyramid[level])
            pyr = pyramid[level - 1]
            h, w = pyr.shape[:2]
            expanded = expanded[:h, :w]
            laplacian.append(pyr - expanded)
        return laplacian

    def premultiply_alpha(self, img):
        if self.alpha_mode and img.ndim == 3 and img.shape[2] == 4:
            f = img.astype(self.float_type)
            a_norm = f[..., 3:4] / self.max_pixel_value
            color_pm = f[..., :3] * a_norm
            return np.concatenate([color_pm, f[..., 3:4]], axis=2)
        return img

    def unpremultiply_alpha(self, img):
        if not getattr(self, 'alpha_mode', False):
            return img
        f = img.astype(self.float_type)
        a = np.clip(f[..., 3:4], 0, self.max_pixel_value)
        a_norm = a / self.max_pixel_value
        floor = 2.0 / 255.0
        color = np.where(a_norm > floor, f[..., :3] / np.maximum(a_norm, floor), 0.0)
        color = np.clip(color, 0, self.max_pixel_value)
        return np.concatenate([color, a], axis=2)

    def _fuse_laplacian_chunk(self, laplacians_list, y, y_end):
        shape = laplacians_list[0].shape
        y_start = max(0, y - len(self.gen_kernel_1d) // 2)
        y_stop = min(shape[0], y_end + len(self.gen_kernel_1d) // 2)
        laplacians = np.stack(
            [image[y_start:y_stop] for image in laplacians_list], axis=0)
        laplacians_32 = laplacians.astype(np.float32, copy=False)
        energies = np.empty(
            (len(laplacians_list), y_stop - y_start, shape[1]), dtype=np.float32)
        for i in range(len(laplacians_list)):
            gray = cv2.cvtColor(laplacians_32[i][..., :3], cv2.COLOR_BGR2GRAY)
            energies[i] = self.convolve(gray * gray)
        crop = slice(y - y_start, y_end - y_start)
        energies = energies[:, crop]
        laplacians = laplacians[:, crop]
        best = np.argmax(energies, axis=0)
        rows = np.arange(y_end - y)[:, None]
        return laplacians[best, rows, np.arange(shape[1]), :]

    def fuse_laplacian(self, laplacians_list):
        h = laplacians_list[0].shape[0]
        fused = np.empty_like(laplacians_list[0])
        for y in range(0, h, FUSION_CHUNK_ROWS):
            y_end = min(y + FUSION_CHUNK_ROWS, h)
            fused[y:y_end] = self._fuse_laplacian_chunk(laplacians_list, y, y_end)
        return fused

    def halo_guided(self, level, n_levels):
        """True if `level` (0 = finest, n_levels - 1 = base) is fused by focus support."""
        return self.halo_reduction and self.halo_min_level <= level < n_levels

    def focus_support_pyramid(self, laplacian):
        """Per-frame focus support for halo reduction.

        `laplacian` is ordered from the finest level to the base. The support of
        a level is the local fine-detail amplitude of this frame, reduced to the
        level resolution and spatially smoothed. In a defocused region next to an
        edge it tells which frame renders that edge sharply, so that coarse levels
        and the base can be taken consistently from that frame instead of
        collecting the blurred contours of other frames (ghosting, halos).
        Returns a dict {level: support map} for the guided levels only."""
        n_levels = len(laplacian)
        gray = cv2.cvtColor(laplacian[0][..., :3].astype(np.float32, copy=False),
                            cv2.COLOR_BGR2GRAY)
        support = np.sqrt(np.maximum(self.convolve(gray * gray), 0))
        out = {}
        for level in range(n_levels):
            if level > 0:
                support = self.reduce_layer(support)
                h, w = laplacian[level].shape[:2]
                support = support[:h, :w]
            if self.halo_guided(level, n_levels):
                smoothed = support
                if level > 0 and self.halo_smoothing > 0:
                    smoothed = cv2.GaussianBlur(support, (0, 0), self.halo_smoothing,
                                                borderType=cv2.BORDER_REFLECT101)
                out[level] = smoothed.astype(np.float32, copy=False)
        return out

    @staticmethod
    def fuse_by_support(images, supports):
        """Per pixel, take the image whose support is highest (first one on ties)."""
        fused = np.array(images[0], copy=True)
        best = np.array(supports[0], dtype=np.float32, copy=True)
        for img, sup in zip(images[1:], supports[1:]):
            better = sup > best
            np.copyto(best, sup, where=better)
            fused[better] = img[better]
        return fused


class PyramidStack(PyramidBase):
    supports_alpha = True

    def __init__(self, **kwargs):
        super().__init__("pyramid", **kwargs)

    def process_single_image(self, img, levels):
        laplacian = self.single_image_laplacian(img, levels)
        return laplacian[::-1]

    def fuse_pyramids(self, all_laplacians, all_supports=None):
        n_levels = len(all_laplacians[0])
        base_level = n_levels - 1
        if all_supports is not None and self.halo_guided(base_level, n_levels):
            fused = [self.fuse_by_support([p[-1] for p in all_laplacians],
                                          [s[base_level] for s in all_supports])]
        else:
            fused = [self.get_fused_base([p[-1] for p in all_laplacians])]
        count = 0
        n_layers = len(all_laplacians[0]) - 2
        self.process.callback(constants.CALLBACKS_SET_TOTAL_ACTIONS,
                              self.process.output_path, self.output_filename, n_layers + 1)
        action_count = 0
        for layer in range(n_layers, -1, -1):
            self.print_message(f': fusing pyramids, layer: {layer + 1}')
            if all_supports is not None and self.halo_guided(layer, n_levels):
                fused.append(self.fuse_by_support([p[layer] for p in all_laplacians],
                                                  [s[layer] for s in all_supports]))
            else:
                fused.append(self.fuse_laplacian([p[layer] for p in all_laplacians]))
            count += 1
            self.after_step(self._steps_per_frame * self.n_frames + count)
            self.process.callback(constants.CALLBACK_UPDATE_FRAME_STATUS,
                                  self.process.output_path, self.output_filename, action_count)
            action_count += 1
            self.check_running()
        self.print_message(': pyramids fusion completed')
        return fused[::-1]

    def focus_stack(self):
        all_laplacians = []
        all_supports = [] if self.halo_reduction else None
        for i, img_path in enumerate(self.filenames):
            self.print_message(
                f": reading and validating {self.image_str(i)}")
            filename = os.path.basename(img_path)
            self.process.callback(constants.CALLBACK_UPDATE_FRAME_STATUS,
                                  self.process.input_path, filename, 200)
            img = read_and_validate_img(img_path, self.shape, self.dtype)
            img = self.premultiply_alpha(img)
            self.check_running()
            self.print_message(
                f": processing {self.image_str(i)}")
            try:
                laplacian = self.process_single_image(img, self.n_levels)
                all_laplacians.append(laplacian)
                if all_supports is not None:
                    all_supports.append(self.focus_support_pyramid(laplacian))
            except Exception as e:
                err_msg = f"failed to process {self.image_str(i)}: {str(e)}"
                self.process.sub_message_r(color_str(f": {err_msg}", constants.LOG_COLOR_ALERT),
                                           level=logging.ERROR)
                traceback.print_exc()
                raise RuntimeError(err_msg) from e
            self.after_step(i + 1)
            self.process.callback(constants.CALLBACK_UPDATE_FRAME_STATUS,
                                  self.process.input_path, filename, 201)
            self.check_running()
        stacked_image = self.collapse(self.fuse_pyramids(all_laplacians, all_supports))
        stacked_image = self.unpremultiply_alpha(stacked_image)
        return np.rint(stacked_image).astype(self.dtype)
