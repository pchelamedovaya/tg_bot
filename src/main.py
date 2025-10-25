import os
import logging
import requests
import boto3
import base64
import json
import time
import re

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"
YANDEX_ACCESS_KEY = os.getenv("YANDEX_ACCESS_KEY")
YANDEX_SECRET_KEY = os.getenv("YANDEX_SECRET_KEY")
YC_SECRET_KEY = os.getenv("YC_SECRET_KEY")
YC_FOLDER_ID = os.getenv("YC_FOLDER_ID")
YANDEX_BUCKET = os.getenv("YANDEX_BUCKET")
YANDEX_OBJECT_KEY = os.getenv("YANDEX_OBJECT_KEY")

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


def initialize_clients():
    try:
        session = boto3.session.Session()
        s3 = session.client(
            service_name="s3",
            endpoint_url="https://storage.yandexcloud.net",
            aws_access_key_id=YANDEX_ACCESS_KEY,
            aws_secret_access_key=YANDEX_SECRET_KEY
        )
        logger.info("s3 client initialized successfully")
        return s3
    except Exception as e:
        logger.error(f"Error initializing s3 client: {e}")
        return None

s3_client = initialize_clients()


def telegram_send_message(chat_id: int, text: str):
    url = f"{TELEGRAM_API}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    resp = requests.post(url, json=payload, timeout=10)
    return resp

def get_instruction() -> str:
    if s3_client is None:
        return ""
    try:
        obj = s3_client.get_object(Bucket=YANDEX_BUCKET, Key=YANDEX_OBJECT_KEY)
        instruction = obj["Body"].read().decode("utf-8")
        logger.info(f"Successfully read instruction, length: {len(instruction)}")
        return instruction
    except Exception as e:
        logging.exception("Error reading instruction from Object Storage: %s", e)
        return ""

def get_instruction_section(section: str) -> str:
    instruction_text = get_instruction()
    if not instruction_text:
        return ""

    pattern = rf'\[{section}\](.*?)(?=\[|$)'
    match = re.search(pattern, instruction_text, re.DOTALL)

    if match:
        section_content = match.group(1).strip()
        logger.info(f"Successfully read section [{section}], length: {len(section_content)}")
        return section_content
    else:
        logger.error(f"Section [{section}] not found in instruction file")
        return ""

def is_exam_question(text: str) -> bool:
    try:
        classification_instruction = get_instruction_section("CLASSIFICATION")
        if not classification_instruction:
            logger.error("No classification instruction section available - using fallback")

        url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Api-Key {YC_SECRET_KEY}",
            "x-folder-id": YC_FOLDER_ID
        }

        payload = {
            "modelUri": f"gpt://{YC_FOLDER_ID}/yandexgpt",
            "completionOptions": {
                "stream": False,
                "temperature": 0.1,
                "maxTokens": 50
            },
             "messages": [
                {
                    "role": "system",
                    "text": classification_instruction
                },
                {
                    "role": "user",
                    "text": f"Вопрос: '{text}'\n\nЭто вопрос по операционным системам? Ответь только ДА или НЕТ."
                }
            ]
        }

        response = requests.post(url, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            data = response.json()
            answer = data["result"]["alternatives"][0]["message"]["text"].strip().upper()

            is_os_related = "ДА" in answer
            return is_os_related
        else:
            logger.error(f"AI Studio API error: {response.status_code}")
            return False

    except Exception as e:
        logging.exception("Error classifying question with AI Studio: %s", e)
        return False

def prepare_answer(question: str) -> str:
    instruction_text = get_instruction()
    if not instruction_text:
        return CANNOT_PREPARE_ANSWER

    main_instruction = re.sub(r'\[CLASSIFICATION\].*', '', instruction_text, flags=re.DOTALL).strip()
    try:
        logger.info("Calling YandexGPT API via direct request...")

        url = "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Api-Key {YC_SECRET_KEY}",
            "x-folder-id": YC_FOLDER_ID
        }

        payload = {
            "modelUri": f"gpt://{YC_FOLDER_ID}/yandexgpt",
            "completionOptions": {
                "stream": False,
                "temperature": 0.3,
                "maxTokens": 300
            },
            "messages": [
                {
                    "role": "system",
                    "text": main_instruction
                },
                {
                    "role": "user",
                    "text": question
                }
            ]
        }
        response = requests.post(url, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            data = response.json()
            if "result" in data and "alternatives" in data["result"]:
                answer = data["result"]["alternatives"][0]["message"]["text"]
                return answer.strip()
            else:
                logger.error(f"Unexpected response format: {data}")
                return CANNOT_PREPARE_ANSWER
        else:
            logger.error(f"YandexGPT API error: {response.status_code} - {response.text}")
            return CANNOT_PREPARE_ANSWER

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
            "Authorization": f"Api-Key {YC_SECRET_KEY}",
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

processed_albums = {}
ALBUM_CACHE_TTL = 30
def cleanup_album_cache():
    current_time = time.time()
    expired_albums = [
        album_id for album_id, timestamp in processed_albums.items()
        if current_time - timestamp > ALBUM_CACHE_TTL
    ]
    for album_id in expired_albums:
        del processed_albums[album_id]

def handler(event, context):
    cleanup_album_cache()

    try:
        if 'body' in event:
            body = event['body']
            if isinstance(body, str):
                update = json.loads(body)
            else:
                update = body
        else:
            update = event
    except Exception as e:
        logger.error(f"Error parsing request body: {e}")
        return {
            'statusCode': 400,
            'body': json.dumps({'error': 'Invalid JSON'})
        }

    if "message" not in update:
        return {
            'statusCode': 200,
            'body': json.dumps({'ok': True})
        }

    msg = update["message"]
    chat_id = msg["chat"]["id"]

    if "text" in msg and msg["text"].startswith("/"):
        cmd = msg["text"].split()[0]
        if cmd in ("/start", "/help"):
            telegram_send_message(chat_id, START_HELP_TEXT)
            return {
                'statusCode': 200,
                'body': json.dumps({'ok': True})
            }

    if "text" in msg:
        text = msg["text"]
        if not is_exam_question(text):
            telegram_send_message(chat_id, NOT_UNDERSTAND_TEXT)
        else:
            answer = prepare_answer(text)
            telegram_send_message(chat_id, answer)
        return {
            'statusCode': 200,
            'body': json.dumps({'ok': True})
        }

    if "photo" in msg:
        if "media_group_id" in msg:
            album_id = msg["media_group_id"]
            current_time = time.time()

            if album_id in processed_albums:
                logger.info(f"Album {album_id} already processed, skipping")
                return {
                    'statusCode': 200,
                    'body': json.dumps({'ok': True})
                }

            processed_albums[album_id] = current_time
            telegram_send_message(chat_id, ONLY_ONE_PHOTO)
            return {
                'statusCode': 200,
                'body': json.dumps({'ok': True})
            }

        photos = msg["photo"]
        file_id = photos[-1]["file_id"]
        recognized_text = recognize_photo(file_id)

        if not recognized_text:
            telegram_send_message(chat_id, CANNOT_PROCESS_PHOTO)
        elif not is_exam_question(recognized_text):
            telegram_send_message(chat_id, NOT_UNDERSTAND_TEXT)
        else:
            answer = prepare_answer(recognized_text)
            telegram_send_message(chat_id, answer)

        return {
            'statusCode': 200,
            'body': json.dumps({'ok': True})
        }

    telegram_send_message(chat_id, ONLY_TEXT_OR_PHOTO)
    return {
        'statusCode': 200,
        'body': json.dumps({'ok': True})
    }