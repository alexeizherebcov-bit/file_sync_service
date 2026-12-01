# сервис синхронизации файлов с яндекс диском
import configparser
import logging
import os
import sys
import time

import requests

from yandex_disk import YandexDisk


def read_config(path):
    parser = configparser.ConfigParser()
    if not os.path.isfile(path):
        print("Нет файла config.ini рядом со скриптом. Создайте его по примеру.")
        sys.exit(1)
    parser.read(path, encoding="utf-8")
    if not parser.has_section("settings"):
        print("В config.ini нужна секция [settings].")
        sys.exit(1)
    return parser["settings"]


def get_setting(section, key):
    value = section.get(key)
    if value is None or value.strip() == "":
        print("В config.ini не задан параметр:", key)
        sys.exit(1)
    return value.strip()


def setup_logging(log_path):
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        encoding="utf-8",
    )


def check_local_folder(local_path):
    if os.path.isdir(local_path):
        return
    print(
        "Локальная папка не найдена:",
        local_path,
        "- проверьте local_path в config.ini",
    )
    sys.exit(1)


def check_token(token):
    headers = {"Authorization": "OAuth " + token}
    try:
        answer = requests.get(
            "https://cloud-api.yandex.net/v1/disk",
            headers=headers,
            timeout=30,
        )
    except requests.RequestException:
        print("Нет связи с Яндекс.Диском. Проверьте интернет и попробуйте снова.")
        sys.exit(1)
    if answer.status_code == 401:
        print("Неверный токен доступа. Получите новый токен и пропишите в config.ini.")
        sys.exit(1)
    if answer.status_code != 200:
        print("Токен не подошёл, код ответа:", answer.status_code)
        sys.exit(1)


def collect_local_files(local_path):
    # имя файла -> время изменения
    files = {}
    names = os.listdir(local_path)
    for name in names:
        full = os.path.join(local_path, name)
        add_local_file(files, full, name)
    return files


def add_local_file(files, full, name):
    if not os.path.isfile(full):
        return
    try:
        files[name] = os.path.getmtime(full)
    except OSError as err:
        logging.error("Не удалось прочитать файл %s: %s", name, err)


def try_load(disk, full_path):
    try:
        disk.load(full_path)
    except (OSError, requests.RequestException) as err:
        logging.error("Ошибка при загрузке %s: %s", os.path.basename(full_path), err)


def try_reload(disk, full_path):
    try:
        disk.reload(full_path)
    except (OSError, requests.RequestException) as err:
        logging.error("Ошибка при обновлении %s: %s", os.path.basename(full_path), err)


def try_delete(disk, filename):
    try:
        disk.delete(filename)
    except requests.RequestException as err:
        logging.error("Ошибка при удалении %s: %s", filename, err)


def upload_new_file(disk, full_path, name, cloud_files):
    if name in cloud_files:
        try_reload(disk, full_path)
        return
    try_load(disk, full_path)


def process_one_local(disk, local_path, name, mtime, known_files, cloud_files):
    full_path = os.path.join(local_path, name)
    if name not in known_files:
        upload_new_file(disk, full_path, name, cloud_files)
        return
    if known_files[name] == mtime:
        return
    try_reload(disk, full_path)


def process_local_side(disk, local_path, now_files, known_files, cloud_files):
    for name in now_files:
        process_one_local(
            disk,
            local_path,
            name,
            now_files[name],
            known_files,
            cloud_files,
        )


def process_one_remote(disk, name, now_files):
    if name in now_files:
        return
    try_delete(disk, name)


def process_remote_side(disk, now_files, cloud_files):
    for name in cloud_files:
        process_one_remote(disk, name, now_files)


def sync_once(disk, local_path, known_files):
    now_files = collect_local_files(local_path)
    try:
        cloud_files = disk.get_info()
    except requests.RequestException as err:
        logging.error("Не удалось связаться с Диском: %s", err)
        return known_files
    process_local_side(disk, local_path, now_files, known_files, cloud_files)
    process_remote_side(disk, now_files, cloud_files)
    return now_files


def run_loop(disk, local_path, period):
    known_files = {}
    # первая синхронизация сразу при старте
    known_files = sync_once(disk, local_path, known_files)
    while True:
        time.sleep(period)
        known_files = sync_once(disk, local_path, known_files)


def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    config_path = os.path.join(base_dir, "config.ini")
    settings = read_config(config_path)

    local_path = get_setting(settings, "local_path")
    cloud_path = get_setting(settings, "cloud_path")
    token = get_setting(settings, "token")
    log_path = get_setting(settings, "log_path")
    period_raw = get_setting(settings, "sync_period")

    try:
        period = int(period_raw)
    except ValueError:
        print("sync_period должен быть числом (секунды).")
        sys.exit(1)

    if not os.path.isabs(log_path):
        log_path = os.path.join(base_dir, log_path)

    if not os.path.isabs(local_path):
        local_path = os.path.join(base_dir, local_path)

    check_local_folder(local_path)
    check_token(token)
    setup_logging(log_path)

    logging.info("Старт программы")
    logging.info("Синхронизируемая папка: %s", local_path)

    try:
        disk = YandexDisk(token, cloud_path)
    except (RuntimeError, requests.RequestException) as err:
        print(err)
        sys.exit(1)

    print("Синхронизация запущена. Папка:", local_path)
    print("Период:", period, "сек. Лог:", log_path)
    run_loop(disk, local_path, period)


if __name__ == "__main__":
    main()
