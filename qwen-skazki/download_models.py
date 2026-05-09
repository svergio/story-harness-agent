"""
Скачивание лёгких моделей Qwen (0.5B и 1.5B) для ARM/Mac с MPS.
Кэш Hugging Face: после загрузки generate.py использует модели без повторной загрузки.
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT / "src"))

MODELS = [
    "Qwen/Qwen2.5-0.5B-Instruct",
    "Qwen/Qwen2.5-1.5B-Instruct",
]


def main() -> None:
    from qwen_skazki.infrastructure import check_environment, get_device_map, load_llm

    print("Проверка окружения...")
    ok, dev = check_environment()
    if not ok:
        print(f"FAIL: {dev}")
        sys.exit(1)
    print(f"Устройство: {dev}")

    for i, model_id in enumerate(MODELS, 1):
        print(f"[{i}/{len(MODELS)}] Загрузка {model_id}...")
        try:
            load_llm(model_id, trust_remote_code=False)
            print(f"OK: {model_id}")
        except Exception as e:
            print(f"FAIL: {e}")
            sys.exit(1)

    print("Готово. Обе модели в кэше. Запуск: --model Qwen/Qwen2.5-0.5B-Instruct или Qwen/Qwen2.5-1.5B-Instruct")


if __name__ == "__main__":
    main()
