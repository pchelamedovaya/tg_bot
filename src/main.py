import os
import logging
from flask import Flask, request, jsonify
import requests
from dotenv import load_dotenv
import boto3
from openai import OpenAI
from yandex_cloud_ml_sdk import YCloudML
import base64
import json

load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
YANDEX_ACCESS_KEY = os.getenv("YANDEX_ACCESS_KEY")
YANDEX_SECRET_KEY = os.getenv("YANDEX_SECRET_KEY")
YC_SECRET_KEY = os.getenv("YC_SECRET_KEY")
YC_FOLDER_ID = os.getenv("YC_FOLDER_ID")
YANDEX_BUCKET = os.getenv("YANDEX_BUCKET")
YANDEX_OBJECT_KEY = os.getenv("YANDEX_OBJECT_KEY")
IAM_TOKEN = os.getenv("IAM_TOKEN")

START_HELP_TEXT = (
    "Я помогу ответить на экзаменационный вопрос по «Операционным системам».\n"
    "Присылайте вопрос — фото или текстом."
)
NOT_UNDERSTAND_TEXT = (
    "Я не могу понять вопрос.\n"
    "Пришлите экзаменационный вопрос по «Операционным системам» — фото или текстом."
)
CANNOT_PREPARE_ANSWER = "Я не смог подготовить ответ на экзаменационный вопрос."
ONLY_TEXT_OR_PHOTO = "Я могу обработать только текстовое сообщение или фотографию."
ONLY_ONE_PHOTO = "Я могу обработать только одну фотографию."
CANNOT_PROCESS_PHOTO = "Я не могу обработать эту фотографию."


s3 = boto3.client(
    "s3",
    endpoint_url="https://storage.yandexcloud.net",
    aws_access_key_id=YANDEX_ACCESS_KEY,
    aws_secret_access_key=YANDEX_SECRET_KEY
)
yandex_client = OpenAI(
    api_key=YC_SECRET_KEY,
    base_url="https://rest-assistant.api.cloud.yandex.net/v1",
    project=YC_FOLDER_ID
)
yandex_sdk = YCloudML(
    folder_id=YC_FOLDER_ID,
    auth=YC_SECRET_KEY
)

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)


def telegram_send_message(chat_id: int, text: str):
    url = f"{TELEGRAM_API}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    resp = requests.post(url, json=payload, timeout=10)
    logging.info("sendMessage status: %s", resp.status_code)
    return resp

def get_instruction() -> str:
    try:
        obj = s3.get_object(Bucket=YANDEX_BUCKET, Key=YANDEX_OBJECT_KEY)
        return obj["Body"].read().decode("utf-8")
    except Exception as e:
        logging.exception("Error reading instruction from Object Storage: %s", e)
        return ""

def is_exam_question(text: str) -> bool:
    try:
        model = yandex_sdk.models.text_classifiers("yandexgpt").configure(
            task_description="Определи, относится ли сообщение к экзаменационным вопросам по дисциплине 'Операционные системы'.",
            labels=["вопрос по ОС", "другое"]
        )

        result = model.run(text)
        top_label = result[0]["label"].lower()
        confidence = result[0]["confidence"]

        logging.info(f"Classification result: {top_label} ({confidence:.2f})")

        return top_label == "вопрос по ос" and confidence > 0.5

    except Exception as e:
        logging.exception("Error classifying question: %s", e)
        return False

def prepare_answer(question: str) -> str:
    instruction_text = get_instruction()
    if not instruction_text:
        return CANNOT_PREPARE_ANSWER
    input_list = [
        {"role": "system", "content": instruction_text},
        {"role": "user", "content": question}
    ]
    try:
        response = yandex_client.responses.create(
            model=f"gpt://{YC_FOLDER_ID}/yandexgpt",
            input=input_list,
            max_output_tokens=250
        )
        return response.output_text.strip()
    except Exception as e:
        logging.exception("Error calling YandexGPT: %s", e)
        return CANNOT_PREPARE_ANSWER

def recognize_photo(file_id: str) -> str:
    try:
        file_info = requests.get(f"{TELEGRAM_API}/getFile?file_id={file_id}").json()
        file_path = file_info["result"]["file_path"]
        file_url = f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}"

        mime_type = "image/jpeg"
        if file_path.lower().endswith(".png"):
            mime_type = "image/png"

        image_bytes = requests.get(file_url).content
        image_b64 = base64.b64encode(image_bytes).decode("utf-8")

        ocr_url = "https://ocr.api.cloud.yandex.net/ocr/v1/recognizeText"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {IAM_TOKEN}",
            "x-folder-id": YC_FOLDER_ID,
        }

        payload = {
            "mimeType": mime_type,
            "languageCodes": ["ru", "en"],
            "content": image_b64
        }

        response = requests.post(ocr_url, headers=headers, data=json.dumps(payload))
        data = response.json()

        annotation = data.get("result", {}).get("textAnnotation", {})
        if not annotation or "blocks" not in annotation:
            logging.error("No text blocks in OCR response: %s", data)
            return ""

        text = ""
        for block in annotation["blocks"]:
            for line in block["lines"]:
                words = [w["text"] for w in line["words"]]
                text += " ".join(words) + "\n"

        return text.strip()

    except Exception as e:
        logging.exception("Error processing photo with OCR: %s", e)
        return ""

processed_albums = set()
@app.route("/webhook", methods=["POST"])
def webhook():
    update = request.get_json(force=True)
    if "message" not in update:
        return jsonify({}), 200

    msg = update["message"]
    chat_id = msg["chat"]["id"]

    if "text" in msg and msg["text"].startswith("/"):
        cmd = msg["text"].split()[0]
        if cmd in ("/start", "/help"):
            telegram_send_message(chat_id, START_HELP_TEXT)
            return jsonify({}), 200

    if "text" in msg:
        text = msg["text"]
        if not is_exam_question(text):
            telegram_send_message(chat_id, NOT_UNDERSTAND_TEXT)
            return jsonify({}), 200

        answer = prepare_answer(text)
        telegram_send_message(chat_id, answer)
        return jsonify({}), 200

    if "photo" in msg:
        if "media_group_id" in msg:
            album_id = msg["media_group_id"]
            if album_id in processed_albums:
                return jsonify({}), 200
            processed_albums.add(album_id)
            telegram_send_message(chat_id, ONLY_ONE_PHOTO)
            return jsonify({}), 200

        photos = msg["photo"]
        file_id = photos[-1]["file_id"]
        recognized_text = recognize_photo(file_id)

        if not recognized_text:
            telegram_send_message(chat_id, CANNOT_PROCESS_PHOTO)
            return jsonify({}), 200

        if not is_exam_question(recognized_text):
            telegram_send_message(chat_id, NOT_UNDERSTAND_TEXT)
            return jsonify({}), 200

        answer = prepare_answer(recognized_text)
        telegram_send_message(chat_id, answer)
        return jsonify({}), 200

    telegram_send_message(chat_id, ONLY_TEXT_OR_PHOTO)
    return jsonify({}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8080)))
