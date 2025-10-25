variable "TELEGRAM_TOKEN" {
  description = "Telegram Bot API token"
  type        = string
  sensitive   = true
}

variable "YANDEX_SERVICE_ACCOUNT_ID" {
  description = "Service account ID"
  type        = string
}

variable "YANDEX_ACCESS_KEY" {
  description = "Static access key for Object Storage"
  type        = string
  sensitive   = true
}

variable "YANDEX_SECRET_KEY" {
  description = "Static secret key for Object Storage"
  type        = string
  sensitive   = true
}

variable "YC_KEY_ID" {
  description = "API key ID"
  type        = string
}

# tg_bot_key
variable "KEY_FILE" {
  description = "Path to the file with key"
  type        = string
}

# cloud_id
variable "YC_CLOUD_ID" {
  description = "Yandex Cloud ID"
  type        = string
}

variable "YC_SECRET_KEY" {
  description = "Yandex Cloud Secret Key"
  type        = string
}

# folder_id
variable "YC_FOLDER_ID" {
  description = "Yandex Cloud Folder ID"
  type        = string
}

variable "YANDEX_BUCKET" {
  description = "Yandex Bucket name"
  type        = string
}

variable "YANDEX_OBJECT_KEY" {
  description = "File name with instructions for gpt"
  type        = string
}
