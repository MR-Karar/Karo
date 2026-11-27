import webview
import requests
import json
import os
import sys
import shutil
import webbrowser
import threading
import logging
import ctypes

logging.getLogger('pywebview').setLevel(logging.CRITICAL)

try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("karo.taskmanager.app.1.0")
except:
    pass

if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
    RESOURCE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR

DATA_FILE = os.path.join(BASE_DIR, "karo_data.json")
BACKUP_FILE = os.path.join(BASE_DIR, "karo_data.backup.json")
OLD_DATA_FILE = os.path.join(BASE_DIR, "app_data.json")

FIXED_MODEL = "openrouter/free"


class Api:
    def __init__(self):
        self.window = None
        self.data = self.load_data()
        self.session = requests.Session()

    def set_window(self, window):
        self.window = window

    def load_data(self):
        for path in [DATA_FILE, BACKUP_FILE, OLD_DATA_FILE]:
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                        if isinstance(loaded, dict) and ("tasks" in loaded or "ideas" in loaded):
                            if path != DATA_FILE:
                                with open(DATA_FILE, "w", encoding="utf-8") as nf:
                                    json.dump(loaded, nf, ensure_ascii=False, indent=2)
                            return loaded
                except:
                    continue
        return {
            "api_key": "",
            "tasks": [],
            "ideas": []
        }

    def save_data(self, new_data):
        if not isinstance(new_data, dict):
            return False
        if os.path.exists(DATA_FILE):
            try:
                shutil.copy2(DATA_FILE, BACKUP_FILE)
            except:
                pass
        self.data = new_data
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        return True

    def get_initial_data(self):
        return self.data

    def open_external_url(self, url):
        webbrowser.open(url)

    def test_api_key(self, api_key):
        api_key = api_key.strip()
        if not api_key:
            return {"ok": False, "message": "⚠️ يرجى إدخال المفتاح أولاً قبل الاختبار."}

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Karo"
        }
        payload = {
            "model": FIXED_MODEL,
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 5
        }
        try:
            res = self.session.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=15
            )
            data = res.json()
            if res.status_code == 200 and "choices" in data:
                return {"ok": True, "message": "✅ ممتاز! المفتاح شغال 100% ومتصل بالذكاء الاصطناعي بنجاح."}
            else:
                err_msg = data.get("error", {}).get("message", "المفتاح غير صالح أو رصيدك غير كافٍ.")
                return {"ok": False, "message": f"❌ فشل الاختبار: {err_msg}"}
        except Exception as e:
            return {"ok": False, "message": f"⚠️ تعذر الاتصال بالإنترنت: {str(e)}"}

    def _stream_openrouter(self, messages, js_callback_name, max_tokens=900):
        def worker():
            api_key = self.data.get("api_key", "").strip()
            if not api_key:
                err = json.dumps({"error": "يرجى إدخال مفتاح OpenRouter API أولاً من زر الإعدادات (⚙️) في الأعلى."},
                                 ensure_ascii=False)
                if self.window:
                    self.window.evaluate_js(f"{js_callback_name}({err})")
                return

            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "http://localhost",
                "X-Title": "Karo"
            }
            payload = {
                "model": FIXED_MODEL,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.4,
                "stream": True
            }

            try:
                with self.session.post(
                        "https://openrouter.ai/api/v1/chat/completions",
                        headers=headers,
                        json=payload,
                        stream=True,
                        timeout=35
                ) as response:
                    if response.status_code != 200:
                        try:
                            err_data = json.loads(response.content.decode("utf-8", errors="replace"))
                            msg = err_data.get("error", {}).get("message", f"خطأ رقم {response.status_code}")
                        except:
                            msg = f"خطأ في الاتصال بالخادم ({response.status_code})"
                        err_json = json.dumps({"error": msg}, ensure_ascii=False)
                        if self.window:
                            self.window.evaluate_js(f"{js_callback_name}({err_json})")
                        return

                    for raw_line in response.iter_lines(decode_unicode=False):
                        if not raw_line:
                            continue
                        line = raw_line.decode("utf-8", errors="replace")
                        if line.startswith("data: "):
                            data_str = line[6:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_str)
                                delta = chunk.get("choices", [{}])[0].get("delta", {})
                                content_piece = delta.get("content", "")
                                if content_piece and self.window:
                                    piece_json = json.dumps({"chunk": content_piece}, ensure_ascii=False)
                                    self.window.evaluate_js(f"{js_callback_name}({piece_json})")
                            except:
                                continue

                if self.window:
                    self.window.evaluate_js(f"{js_callback_name}({{\"done\": true}})")

            except Exception as e:
                err_json = json.dumps({"error": f"تعذر الاتصال بالإنترنت: {str(e)}"}, ensure_ascii=False)
                if self.window:
                    self.window.evaluate_js(f"{js_callback_name}({err_json})")

        threading.Thread(target=worker, daemon=True).start()
        return True

    def start_task_ai_stream(self, title, category, details):
        prompt = f"""المهمة/المشكلة: {title} | التصنيف: {category} | التفاصيل: {details if details else 'لا توجد'}
أجب بالعربية مباشرة وباختصار وتركيز (بدون مقدمات أو خاتمة) وفق 3 أقسام:
1. 💡 الحلول المقترحة:
2. 🛤️ مسار الحل (خطوة بخطوة):
3. 📚 مصادر ومراجع مقترحة:"""

        self._stream_openrouter([{"role": "user", "content": prompt}], "onTaskStreamEvent", max_tokens=850)
        return True

    def start_chat_stream(self, user_message, chat_history):
        tasks = self.data.get("tasks", [])
        ideas = self.data.get("ideas", [])

        tasks_summary = "\n".join([
            f"- خطوة {t['step']}: {t['title']} ({'مكتملة' if t['completed'] else 'قيد التنفيذ'}) | التفاصيل: {t.get('details', '')}"
            for t in tasks
        ])
        ideas_summary = "\n".join([
            f"- {i['title']}: {i.get('description', '')[:140]}"
            for i in ideas
        ])

        system_prompt = f"""أنت "Karo"، مساعد ذكي سريع ومباشر مدمج داخل تطبيق إدارة المهام والمشاكل وبنك الأفكار.
أجب باللغة العربية بأسلوب واضح، عملي، ومباشر.
المهام والمشاكل المسجلة حالياً لدى المستخدم:
{tasks_summary if tasks_summary else 'لا توجد مهام مسجلة حالياً.'}

أفكار المشاريع المسجلة لديه:
{ideas_summary if ideas_summary else 'لا توجد أفكار مسجلة حالياً.'}"""

        messages = [{"role": "system", "content": system_prompt}]
        for msg in chat_history[-6:]:
            messages.append({"role": msg["role"], "content": msg["content"]})
        messages.append({"role": "user", "content": user_message})

        self._stream_openrouter(messages, "onChatStreamEvent", max_tokens=900)
        return True


if __name__ == '__main__':
    api = Api()
    html_path = os.path.join(RESOURCE_DIR, 'index.html')
    icon_path = os.path.join(RESOURCE_DIR, 'karo.ico')
    window = webview.create_window(
        'Karo',
        html_path,
        js_api=api,
        width=1360,
        height=850,
        min_size=(950, 650),
        background_color='#050811'
    )
    api.set_window(window)
    webview.start(icon=icon_path if os.path.exists(icon_path) else None)