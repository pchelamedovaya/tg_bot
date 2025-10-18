import os
import logging
from flask import Flask, request, jsonify
import requests
from dotenv import load_dotenv

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
print("TELEGRAM_TOKEN:", TELEGRAM_TOKEN)
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
START_HELP_TEXT = (
    "Я помогу ответить на экзаменационный вопрос по «Операционным системам».\n"
    "Присылайте вопрос — фото или текстом."
)
ONLY_TEXT_OR_PHOTO = "Я могу обработать только текстовое сообщение или фотографию."


def telegram_send_message(chat_id: int, text: str):
    url = f"{TELEGRAM_API}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    resp = requests.post(url, json=payload, timeout=10)
    logging.info("sendMessage status: %s", resp.status_code)
    return resp


@app.route("/webhook", methods=["POST"])
def webhook():
    update = request.get_json(force=True)
    logging.info("Got update: %s", update.get("update_id"))
    if "message" not in update:
        return jsonify({}), 200

    msg = update["message"]
    chat_id = msg["chat"]["id"]

    if "text" in msg and msg["text"].startswith("/"):
        cmd = msg["text"].split()[0]
        if cmd in ("/start", "/help"):
            telegram_send_message(chat_id, START_HELP_TEXT)
            return jsonify({}), 200

    telegram_send_message(chat_id, ONLY_TEXT_OR_PHOTO)
    return jsonify({}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8080)))
