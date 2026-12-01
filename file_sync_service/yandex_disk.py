# работа с яндекс диском через REST API
import logging
import os

import requests


class YandexDisk:
    # токен и путь к папке бэкапа на диске
    API = "https://cloud-api.yandex.net/v1/disk"

    def __init__(self, token, remote_folder):
        self.token = token
        self.remote_folder = remote_folder.strip("/")
        self.headers = {"Authorization": "OAuth " + token}
        self._make_remote_folder()

    def _remote_path(self, filename):
        return "/" + self.remote_folder + "/" + filename

    def _folder_path(self):
        return "/" + self.remote_folder

    def _make_remote_folder(self):
        # если папки нет - создаём
        url = self.API + "/resources"
        params = {"path": self._folder_path()}
        answer = requests.get(url, headers=self.headers, params=params, timeout=30)
        if answer.status_code == 200:
            return
        create = requests.put(url, headers=self.headers, params=params, timeout=30)
        if create.status_code in (201, 409):
            return
        raise RuntimeError(
            "Не получилось создать папку на Диске. "
            "Проверьте токен и имя папки в config.ini"
        )

    def _get_upload_link(self, remote_path, overwrite):
        url = self.API + "/resources/upload"
        params = {
            "path": remote_path,
            "overwrite": str(overwrite).lower(),
        }
        answer = requests.get(url, headers=self.headers, params=params, timeout=30)
        if answer.status_code != 200:
            return None
        data = answer.json()
        return data.get("href")

    def _put_file(self, href, local_path):
        with open(local_path, "rb") as file_obj:
            answer = requests.put(href, data=file_obj, timeout=120)
        return answer.status_code in (201, 202)

    def load(self, path):
        # загрузка нового файла
        name = os.path.basename(path)
        remote = self._remote_path(name)
        href = self._get_upload_link(remote, False)
        if href is None:
            logging.error("Не удалось получить ссылку для загрузки: %s", name)
            return False
        ok = self._put_file(href, path)
        if not ok:
            logging.error("Ошибка загрузки файла: %s", name)
            return False
        logging.info("Файл загружен: %s", name)
        return True

    def reload(self, path):
        # перезапись файла на диске
        name = os.path.basename(path)
        remote = self._remote_path(name)
        href = self._get_upload_link(remote, True)
        if href is None:
            logging.error("Не удалось получить ссылку для обновления: %s", name)
            return False
        ok = self._put_file(href, path)
        if not ok:
            logging.error("Ошибка обновления файла: %s", name)
            return False
        logging.info("Файл обновлён: %s", name)
        return True

    def delete(self, filename):
        url = self.API + "/resources"
        params = {
            "path": self._remote_path(filename),
            "permanently": "true",
        }
        answer = requests.delete(url, headers=self.headers, params=params, timeout=30)
        if answer.status_code not in (202, 204):
            logging.error("Ошибка удаления файла: %s", filename)
            return False
        logging.info("Файл удалён: %s", filename)
        return True

    def get_info(self):
        # словарь: имя файла -> размер
        url = self.API + "/resources"
        params = {
            "path": self._folder_path(),
            "limit": 1000,
        }
        answer = requests.get(url, headers=self.headers, params=params, timeout=30)
        if answer.status_code != 200:
            logging.error("Не удалось получить список файлов с Диска")
            return {}
        data = answer.json()
        return self._parse_items(data)

    def _parse_items(self, data):
        result = {}
        embedded = data.get("_embedded")
        if embedded is None:
            return result
        items = embedded.get("items")
        if items is None:
            return result
        for item in items:
            self._add_file_item(result, item)
        return result

    def _add_file_item(self, result, item):
        if item.get("type") != "file":
            return
        name = item.get("name")
        if name is None:
            return
        result[name] = item.get("size", 0)
