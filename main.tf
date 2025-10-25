terraform {
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = ">= 0.90"
    }
    null = {
      source  = "hashicorp/null"
      version = ">= 3.0"
    }
  }
  required_version = ">= 1.3"
}

provider "yandex" {
  cloud_id  = var.YC_CLOUD_ID
  folder_id = var.YC_FOLDER_ID
  service_account_key_file = var.KEY_FILE
}

provider "null" {}

resource "yandex_storage_bucket" "tg_bot_bucket" {
  bucket      = var.YANDEX_BUCKET
  folder_id = var.YC_FOLDER_ID
  force_destroy = true
}

resource "yandex_storage_object" "tg_bot_zip" {
  bucket       = yandex_storage_bucket.tg_bot_bucket.bucket
  key          = "tgBot.zip"
  source       = "tgBot.zip"
  content_type = "application/zip"
}

resource "yandex_storage_object" "instruction" {
  bucket       = yandex_storage_bucket.tg_bot_bucket.bucket
  key          = var.YANDEX_OBJECT_KEY
  source       = var.YANDEX_OBJECT_KEY
  content_type = "text/plain"
}

resource "yandex_function" "tg_bot_function" {
  name       = "tg-bot-function"
  folder_id  = var.YC_FOLDER_ID
  runtime    = "python39"
  entrypoint = "main.handler"
  user_hash = filesha256("tgBot.zip")
  service_account_id = var.YANDEX_SERVICE_ACCOUNT_ID

  package {
    bucket_name = yandex_storage_bucket.tg_bot_bucket.bucket
    object_name = yandex_storage_object.tg_bot_zip.key
    sha_256      = filesha256("tgBot.zip")
  }

  mounts {
    name = "mnt"
    mode = "ro"
    object_storage {
      bucket = yandex_storage_bucket.tg_bot_bucket.bucket
    }
  }

  environment = {
    TELEGRAM_TOKEN = var.TELEGRAM_TOKEN
    YANDEX_BUCKET = var.YANDEX_BUCKET
    YANDEX_OBJECT_KEY = var.YANDEX_OBJECT_KEY
    YC_FOLDER_ID = var.YC_FOLDER_ID
    YC_SECRET_KEY = var.YC_SECRET_KEY
    YANDEX_ACCESS_KEY = var.YANDEX_ACCESS_KEY
    YANDEX_SECRET_KEY = var.YANDEX_SECRET_KEY
    YC_KEY_ID = var.YC_KEY_ID
    YANDEX_SERVICE_ACCOUNT_ID = var.YANDEX_SERVICE_ACCOUNT_ID
    KEY_FILE = var.KEY_FILE
  }

  memory            = 256
  execution_timeout = 60

  depends_on = [
    yandex_storage_object.tg_bot_zip,
    yandex_storage_object.instruction
  ]
}

resource "yandex_function_iam_binding" "function_public" {
  function_id = yandex_function.tg_bot_function.id
  role        = "functions.functionInvoker"

  members = [
    "system:allUsers",
  ]
}

resource "null_resource" "set_webhook" {
  triggers = {
    function_id = yandex_function.tg_bot_function.id
    tg_bot_key  = var.TELEGRAM_TOKEN
    package_hash = filesha256("tgBot.zip")
  }

  provisioner "local-exec" {
    command = "curl -X POST 'https://api.telegram.org/bot${var.TELEGRAM_TOKEN}/setWebhook' -H 'Content-Type: application/json' -d '{\"url\": \"https://functions.yandexcloud.net/${yandex_function.tg_bot_function.id}\"}'"
  }

  depends_on = [
    yandex_function.tg_bot_function,
    yandex_storage_object.tg_bot_zip,
    yandex_function_iam_binding.function_public
  ]
}

resource "null_resource" "delete_webhook" {
  triggers = {
    tg_bot_key = var.TELEGRAM_TOKEN
  }

  provisioner "local-exec" {
    when    = destroy
    command = "curl -X POST 'https://api.telegram.org/bot${self.triggers.tg_bot_key}/deleteWebhook'"
  }
}
