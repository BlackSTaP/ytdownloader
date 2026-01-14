#!/usr/bin/env bash
# exit on error
set -o errexit

# Устанавливаем python библиотеки
pip install -r requirements.txt

# Скачиваем и устанавливаем FFmpeg (статическую сборку)
if [ ! -d "ffmpeg" ]; then
  mkdir ffmpeg
  curl -L https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz -o ffmpeg.tar.xz
  tar -xf ffmpeg.tar.xz -C ffmpeg --strip-components=1
fi

# Добавляем FFmpeg в PATH для текущей сессии
export PATH=$PATH:$(pwd)/ffmpeg/bin
