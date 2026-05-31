"""
Запуск задачи через MAS-coding API.
Использование: python run_task.py
"""
import urllib.request
import urllib.error
import json

URL = "http://localhost:8000/run"

PAYLOAD = {
    "target_claude_md": "C:/Users/Nikolai/projects/transcription-pipeline/CLAUDE.md",
    "target_workspace": "C:/Users/Nikolai/projects/transcription-pipeline",
}

data = json.dumps(PAYLOAD).encode()
req = urllib.request.Request(URL, data=data, headers={"Content-Type": "application/json"})

try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read())
        print("✅ Задача запущена!")
        print(f"   thread_id : {result['thread_id']}")
        print(f"   status    : {result['status']}")
        print("\nСледите за уведомлениями в Telegram.")
except urllib.error.URLError as e:
    print(f"❌ Сервер не отвечает: {e}")
    print("Убедитесь что сервер запущен: uvicorn mas_coding.server:app --port 8000")
