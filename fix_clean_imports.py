import os
from pathlib import Path

renames = [
    ("sys_media_adapter", "sys_media_adapter"),
    ("sys_prompt_dialog", "sys_prompt_dialog"),
    ("sys_audio_codec", "sys_audio_codec"),
    ("sys_notify_dialog", "sys_notify_dialog"),
    ("audio_sync_mixin", "audio_sync_mixin"),
    ("display_cache", "display_cache"),
    ("socket_sync_service", "socket_sync_service"),
    ("input_pipeline", "input_pipeline"),
    ("network_dispatch", "network_dispatch"),
    ("sys_service_agent", "sys_service_agent"),
    ("sys_runtime_update", "sys_runtime_update"),
    ("client_telemetry_mixin", "client_telemetry_mixin"),
]

root_dir = Path(".")
dev_dir = Path("_dev_source")

for py_file in root_dir.glob("*.py"):
    with open(py_file, "r", encoding="utf-8") as f:
        content = f.read()

    changed = False
    for old, new in renames:
        if old in content:
            content = content.replace(old, new)
            changed = True

    if changed:
        with open(py_file, "w", encoding="utf-8") as f:
            f.write(content)
        dev_file = dev_dir / py_file.name
        if dev_dir.exists():
            with open(dev_file, "w", encoding="utf-8") as f:
                f.write(content)

print("Batch rename completed!")
