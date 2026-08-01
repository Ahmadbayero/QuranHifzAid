"""Download a faster-whisper model from HuggingFace into the local project."""
import urllib.request
from pathlib import Path
from huggingface_hub import snapshot_download

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
SILERO_VAD_URL = "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx"


def download_vad() -> Path:
    """Fetch the Silero VAD ONNX model (~2.3 MB) into project/models."""
    target = MODELS_DIR / "silero_vad.onnx"
    if target.exists():
        print(f"VAD model already at: {target}")
        return target
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading Silero VAD into {target} ...")
    urllib.request.urlretrieve(SILERO_VAD_URL, target)
    print(f"VAD model ready at: {target}")
    return target


def download(model_id: str = "Systran/faster-whisper-small") -> Path:
    """Download model files into project/models/<repo_name>."""
    local_dir = MODELS_DIR / model_id.replace("/", "--")
    local_dir.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {model_id} into {local_dir} ...")
    snapshot_download(
        repo_id=model_id,
        local_dir=str(local_dir),
        local_dir_use_symlinks=False,
    )
    print(f"Model ready at: {local_dir}")
    return local_dir


if __name__ == "__main__":
    download()
