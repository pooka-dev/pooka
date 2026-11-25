"""Optional pinned weights. Downloaded only by an explicit local operator command."""

import hashlib
import json
import tempfile
from pathlib import Path

import httpx

from app.services.protected_runtime.privacy import ProtectionError

REPOSITORY = "atonlee/koelectra-ko-pii-ner"
REVISION = "1e75c01e707232401883cf364151bbe2e560c708"
MANIFEST_SHA256 = "61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0"
FILES = {
    "model.onnx": (
        "onnx/model_int8.onnx",
        "53cd2da73867d0a66ea2bec70b582d164115803788438bd63fd8a9ed365868e7",
        14684670,
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "9bc85a2412ae3694bffac69cb152a9aafd59fd0357e540a343fa9daa62099c38",
        814948,
    ),
    "config.json": (
        "config.json",
        "65b1c2e17c4eb6d4f5be29e4374784a03c7b886229af948757e55f3b79444a23",
        3515,
    ),
    "model-card.md": (
        "README.md",
        "fdf555f378262369d4f6477e3f2f7a07d4b4404bcbbc65e88c73031c92f21597",
        7904,
    ),
}
# Local policy includes organizations, unlike the upstream model's default tiers.
_TYPES = {
    "ACCOUNT_NUMBER": "ACCOUNT",
    "ADDRESS": "ADDR",
    "ALIEN_ID": "RRN",
    "BIRTHDATE": "BIRTH",
    "CARD_EXPIRY": "CARD",
    "CARD_NUMBER": "CARD",
    "CVC": "CVC",
    "DRIVER_LICENSE": "LICENSE",
    "EMAIL": "EMAIL",
    "GENERIC_ID": "ID",
    "IPIN": "IPIN",
    "IP_ADDRESS": "IP",
    "NAME": "PER",
    "ORGANIZATION": "ORG",
    "PASSPORT": "PASSPORT",
    "PHONE": "TEL",
    "RRN": "RRN",
    "SECRET": "SECRET",
    "USER_ID": "ID",
    "VEHICLE_NUMBER": "PLATE",
    "ZIPCODE": "ZIP",
}


def manifest(directory: Path) -> bytes:
    for filename, (_, digest, size) in FILES.items():
        path = directory / filename
        if path.is_symlink() or path.stat().st_size != size:
            raise ProtectionError(message="NER 번들의 파일 크기가 맞지 않습니다.")
        with path.open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != digest:
                raise ProtectionError(message="NER 번들의 체크섬이 맞지 않습니다.")
    tags = json.loads((directory / "config.json").read_bytes())["id2label"]
    labels = []
    for i in range(len(tags)):
        tag = tags[str(i)]
        prefix, _, entity = tag.partition("-")
        labels.append(prefix + "-" + _TYPES[entity] if entity in _TYPES else "O")
    return (
        json.dumps(
            {
                "source": REPOSITORY,
                "revision": REVISION,
                "model_sha256": FILES["model.onnx"][1],
                "tokenizer_sha256": FILES["tokenizer.json"][1],
                "labels": labels,
            },
            indent=2,
        ).encode()
        + b"\n"
    )


def install_bundle(directory: Path) -> tuple[Path, str]:
    directory = directory.resolve()
    directory.parent.mkdir(parents=True, exist_ok=True)
    if not directory.exists():
        with tempfile.TemporaryDirectory(dir=directory.parent, prefix=".ner-install-") as scratch:
            stage = Path(scratch) / "model"
            stage.mkdir()
            with httpx.Client(timeout=90, trust_env=False, follow_redirects=True) as client:
                for filename, (source, _hash, size) in FILES.items():
                    url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{source}"
                    with (
                        client.stream("GET", url) as response,
                        (stage / filename).open("xb") as out,
                    ):
                        response.raise_for_status()
                        actual = 0
                        for chunk in response.iter_bytes(65536):
                            actual += len(chunk)
                            if actual > size:
                                raise ProtectionError(message="다운로드 크기 초과")
                            out.write(chunk)
            (stage / "manifest.json").write_bytes(manifest(stage))
            try:
                stage.rename(directory)
            except OSError:
                if not directory.is_dir():
                    raise
    expected = manifest(directory)
    profile = directory / "manifest.json"
    if not profile.is_file() or profile.is_symlink() or profile.read_bytes() != expected:
        raise ProtectionError(
            message="기존 모델 폴더가 고정 매니페스트와 다릅니다. 새 설치 경로를 사용하세요."
        )
    return profile, hashlib.sha256(expected).hexdigest()


def default_bundle(media_dir: Path) -> Path:
    return media_dir / "models" / f"koelectra-pii-{REVISION[:12]}"
