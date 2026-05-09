"""
Проверка окружения и инициализации до запуска генерации.
Запуск без флагов: проверка модулей и устройства.
С --load-model: дополнительно загрузка LLM (долго при первом запуске).
"""
import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(_ROOT / "src"))

from qwen_skazki.infrastructure import check_environment, get_device_map, load_llm


def main() -> None:
    p = argparse.ArgumentParser(description="Проверка окружения и инициализации LLM")
    p.add_argument("--load-model", action="store_true", help="Загрузить модель (проверка полной инициализации)")
    p.add_argument("--model", default="Qwen/Qwen2.5-7B-Instruct")
    p.add_argument("--trust-remote-code", action="store_true")
    p.add_argument("--load-in-4bit", action="store_true", help="Загрузка в 4-bit (для 14B на 18 GB)")
    args = p.parse_args()

    print("Проверка модулей...")
    ok, msg = check_environment()
    if not ok:
        print(f"FAIL: {msg}")
        sys.exit(1)
    print(f"OK: torch, transformers. Устройство: {msg}")

    if not args.load_model:
        print("Инициализация LLM не запускалась (используйте --load-model для проверки загрузки).")
        return

    print("Инициализация LLM...")
    try:
        llm = load_llm(
            args.model,
            trust_remote_code=args.trust_remote_code,
            load_in_4bit=args.load_in_4bit,
        )
        dev = get_device_map()
        print(f"OK: LLM загружен, device_map={dev}")
    except Exception as e:
        print(f"FAIL: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
