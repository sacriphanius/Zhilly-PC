"""libopus.so.0 üzerinden hafif Opus encoder/decoder sarıcısı."""

import ctypes

_lib = ctypes.CDLL("libopus.so.0")

OPUS_APPLICATION_VOIP = 2048

_lib.opus_encoder_create.argtypes = [
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_int),
]
_lib.opus_encoder_create.restype = ctypes.c_void_p
_lib.opus_encoder_destroy.argtypes = [ctypes.c_void_p]
_lib.opus_encode.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_int16),
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_ubyte),
    ctypes.c_int32,
]
_lib.opus_encode.restype = ctypes.c_int32

_lib.opus_decoder_create.argtypes = [
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_int),
]
_lib.opus_decoder_create.restype = ctypes.c_void_p
_lib.opus_decoder_destroy.argtypes = [ctypes.c_void_p]
_lib.opus_decode.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_ubyte),
    ctypes.c_int32,
    ctypes.POINTER(ctypes.c_int16),
    ctypes.c_int,
    ctypes.c_int,
]
_lib.opus_decode.restype = ctypes.c_int


class OpusCodec:
    """16 kHz encode / 24 kHz decode (mono, 60 ms frame) Opus kodek."""

    def __init__(
        self,
        encode_rate: int = 16000,
        decode_rate: int = 24000,
        channels: int = 1,
        frame_duration_ms: int = 60,
    ) -> None:
        self.encode_rate = encode_rate
        self.decode_rate = decode_rate
        self.channels = channels
        self.encode_frame_size = int(encode_rate * frame_duration_ms / 1000)
        self.decode_frame_size = int(decode_rate * frame_duration_ms / 1000)

        err = ctypes.c_int(0)
        self._enc = _lib.opus_encoder_create(
            encode_rate, channels, OPUS_APPLICATION_VOIP, ctypes.byref(err)
        )
        if err.value != 0 or not self._enc:
            raise RuntimeError(f"opus_encoder_create hatası: {err.value}")

        self._dec = _lib.opus_decoder_create(decode_rate, channels, ctypes.byref(err))
        if err.value != 0 or not self._dec:
            _lib.opus_encoder_destroy(self._enc)
            raise RuntimeError(f"opus_decoder_create hatası: {err.value}")

    def encode(self, pcm_bytes: bytes) -> bytes:
        samples = (ctypes.c_int16 * (len(pcm_bytes) // 2)).from_buffer_copy(pcm_bytes)
        out_buf = (ctypes.c_ubyte * 4000)()
        n = _lib.opus_encode(
            self._enc, samples, self.encode_frame_size, out_buf, len(out_buf)
        )
        if n < 0:
            raise RuntimeError(f"opus_encode hatası: {n}")
        return bytes(out_buf[:n])

    def decode(self, opus_bytes: bytes) -> bytes:
        in_buf = (ctypes.c_ubyte * len(opus_bytes)).from_buffer_copy(opus_bytes)
        out_buf = (ctypes.c_int16 * (self.decode_frame_size * self.channels))()
        n = _lib.opus_decode(
            self._dec, in_buf, len(opus_bytes), out_buf, self.decode_frame_size, 0
        )
        if n < 0:
            raise RuntimeError(f"opus_decode hatası: {n}")
        return ctypes.string_at(out_buf, n * self.channels * 2)

    def close(self) -> None:
        if getattr(self, "_enc", None):
            _lib.opus_encoder_destroy(self._enc)
            self._enc = None
        if getattr(self, "_dec", None):
            _lib.opus_decoder_destroy(self._dec)
            self._dec = None
