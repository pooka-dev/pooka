class FileProtectionError(ValueError):
    """This input cannot safely be masked or restored."""


def unsupported(part: str | None = None) -> FileProtectionError:
    message = "지원하지 않거나 검사할 수 없는 파일 구성이 있습니다."
    return FileProtectionError(f"{message} [{part}]" if part else message)
