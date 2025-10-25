#!/bin/bash
set -e

echo "Сборка tgBot.zip..."

rm -rf tgBot.zip

mkdir -p build
cd build

cp -r ../src/* .

pip install -r requirements.txt -t . --no-cache-dir

find . -name "*.pyc" -delete
find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

zip -r ../tgBot.zip . -x "*.git*" "*.pyc" "__pycache__/*"

cd ..
rm -rf build

echo "Размер tgBot.zip: $(du -h tgBot.zip | cut -f1)"
echo "tgBot.zip успешно создан"
