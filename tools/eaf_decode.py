"""Zhilly firmware EAF (Emote Animation Format) dosyalarını PNG karelerine çevirir.

Kaynak: managed_components/espressif2022__esp_emote_gfx/src/lib/eaf/gfx_eaf_dec.c
Kullanım:
    python3 tools/eaf_decode.py <emoji_klasörü> <çıktı_klasörü>
"""

import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ENC_RLE, ENC_HUFFMAN, ENC_JPEG, ENC_HUFFMAN_DIRECT, ENC_HEATSHRINK, ENC_RAW = range(6)


def decode_rle(data: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(data) - 1, 2):
        out += bytes([data[i + 1]]) * data[i]
    return bytes(out)


def decode_huffman(data: bytes, out_size: int) -> bytes:
    dict_size = data[0] | (data[1] << 8)
    dict_bytes = data[2 : 2 + dict_size]
    encoded = data[2 + dict_size :]
    padding = dict_bytes[0]

    codes: dict[tuple[int, int], int] = {}
    pos = 1
    while pos < dict_size:
        symbol = dict_bytes[pos]
        code_len = dict_bytes[pos + 1]
        pos += 2
        nbytes = (code_len + 7) // 8
        code = int.from_bytes(dict_bytes[pos : pos + nbytes], "big")
        pos += nbytes
        codes[(code_len, code)] = symbol

    if not encoded:
        # Tek renkli blok: sözlükte tek sembol vardır.
        symbol = next(iter(codes.values())) if codes else 0
        return bytes([symbol]) * out_size

    total_bits = len(encoded) * 8 - padding
    out = bytearray()
    cur, cur_len = 0, 0
    for bit_index in range(total_bits):
        bit = (encoded[bit_index >> 3] >> (7 - (bit_index & 7))) & 1
        cur = (cur << 1) | bit
        cur_len += 1
        sym = codes.get((cur_len, cur))
        if sym is not None:
            out.append(sym)
            cur, cur_len = 0, 0
    return bytes(out)


def decode_heatshrink(data: bytes, window_sz2: int = 8, lookahead_sz2: int = 4) -> bytes:
    out = bytearray()
    total_bits = len(data) * 8
    bitpos = 0

    def read_bits(n: int) -> int | None:
        nonlocal bitpos
        if bitpos + n > total_bits:
            return None
        val = 0
        for _ in range(n):
            val = (val << 1) | ((data[bitpos >> 3] >> (7 - (bitpos & 7))) & 1)
            bitpos += 1
        return val

    while True:
        tag = read_bits(1)
        if tag is None:
            break
        if tag == 1:
            lit = read_bits(8)
            if lit is None:
                break
            out.append(lit)
        else:
            idx = read_bits(window_sz2)
            cnt = read_bits(lookahead_sz2)
            if idx is None or cnt is None:
                break
            offset, count = idx + 1, cnt + 1
            for _ in range(count):
                out.append(out[-offset] if len(out) >= offset else 0)
    return bytes(out)


def decode_block(block: bytes, width: int, block_height: int) -> bytes:
    enc, payload = block[0], block[1:]
    out_size = width * block_height
    if enc == ENC_RLE:
        return decode_rle(payload)
    if enc == ENC_HUFFMAN:
        return decode_rle(decode_huffman(payload, out_size * 2))
    if enc == ENC_HUFFMAN_DIRECT:
        return decode_huffman(payload, out_size)
    if enc == ENC_HEATSHRINK:
        return decode_heatshrink(payload)
    if enc == ENC_RAW:
        return payload
    raise ValueError(f"Desteklenmeyen kodlama: {enc}")


class SkipFrame(Exception):
    """_C bayrak karesi: firmware bu karede önceki görüntüyü ekranda bırakır."""


def decode_frame(frame: bytes) -> Image.Image:
    """Tek bir EAF karesini (ilk 2 bayt 0x5A5A magic) RGBA görüntüye çevirir."""
    d = frame[2:]
    if d[:2] == b"_C":
        raise SkipFrame()
    if d[:2] != b"_S":
        raise ValueError("Desteklenmeyen kare formatı (_S bekleniyordu)")
    bit_depth = d[9]
    width, height, blocks, block_height = struct.unpack_from("<4H", d, 10)
    block_lens = struct.unpack_from(f"<{blocks}I", d, 18)
    num_colors = 1 << bit_depth if bit_depth != 24 else 0
    palette_off = 18 + blocks * 4
    palette = d[palette_off : palette_off + num_colors * 4]
    data_off = palette_off + num_colors * 4

    if bit_depth != 8:
        raise ValueError(f"Yalnızca 8-bit paletli kareler destekleniyor (bit_depth={bit_depth})")

    pal = np.zeros((256, 4), dtype=np.uint8)
    for i in range(num_colors):
        b, g, r, a = palette[i * 4 : i * 4 + 4]
        if (b, g, r, a) == (0, 0, 0, 0):
            pal[i] = (0, 0, 0, 0)
        else:
            pal[i] = (r, g, b, 255)

    idx = bytearray()
    off = data_off
    for blen in block_lens:
        block = d[off : off + blen]
        off += blen
        decoded = decode_block(block, width, block_height)
        decoded = decoded[: width * block_height].ljust(width * block_height, b"\x00")
        idx += decoded
    idx = np.frombuffer(bytes(idx[: width * height]), dtype=np.uint8).reshape(height, width)
    return Image.fromarray(pal[idx], "RGBA")


def decode_eaf(path: Path) -> list[Image.Image]:
    data = path.read_bytes()
    if data[0] != 0x89 or data[1:4] not in (b"EAF", b"AAF"):
        raise ValueError(f"{path.name}: geçersiz EAF başlığı")
    total_frames = struct.unpack_from("<I", data, 4)[0]
    table = [struct.unpack_from("<II", data, 16 + i * 8) for i in range(total_frames)]
    base = 16 + total_frames * 8
    frames: list[Image.Image] = []
    for size, offset in table:
        try:
            frames.append(decode_frame(data[base + offset : base + offset + size]))
        except SkipFrame:
            if frames:
                frames.append(frames[-1])
    return frames


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    meta = {}
    for eaf in sorted(src.glob("*.eaf")):
        try:
            frames = decode_eaf(eaf)
        except Exception as exc:
            print(f"[ATLANDI] {eaf.name}: {exc}")
            continue
        out_dir = dst / eaf.stem.lower()
        out_dir.mkdir(parents=True, exist_ok=True)
        for i, fr in enumerate(frames):
            fr.save(out_dir / f"{i:03d}.png")
        meta[eaf.stem.lower()] = {"frames": len(frames), "size": list(frames[0].size)}
        print(f"[OK] {eaf.name}: {len(frames)} kare, {frames[0].size}")
    (dst / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
