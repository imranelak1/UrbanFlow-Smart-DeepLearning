"""Fetch the three pinned PeMSD7-M files and verify their hashes."""

import hashlib
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

DATA_URL = (
    "https://raw.githubusercontent.com/VeritasYin/STGCN_IJCAI-18/"
    "4ab75ab69af354d6a0ab86aefa082d389b187127/dataset/"
)
FILES = {
    "PeMSD7_V_228.csv": "9731c9874a05b5ca88f482062760efb0cbf38816721969a072907fe381d6adb7",
    "PeMSD7_W_228.csv": "c558c602b7937fb3ecb3835938fe8f61a34efa4c51e0ae3f61ed93ecc680060e",
    "PeMSD7_M_Station_Info_228.csv": "5a9744215880f2ec1a5b3efdbd6ee662eb1533b9b3d68924d85f5e45c28a02fe",
}
STATIONS = "PeMSD7_M_Station_Info_228.csv"


def fetch(filename: str, destination: Path) -> None:
    with urlopen(DATA_URL + filename, timeout=90) as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target)


def verify(file: Path, expected: str) -> None:
    with file.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Checksum mismatch for {file}. Keep a backup before replacing the file.")
    print(f"{file.name}: SHA-256 verified")


def main() -> None:
    raw = Path(__file__).resolve().parent / "data" / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    missing = []
    for filename, checksum in FILES.items():
        current = raw / filename
        if current.is_file():
            verify(current, checksum)
        else:
            missing.append(filename)
    if not missing:
        return

    with TemporaryDirectory(dir=raw) as stage_dir:
        stage = Path(stage_dir)
        if STATIONS in missing:
            fetch(STATIONS, stage / STATIONS)
        archived = [filename for filename in missing if filename != STATIONS]
        if archived:
            archive = stage / "PeMSD7_Full.zip"
            fetch(archive.name, archive)
            with ZipFile(archive) as zip_file:
                for filename in archived:
                    with zip_file.open(filename) as source, (stage / filename).open("wb") as target:
                        shutil.copyfileobj(source, target)
        for filename in missing:
            verify(stage / filename, FILES[filename])
        for filename in missing:
            (stage / filename).replace(raw / filename)


if __name__ == "__main__":
    main()
