#!/usr/bin/env bash
# Восстановить исходный CSV в свежем клоне до первого dvc push.
# URL закреплён на commit исходного проекта, а итог сверяется с DVC-указателем.
set -euo pipefail

cd "$(dirname "$0")/.."

SOURCE_URL="https://raw.githubusercontent.com/SuperStas22/logP-Prediction/b5c3068be91ed619cfc7b20851cdadba452374d8/logP-707/logP-14000.csv"
TARGET="data/logP-14000.csv"
EXPECTED_MD5="281ffae6e4e238e181d19c49b8410db1"

mkdir -p data
curl --fail --location --show-error "$SOURCE_URL" --output "$TARGET"

# Рабочая версия датасета сохраняла имя старого индексного столбца. Python
# используется вместо sed -i, потому что его синтаксис различается в GNU/macOS.
uv run python -c \
  'from pathlib import Path; p = Path("data/logP-14000.csv"); s = p.read_text(); p.write_text("Unnamed: 0.1," + s[1:])'
# Существующий скрипт удаляет ровно 13 строк с пустыми ячейками.
uv run python scripts/clean_dataset.py "$TARGET"

ACTUAL_MD5=$(uv run python -c \
  'from pathlib import Path; from logp.data import file_md5; print(file_md5(Path("data/logP-14000.csv")))')
if [ "$ACTUAL_MD5" != "$EXPECTED_MD5" ]; then
  echo "Ошибка: ожидался MD5 $EXPECTED_MD5, получен $ACTUAL_MD5" >&2
  exit 1
fi

echo "Датасет восстановлен: $TARGET ($ACTUAL_MD5)"
