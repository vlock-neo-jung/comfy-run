"""테스트용 가짜 Api. 서버 없이 응답을 정해 둔다."""

from pathlib import Path
from urllib.parse import urlencode


class FakeApi:
    """키는 경로(쿼리가 있으면 `path?urlencode(params)`).

    값이 Exception 이면 raise, callable 이면 호출 결과, 그 밖에는 값 그대로 돌려준다.
    """

    def __init__(self, get: dict | None = None, post: dict | None = None):
        self.base_url = "http://fake:7005"
        self.get = dict(get or {})
        self.post = dict(post or {})
        self.gets: list[str] = []
        self.posts: list[tuple[str, dict]] = []
        self.uploads: list[tuple[Path, str, str | None]] = []
        self.downloads: list[tuple[str, str, str, Path]] = []

    def get_json(self, path, params=None):
        key = f"{path}?{urlencode(params)}" if params else path
        self.gets.append(key)
        return self._answer(self.get, key)

    def post_json(self, path, body):
        self.posts.append((path, body))
        return self._answer(self.post, path)

    def upload(self, local_path, subfolder, name=None):
        self.uploads.append((Path(local_path), subfolder, name))
        return {"name": name or Path(local_path).name, "subfolder": subfolder, "type": "input"}

    def download(self, filename, subfolder, type_, dest):
        self.downloads.append((filename, subfolder, type_, Path(dest)))
        Path(dest).write_bytes(b"x")

    @staticmethod
    def _answer(table, key):
        if key not in table:
            raise AssertionError(f"FakeApi: 정해 두지 않은 요청 {key}")
        value = table[key]
        if isinstance(value, Exception):
            raise value
        if callable(value):
            return value()
        return value
