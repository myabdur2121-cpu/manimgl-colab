"""TURBO: GPU-side NV12 colour conversion for the movie pipe (opt-in).

WHY
    The stock ManimGL frame path downloads every frame as fat RGBA
    (4 bytes/pixel), pushes it through a pipe, and lets ffmpeg convert
    RGB -> YUV on the CPU before the encoder sees it.  At 4K that is
    ~33 MB per frame — measured on a Colab T4, this pixel path eats
    ~83 % of the whole render wall time.

HOW
    Two tiny fragment-shader passes convert the rendered frame to NV12
    (BT.601 limited range, the exact matrix ffmpeg uses for untagged
    RGB input) ON THE GPU, so only 1.5 bytes/pixel ever leave it, and
    ffmpeg's CPU-side swscale stage disappears entirely.  The vertical
    flip ffmpeg used to do (`-vf vflip`) is folded into the shader for
    free.  Measured on a T4 at 4K: the pixel path gets ~2.9x faster and
    the decoded output is bit-identical to the RGBA path.

ACTIVATION
    error_runner.py loads this file by path and calls ``apply()`` only
    when the environment variable ``MANIMGL_COLAB_TURBO`` equals ``"1"``
    (set by the kernel-side magic for opt-in turbo renders).  The
    default path is never touched.

PINNING
    ``apply()`` replaces two methods of ``SceneFileWriter``;
    ``open_movie_pipe`` below mirrors ManimGL v1.7.2 line for line
    (paths.MANIMGL_GIT_TAG pins that tag) with only the rawvideo input
    format changed.  Revisit when the pin moves.
"""

from __future__ import annotations

import os as _os

# NVENC quality defaults (QUALITY-1).
#
# Without explicit rate-control args ffmpeg drives h264_nvenc at its
# starved defaults (~2 Mbit class VBR) — at 4K60 a 10 s clip came out
# at 2.0 MB with visible banding.  The T4's NVENC block idles ~70 %
# during our renders and encoding overlaps the render loop, so better
# settings are effectively free:  measured on a T4 (1080p60 surface
# scene, SSIM/PSNR against a `-tune lossless` reference):
#
#     default              9.8 s   2.1 MB   57.5 dB PSNR
#     p7 + hq + cq 19     10.3 s   2.9 MB   64.5 dB PSNR   (+7 dB)
#     4K60: 26.1 s -> 27.3 s (+4.6 %), 2.0 MB -> 6.2 MB
#
# Override or disable via MGC_NVENC_EXTRA:
#     MGC_NVENC_EXTRA="-preset p4"        -> lighter preset
#     MGC_NVENC_EXTRA="default"           -> encoder defaults (old path)
_NVENC_QUALITY = ['-preset', 'p7', '-tune', 'hq',
                  '-rc', 'vbr', '-cq', '19', '-b:v', '0']


def _encoder_quality_args(video_codec: str | None) -> list[str]:
    """Quality args for the encoder; env-overridable, NVENC-only."""
    extra = _os.environ.get('MGC_NVENC_EXTRA', '').strip()
    if extra.lower() == 'default':
        return []
    if extra:
        return extra.split()
    if video_codec and 'nvenc' in video_codec:
        return list(_NVENC_QUALITY)
    return []


# Vertex shader: fullscreen quad.  The vertical flip lives here (free),
# replacing ffmpeg's CPU `vflip` filter: GL framebuffers are bottom-up.
_VS = """#version 330
in vec2 in_vert;
out vec2 uv;
void main() {
    uv = vec2(in_vert.x * 0.5 + 0.5, 0.5 - in_vert.y * 0.5);
    gl_Position = vec4(in_vert, 0.0, 1.0);
}"""

# BT.601 limited range — matches ffmpeg's default matrix for untagged
# RGB input, so turbo output decodes bit-identical to the classic path.
_FS_Y = """#version 330
uniform sampler2D tex;
in vec2 uv;
out float outY;
void main() {
    vec3 c = texture(tex, uv).rgb;
    outY = 0.0627451 + 0.8588235 * dot(c, vec3(0.299, 0.587, 0.114));
}"""

_FS_UV = """#version 330
uniform sampler2D tex;
in vec2 uv;
out vec2 outUV;
void main() {
    vec3 c = texture(tex, uv).rgb;
    outUV = vec2(
        0.5 + 0.8784314 * (-0.1687 * c.r - 0.3313 * c.g + 0.5000 * c.b),
        0.5 + 0.8784314 * ( 0.5000 * c.r - 0.4187 * c.g - 0.0813 * c.b)
    );
}"""


class _NV12Converter:
    """Owns the Y/UV targets + shader passes for one camera."""

    def __init__(self, camera) -> None:
        import moderngl
        import numpy as np

        self.moderngl = moderngl
        self.camera = camera
        ctx = camera.ctx
        width, height = camera.get_pixel_shape()
        if width % 2 or height % 2:
            raise RuntimeError(
                f"TURBO needs even frame dimensions for NV12, got "
                f"{width}x{height}. Render without --turbo, or pick an "
                f"even resolution."
            )
        # NV12 = full-size Y plane + half-size interleaved UV plane.
        self.y_tex = ctx.texture((width, height), 1)
        self.y_fbo = ctx.framebuffer([self.y_tex])
        self.uv_tex = ctx.texture((width // 2, height // 2), 2)
        self.uv_fbo = ctx.framebuffer([self.uv_tex])
        quad = ctx.buffer(
            np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes()
        )
        prog_y = ctx.program(vertex_shader=_VS, fragment_shader=_FS_Y)
        prog_uv = ctx.program(vertex_shader=_VS, fragment_shader=_FS_UV)
        prog_y["tex"].value = 0
        prog_uv["tex"].value = 0
        self.vao_y = ctx.vertex_array(prog_y, [(quad, "2f", "in_vert")])
        self.vao_uv = ctx.vertex_array(prog_uv, [(quad, "2f", "in_vert")])

        # READBACK-1: pixel readback strategy (MGC_READBACK env):
        #   sync — original path: two Framebuffer.read() calls + bytes
        #          concat; a fresh allocation and an extra full copy per
        #          frame, and glReadPixels stalls until the GPU is done.
        #   into — read_into() a preallocated bytearray: zero per-frame
        #          allocations, no concat copy, still synchronous.
        #   pbo  — double-buffered PBO: glReadPixels packs into a GPU
        #          buffer (returns immediately); the CPU maps the
        #          *previous* frame's PBO, which finished its DMA a full
        #          frame ago.  One frame of latency, flushed on close.
        self.ny = width * height
        total = self.ny + (width // 2) * (height // 2) * 2
        mode = _os.environ.get("MGC_READBACK", "pbo").strip().lower()
        if mode not in ("sync", "into", "pbo"):
            mode = "pbo"
        self.mode = mode
        self.host = bytearray(total)
        self.host_mv = memoryview(self.host)
        if mode == "pbo":
            self.pbos = [ctx.buffer(reserve=total, dynamic=True),
                         ctx.buffer(reserve=total, dynamic=True)]
            self.frame_i = 0

    def frame_bytes(self):
        """NV12 bytes for this frame, or None (pbo mode, first frame)."""
        camera = self.camera
        gl = self.moderngl
        ctx = camera.ctx
        # Same multisample resolve the stock get_raw_fbo_data() does.
        camera.blit(camera.fbo, camera.draw_fbo)
        ctx.disable(gl.BLEND)  # plain copy passes — no blending
        camera.draw_fbo.color_attachments[0].use(0)
        self.y_fbo.use()
        self.vao_y.render(gl.TRIANGLE_STRIP)
        self.uv_fbo.use()
        self.vao_uv.render(gl.TRIANGLE_STRIP)
        if self.mode == "sync":
            data = (
                self.y_fbo.read(components=1, alignment=1)
                + self.uv_fbo.read(components=2, alignment=1)
            )
        elif self.mode == "into":
            self.y_fbo.read_into(self.host_mv[:self.ny],
                                 components=1, alignment=1)
            self.uv_fbo.read_into(self.host_mv[self.ny:],
                                  components=2, alignment=1)
            data = self.host_mv
        else:  # pbo
            pbo = self.pbos[self.frame_i & 1]
            self.y_fbo.read_into(pbo, components=1, alignment=1)
            self.uv_fbo.read_into(pbo, components=2, alignment=1,
                                  write_offset=self.ny)
            data = None
            if self.frame_i:
                self.pbos[(self.frame_i - 1) & 1].read_into(self.host_mv)
                data = self.host_mv
            self.frame_i += 1
        ctx.enable(gl.BLEND)
        camera.fbo.use()  # restore — the scene keeps drawing into it
        return data

    def flush_pending(self):
        """Last in-flight PBO frame at close time (or None)."""
        if self.mode == "pbo" and getattr(self, "frame_i", 0):
            self.pbos[(self.frame_i - 1) & 1].read_into(self.host_mv)
            self.frame_i = 0
            return self.host_mv
        return None


def apply() -> None:
    """Swap SceneFileWriter's movie pipe onto the NV12 turbo path."""
    from manimlib.scene import scene_file_writer as sfw

    writer = sfw.SceneFileWriter
    if getattr(writer, "_mgc_turbo_applied", False):
        return

    def open_movie_pipe(self, file_path: str) -> None:
        # Mirrors ManimGL v1.7.2 open_movie_pipe exactly, except:
        #   * rawvideo input is nv12 (1.5 B/px) instead of rgba (4 B/px)
        #   * no `vflip` filter — the conversion shader already flips
        stem, ext = sfw.os.path.splitext(file_path)
        self.final_file_path = file_path
        self.temp_file_path = stem + "_temp" + ext

        fps = self.scene.camera.fps
        width, height = self.scene.camera.get_pixel_shape()

        command = [
            self.ffmpeg_bin,
            '-y',
            '-f', 'rawvideo',
            '-s', f'{width}x{height}',
            '-pix_fmt', 'nv12',
            '-r', str(fps),
            '-i', '-',
        ]
        # EQ-SKIP: the stock pipe unconditionally runs the CPU filter
        # `eq=saturation:gamma` on every frame — at 4K60 that is
        # ~745 MB/s squeezed through a single-threaded ffmpeg filter
        # even when both values are 1.0 (the default), where eq is a
        # mathematical no-op.  Only insert the filter when it actually
        # does something.
        if self.saturation != 1 or self.gamma != 1:
            command += [
                '-vf',
                f'eq=saturation={self.saturation}:gamma={self.gamma}',
            ]
        command += [
            '-an',
            '-loglevel', 'error',
        ]
        if self.video_codec:
            command += ['-vcodec', self.video_codec]
        if self.pixel_format:
            command += ['-pix_fmt', self.pixel_format]
        command += _encoder_quality_args(self.video_codec)
        command += [self.temp_file_path]
        self.writing_process = sfw.sp.Popen(command, stdin=sfw.sp.PIPE)

        if not self.quiet:
            self.progress_display = sfw.ProgressDisplay(
                range(self.total_frames),
                leave=False,
                ascii=True if sfw.platform.system() == 'Windows' else None,
                dynamic_ncols=True,
            )
            self.set_progress_display_description()
        # Honest proof marker — the kernel side only reports turbo when
        # this line actually appeared in the render output.
        print("[manimgl-colab] TURBO: NV12 colour conversion on GPU",
              flush=True)

    def write_frame(self, camera) -> None:
        if self.write_to_movie:
            converter = getattr(self, "_mgc_nv12", None)
            if converter is None:
                converter = self._mgc_nv12 = _NV12Converter(camera)
            data = converter.frame_bytes()
            if data is not None:  # pbo mode: first frame still in flight
                self.writing_process.stdin.write(data)
            if self.progress_display is not None:
                self.progress_display.update()

    _original_close = writer.close_movie_pipe

    def close_movie_pipe(self) -> None:
        # READBACK-1 (pbo): one frame is still in the in-flight PBO —
        # emit it before the stdin pipe closes, or the movie would be
        # exactly one frame short.
        converter = getattr(self, "_mgc_nv12", None)
        if converter is not None:
            pending = converter.flush_pending()
            if pending is not None:
                self.writing_process.stdin.write(pending)
        _original_close(self)

    writer.open_movie_pipe = open_movie_pipe
    writer.write_frame = write_frame
    writer.close_movie_pipe = close_movie_pipe
    writer._mgc_turbo_applied = True
