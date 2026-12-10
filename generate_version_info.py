"""Generate PyInstaller Windows PE version resource file (file_version_info.txt)."""
from pathlib import Path
from config import APP_VERSION

parts = [int(x) if x.isdigit() else 0 for x in APP_VERSION.split(".")]
while len(parts) < 4:
    parts.append(0)
v_tuple = tuple(parts[:4])

CONTENT = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v_tuple},
    prodvers={v_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '041204B0',
        [StringStruct('CompanyName', '일팔칠구강남에이아이스쿨주식회사'),
        StringStruct('FileDescription', '1879 Kakao Sender Desktop Application'),
        StringStruct('FileVersion', '{APP_VERSION}'),
        StringStruct('InternalName', 'KakaoSender'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 일팔칠구강남에이아이스쿨주식회사. All rights reserved.'),
        StringStruct('OriginalFilename', 'KakaoSender.exe'),
        StringStruct('ProductName', '1879 Kakao Sender'),
        StringStruct('ProductVersion', '{APP_VERSION}')])
      ]),
    VarFileInfo([VarStruct('Translation', [1042, 1200])])
  ]
)
"""

if __name__ == "__main__":
    out = Path(__file__).parent / "file_version_info.txt"
    out.write_text(CONTENT, encoding="utf-8")
    print(f"Generated {out} for v{APP_VERSION}")
