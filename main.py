import os
import re
import uuid
import yt_dlp
from fastapi import FastAPI, Request, Form, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.templating import Jinja2Templates

app = FastAPI()
templates = Jinja2Templates(directory="templates")

# Папка для временного хранения загрузок
DOWNLOAD_DIR = "downloads"
if not os.path.exists(DOWNLOAD_DIR):
    os.makedirs(DOWNLOAD_DIR)

def cleanup_file(path: str):
    """Удаляет файл после отправки пользователю"""
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception as e:
        print(f"Error removing file: {e}")

def sanitize_filename(name: str) -> str:
    """Убираем запрещенные символы из названия файла для Windows/Linux"""
    # Заменяем все спецсимволы на пустоту, оставляем только безопасные
    # Стрипим пробелы по краям
    safe_name = re.sub(r'[\\/*?:"<>|]', "", name).strip()
    return safe_name if safe_name else "video"

@app.get("/")
def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/api/info")
async def get_video_info(request: Request):
    data = await request.json()
    url = data.get("url")
    
    if not url:
        return JSONResponse({"error": "URL is required"}, status_code=400)

    try:
        # Получаем инфо без скачивания
        ydl_opts = {'quiet': True}
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
            formats = []
            seen_res = set()
            
            # Собираем доступные форматы
            if 'formats' in info:
                for f in info['formats']:
                    # Берем только mp4 видео, у которых есть информация о высоте
                    if f.get('height') and f.get('ext') == 'mp4':
                        res = f"{f['height']}p"
                        if res not in seen_res:
                            formats.append({
                                "format_id": f['format_id'],
                                "resolution": res,
                                "note": f.get('format_note', '')
                            })
                            seen_res.add(res)
            
            # Сортируем: 1080p, 720p и т.д.
            formats.sort(key=lambda x: int(x['resolution'].replace('p', '')), reverse=True)

            return {
                "title": info.get('title'),
                "thumbnail": info.get('thumbnail'),
                "duration": info.get('duration_string'),
                "formats": formats
            }
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)

@app.post("/download")
async def download_video(
    background_tasks: BackgroundTasks,
    url: str = Form(...),
    quality: str = Form(...) # Ожидаем высоту, например "1080"
):
    # 1. Генерируем уникальное имя для файла на диске (чтобы не было конфликтов)
    temp_id = f"{uuid.uuid4()}"
    filepath = os.path.join(DOWNLOAD_DIR, temp_id)
    
    # 2. Получаем настоящее название видео, чтобы отдать файл красиво
    # Мы делаем быстрый запрос info, чтобы узнать Title
    try:
        with yt_dlp.YoutubeDL({'quiet': True}) as ydl:
            info_dict = ydl.extract_info(url, download=False)
            video_title = info_dict.get('title', 'video')
            safe_title = sanitize_filename(video_title)
    except Exception:
        # Если не удалось получить название, будет дефолтное
        safe_title = f"video_{quality}p"

    # Итоговое имя файла, которое увидит пользователь
    download_filename = f"{safe_title}.mp4"

    # 3. Настройка скачивания
    # bestvideo[height<=X] -> берет лучшее видео, но не больше выбранного разрешения
    # +bestaudio -> добавляет лучший звук
    # merge_output_format: mp4 -> склеивает всё в mp4
    format_str = f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"

    ydl_opts = {
        'format': format_str,
        'outtmpl': f'{filepath}.%(ext)s', # Сохраняем под ID
        'merge_output_format': 'mp4',
        'quiet': True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        
        # yt-dlp мог сохранить как .mp4 (если склейка прошла) или .mkv
        # Мы форсировали merge в mp4, так что ищем .mp4
        final_file_on_disk = f"{filepath}.mp4"
        
        if not os.path.exists(final_file_on_disk):
             # На случай если merge не сработал и файл записался с другим расширением
             return JSONResponse({"error": "Ошибка обработки файла (FFmpeg установлен?)"}, status_code=500)

        # Ставим задачу на удаление файла после того, как он уйдет пользователю
        background_tasks.add_task(cleanup_file, final_file_on_disk)
        
        # 4. Отправляем файл
        # Параметр filename=... говорит браузеру, как назвать файл при сохранении
        return FileResponse(
            final_file_on_disk, 
            media_type='video/mp4', 
            filename=download_filename 
        )

    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

if __name__ == "__main__":
    import uvicorn
    # 0.0.0.0 позволяет доступ извне (важно для Docker/Render)
    # Port берем из окружения или ставим 8000
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
