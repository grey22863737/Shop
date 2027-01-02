#!/usr/bin/env bash
# Run after fast-forwarding the catalog-card-details branch.
set -euo pipefail
cd "$(dirname "$0")"
git diff --quiet HEAD -- main.py || { echo "Есть локальные изменения main.py. Запуск отменён."; exit 1; }
prev=$(git rev-parse --verify 'ORIG_HEAD^{commit}' 2>/dev/null || true)
if [[ -z "$prev" ]] || ! git merge-base --is-ancestor "$prev" HEAD || git diff --quiet "$prev" HEAD -- main.py; then
    prev=$(git log -2 --format=%H -- main.py | tail -1)
fi
backup=$(mktemp .main-before-ocr.XXXXXX)
git show "$prev:main.py" > "$backup"
chmod --reference=main.py "$backup"
echo "Копия предыдущей версии: $backup"
restore() {
    if ! git diff --quiet HEAD -- main.py; then
        echo "main.py изменился во время обновления. Автовозврат отменён."
        exit 1
    fi
    cp -p "$backup" main.py
    echo "Возвращена предыдущая версия main.py."
}
if ! python3 -m py_compile main.py; then
    restore
    exit 1
fi
if ! tesseract --list-langs 2>/dev/null | grep -qx eng; then
    if ! DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends --no-remove tesseract-ocr tesseract-ocr-eng; then
        echo "Не удалось установить Tesseract. Витрина может работать без распознавания."
    fi
fi
if ! tesseract --list-langs 2>/dev/null | grep -qx eng; then
    echo "Нет английского OCR. Проверь /autofix после установки Tesseract."
fi
if systemctl restart shop && sleep 8 && systemctl is-active --quiet shop; then
    echo "shop active. Статус в боте — /autofix"
else
    echo "Сервис не запустился."
    restore
    systemctl restart shop
    sleep 5
    systemctl is-active shop
    exit 1
fi
