#!/usr/bin/env bash
# Run from the shop server after fetching the catalog-card-details branch.
set -euo pipefail
cd /root/Shop
ref=$(git rev-parse --verify "FETCH_HEAD^{commit}")
work=$(mktemp -d .vision-install.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
for file in main.py shop_vision.py; do
  git show "$ref:$file" > "$work/$file"
  python3 -m py_compile "$work/$file"
done
if ! python3 -m venv .vision-env; then
  echo 'Установи python3-venv и повтори команду.'
  exit 1
fi
.vision-env/bin/python -m pip install --disable-pip-version-check 'onnxruntime>=1.20,<2' 'tokenizers==0.21.4' 'pillow>=10' numpy
mkdir -p .shop-model
ln -s "$PWD/.shop-model" "$work/.shop-model"
.vision-env/bin/python "$work/shop_vision.py" --setup
backup="main.py.before-vision.$(date +%Y%m%d-%H%M%S)"
cp -p main.py "$backup"
chmod --reference=main.py "$work/main.py"
mv "$work/shop_vision.py" shop_vision.py
mv "$work/main.py" main.py
if systemctl restart shop.service && sleep 6 && systemctl is-active --quiet shop.service; then
  echo "active — отправь боту /vision 5. Копия прежнего файла: $backup"
else
  echo 'Запуск не удался. Возвращаю прежний main.py.'
  cp -p "$backup" main.py
  systemctl restart shop.service
  exit 1
fi
