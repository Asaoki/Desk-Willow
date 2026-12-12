import json
import urllib.error
import urllib.request
from pathlib import Path

KEY_FILE = Path("willow/openrouter_key.txt")
API_KEY = (
    KEY_FILE.read_text(encoding="utf-8").strip()
    if KEY_FILE.exists()
    else "sk-or-v1-ВСТАВЬТЕ_СЮДА_ВАШ_КЛЮЧ"
)

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
    "HTTP-Referer": "http://localhost",
    "X-Title": "Willow Key Test",
}

print("=== 1. Метаданные ключа (/api/v1/key) ===")
try:
    req = urllib.request.Request("https://openrouter.ai/api/v1/key", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        print(json.dumps(json.loads(r.read().decode("utf-8")), indent=2, ensure_ascii=False))
except urllib.error.HTTPError as e:
    print(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')}")
except Exception as e:
    print(f"Ошибка сети: {e}")

print("\n=== 2. Тест бесплатного роутера (openrouter/free) ===")
payload = {
    "model": "openrouter/free",
    "messages": [{"role": "user", "content": "Ответь одним словом: привет"}],
    "max_tokens": 1024,
}
try:
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
        choice = (data.get("choices") or [{}])[0]
        print("Выбранная модель:", data.get("model"))
        print("finish_reason:", choice.get("finish_reason"))
        print("Ответ:", repr((choice.get("message") or {}).get("content")))
        print("Токены (usage):", data.get("usage"))
except urllib.error.HTTPError as e:
    print(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')}")
except Exception as e:
    print(f"Ошибка запроса: {e}")