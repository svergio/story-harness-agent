"""
Клонирование репозиториев Qwen с GitHub (QwenLM).
Результат в models/<repo_name>. Далее: --model models/Qwen2.5/... или путь к чекпоинту.
"""
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
MODELS_DIR = _ROOT / "models"

REPOS = [
    ("https://github.com/QwenLM/Qwen2.5.git", "Qwen2.5"),
    ("https://github.com/QwenLM/Qwen3.git", "Qwen3"),
]


def run(cmd: list[str], cwd: Path | None = None) -> bool:
    r = subprocess.run(cmd, cwd=cwd or _ROOT)
    return r.returncode == 0


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    for url, name in REPOS:
        dest = MODELS_DIR / name
        if dest.exists():
            print(f"Уже есть: {dest}. Пропуск.")
            continue
        print(f"Клонирование {url} -> {dest}...")
        if not run(["git", "clone", "--depth", "1", url, str(dest)]):
            print(f"FAIL: git clone {url}")
            sys.exit(1)
        if run(["git", "lfs", "pull"], cwd=dest):
            print(f"Git LFS pull в {dest} выполнен.")
        else:
            print(f"Git LFS не использовался или не установлен; чекпоинты при необходимости скачайте отдельно.")

    for _, name in REPOS:
        dest = MODELS_DIR / name
        if dest.exists():
            print(f"Готово: {dest}")
    print("Загрузка модели из локального пути: --model models/Qwen2.5/... (путь к папке с config.json и весами)")


if __name__ == "__main__":
    main()
