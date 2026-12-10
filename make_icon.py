"""Generate KakaoSender app icon (.ico + .png) - KakaoTalk style chat bubble."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

OUT_DIR = Path(__file__).parent
KAKAO_YELLOW = (254, 229, 0)
KAKAO_DARK = (62, 30, 30)
WHITE = (255, 255, 255)


def make_bubble(size: int) -> Image.Image:
    """Create a single chat bubble icon at given size."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 둥근 사각형 말풍선
    margin = size // 10
    bubble_w = size - 2 * margin
    bubble_h = int(bubble_w * 0.8)
    radius = bubble_w // 5
    bubble_top = margin
    bubble_bottom = bubble_top + bubble_h

    # 그림자 (어두운 배경)
    shadow_offset = max(1, size // 64)
    draw.rounded_rectangle(
        [margin + shadow_offset, bubble_top + shadow_offset,
         margin + bubble_w + shadow_offset, bubble_bottom + shadow_offset],
        radius=radius,
        fill=(0, 0, 0, 60),
    )

    # 말풍선 본체 (카카오 노랑)
    draw.rounded_rectangle(
        [margin, bubble_top, margin + bubble_w, bubble_bottom],
        radius=radius,
        fill=KAKAO_YELLOW,
    )

    # 말풍선 꼬리 (왼쪽 아래)
    tail_w = bubble_w // 4
    tail_h = size // 7
    tail_x = margin + bubble_w // 5
    tail_y = bubble_bottom - 1
    draw.polygon(
        [
            (tail_x, tail_y),
            (tail_x + tail_w, tail_y),
            (tail_x + tail_w // 3, tail_y + tail_h),
        ],
        fill=KAKAO_YELLOW,
    )

    # "K" 또는 "ㅋ" 텍스트 - 큰 사이즈만
    if size >= 48:
        try:
            font_size = int(bubble_h * 0.6)
            try:
                font = ImageFont.truetype("malgun.ttf", font_size)
            except Exception:
                try:
                    font = ImageFont.truetype("arial.ttf", font_size)
                except Exception:
                    font = ImageFont.load_default()
            text = "ㅋ"
            try:
                bbox = draw.textbbox((0, 0), text, font=font)
                tw = bbox[2] - bbox[0]
                th = bbox[3] - bbox[1]
                tx = margin + (bubble_w - tw) // 2 - bbox[0]
                ty = bubble_top + (bubble_h - th) // 2 - bbox[1]
            except Exception:
                tw, th = font.getsize(text) if hasattr(font, "getsize") else (font_size, font_size)
                tx = margin + (bubble_w - tw) // 2
                ty = bubble_top + (bubble_h - th) // 2
            draw.text((tx, ty), text, font=font, fill=KAKAO_DARK)
        except Exception:
            pass
    else:
        # 작은 사이즈는 점 3개 (말풍선 안)
        dot_y = bubble_top + bubble_h // 2
        dot_r = max(1, size // 16)
        gap = bubble_w // 5
        cx = margin + bubble_w // 2
        for off in (-gap, 0, gap):
            draw.ellipse(
                [cx + off - dot_r, dot_y - dot_r, cx + off + dot_r, dot_y + dot_r],
                fill=KAKAO_DARK,
            )

    return img


def main():
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [make_bubble(s) for s in sizes]

    # PNG 미리보기 (256px)
    images[-1].save(OUT_DIR / "icon.png")

    # .ico (다중 사이즈)
    images[-1].save(
        OUT_DIR / "icon.ico",
        format="ICO",
        sizes=[(s, s) for s in sizes],
    )
    print(f"Generated: {OUT_DIR / 'icon.ico'}")
    print(f"Generated: {OUT_DIR / 'icon.png'}")


if __name__ == "__main__":
    main()
