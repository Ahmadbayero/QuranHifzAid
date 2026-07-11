"""Download a faster-whisper model from HuggingFace into the local project."""
from pathlib import Path
from huggingface_hub import snapshot_download

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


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
