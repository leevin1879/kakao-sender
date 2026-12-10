"""OCR 입력용 이미지 전처리 / 카카오톡 행 분리."""
import base64
import io
import tempfile
import time
from pathlib import Path


def crop_to_content(img):
    """배경(상단-좌측 픽셀) 기준으로 여백 자동 제거 후 패딩 12px 추가."""
    try:
        from PIL import Image, ImageChops

        bg = img.getpixel((0, 0))
        background = Image.new(img.mode, img.size, bg)
        diff = ImageChops.difference(img, background)
        bbox = diff.getbbox()
        if not bbox:
            return img
        left, top, right, bottom = bbox
        pad = 12
        left = max(0, left - pad)
        top = max(0, top - pad)
        right = min(img.width, right + pad)
        bottom = min(img.height, bottom + pad)
        cropped = img.crop((left, top, right, bottom))
        if cropped.width < 40 or cropped.height < 40:
            return img
        return cropped
    except Exception:
        return img


def prepare_ocr_image_b64(image_path, max_side=480, quality=40):
    """OCR 모델에 전달할 이미지 base64 인코딩. 긴 변 max_side로 리사이즈, JPEG."""
    try:
        from PIL import Image

        img = Image.open(image_path)
        img = img.convert("RGB")
        img = crop_to_content(img)
        longest = max(img.size)
        if longest > max_side:
            scale = max_side / longest
            new_size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
            img = img.resize(new_size)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        image_bytes = Path(image_path).read_bytes()
        return base64.b64encode(image_bytes).decode("ascii")


def make_kakao_row_images(img):
    """카카오톡 친구 목록 캡처에서 행 단위로 이미지 분리 (numpy 사용)."""
    try:
        import numpy as np

        width, height = img.size
        if height < 700 or width < 360:
            return []

        y0 = max(0, int(height * 0.075))
        y1 = min(height, int(height * 0.95))
        x0 = max(0, int(width * 0.025))
        x1 = min(width, int(width * 0.92))
        region = np.array(img)[y0:y1, x0:x1]
        brightness = region.mean(axis=2)
        mask = brightness > 95
        counts = mask.sum(axis=1)
        smooth = np.convolve(counts, np.ones(9) / 9, mode="same")
        active = smooth > max(18, width * 0.018)

        groups = []
        in_group = False
        start = 0
        for idx, value in enumerate(active):
            if value and not in_group:
                start = idx
                in_group = True
            if in_group and (not value or idx == len(active) - 1):
                end = idx
                top = start + y0
                bottom = end + y0
                if bottom - top >= 45:
                    groups.append((top, bottom))
                in_group = False

        if len(groups) < 4:
            return []

        paths = []
        left = int(width * 0.12) if width >= 700 else 0
        right = min(width, int(width * 0.92))
        stamp = int(time.time())
        for index, (top, bottom) in enumerate(groups, 1):
            crop_top = max(0, top - 24)
            crop_bottom = min(height, bottom + 24)
            if crop_bottom - crop_top < 70:
                continue
            row = img.crop((left, crop_top, right, crop_bottom))
            temp_path = Path(tempfile.gettempdir()) / f"kakao_sender_ocr_row_{stamp}_{index}.jpg"
            row.save(temp_path, format="JPEG", quality=92, optimize=True)
            paths.append(temp_path)
        return paths
    except Exception:
        return []


def make_ocr_work_images(image_path):
    """OCR 입력 이미지 분리 - 행 분리 우선, 실패 시 청크 분할."""
    try:
        from PIL import Image

        img = Image.open(image_path).convert("RGB")
        img = crop_to_content(img)
        row_paths = make_kakao_row_images(img)
        if len(row_paths) >= 4:
            return row_paths

        if img.height <= 900 or img.height <= img.width * 1.4:
            return [Path(image_path)]

        paths = []
        chunk_height = 190
        overlap = 35
        y = 0
        index = 1
        while y < img.height:
            bottom = min(img.height, y + chunk_height)
            chunk = img.crop((0, y, img.width, bottom))
            if chunk.height >= 80:
                temp_path = (
                    Path(tempfile.gettempdir())
                    / f"kakao_sender_ocr_part_{int(time.time())}_{index}.jpg"
                )
                chunk.save(temp_path, format="JPEG", quality=90, optimize=True)
                paths.append(temp_path)
                index += 1
            if bottom >= img.height:
                break
            y = max(0, bottom - overlap)
        return paths or [Path(image_path)]
    except Exception:
        return [Path(image_path)]
